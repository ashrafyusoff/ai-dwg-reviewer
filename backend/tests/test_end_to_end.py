"""End-to-end integration tests: RAG, rule versioning, full review workflow, verification, benchmark, and PDF report."""
from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("MDR_DATA_DIR", str(tmp_path / "app_data"))
    monkeypatch.setenv("MDR_DISABLE_KEYRING", "1")
    # Reconfigure app data dir and DB to isolated temporary directory
    from app import config, database
    from app.services import auth_service
    from app.services.ai import registry

    config.DATA_DIR = (tmp_path / "app_data").resolve()
    config.ensure_dirs()
    database.engine.dispose()
    database.engine = database.build_engine(config.database_url())
    database.SessionLocal.configure(bind=database.engine)
    registry.TEST_TRANSPORT = None
    auth_service.OAUTH_TRANSPORT = None

    from app.main import app

    with TestClient(app) as c:
        yield c
    registry.TEST_TRANSPORT = None
    auth_service.OAUTH_TRANSPORT = None
    database.engine.dispose()


def test_full_end_to_end_review_rag_verification_and_report(client: TestClient):
    from app.services import seed
    from app.services.ai import registry

    # 1. Install fictional sample dataset (standard + approved reference + lesson)
    sample = client.post("/api/settings/install-sample-dataset").json()
    std_id = sample["standard_id"]
    ref_id = sample["reference_id"]
    assert std_id and ref_id

    # 2. Verify Hybrid RAG search retrieves the mounting plate standard
    rag = client.post(
        "/api/knowledge/search",
        json={"query": "mounting hole diameter 6.0 anodized roughness", "library": "standard", "part_category": "Mounting Plate"},
    )
    assert rag.status_code == 200
    assert len(rag.json()["chunks"]) >= 1
    assert rag.json()["chunks"][0]["doc_number"] == "SEMI-MECH-MP-010"

    # 3. Configure Gemini agent with mocked live API transport
    ai_payload = {
        "summary": "Mounting plate has oversized M5 clearance holes (Ø6.2 vs Ø6.0) compared to SEMI-MECH-MP-010 and approved reference.",
        "drawing_info": {"drawing_number": "FICT-MP-1001", "revision": "B", "material": "A6061-T6"},
        "rule_evaluations": [
            {
                "rule_code": "MFG-001",
                "value_found": "Clear machining access; verify C1.0 edge break on counterbore",
                "evidence_text": "C1.0 ALL EDGES",
                "page": 1,
                "ai_assessment": "DOUBLE_CHECK",
                "confidence": 0.82,
                "explanation": "Confirm C1.0 edge break does not encroach on gasket seating surface.",
                "recommendation": "Clarify chamfer exclusion around mounting datum.",
            }
        ],
        "findings": [
            {
                "category": "Manufacturing & Assembly",
                "inspection_item": "Verify flatness 0.05 across mounting datum",
                "requirement": "Flatness of mounting datum A shall not exceed 0.05 mm.",
                "drawing_result": "FLATNESS 0.05 specified on side view",
                "extracted_value": "0.05",
                "evidence_text": "FLATNESS 0.05",
                "evidence_type": "extracted",
                "suggested_status": "PASS",
                "severity": "Major",
                "extraction_confidence": 0.92,
                "compliance_confidence": 0.88,
                "page": 1,
                "region_description": "Side view",
                "reference_text": "SEMI-MECH-MP-010 Rev B Clause 6.1",
                "explanation": "Flatness 0.05 meets standard requirement.",
                "recommendation": "",
            },
            {
                "category": "Manufacturing & Assembly",
                "inspection_item": "Potential machining burr at deep pocket",
                "requirement": "Avoid unmachinable sharp internal corners.",
                "drawing_result": "Possible tight corner near central bore",
                "extracted_value": "",
                "evidence_text": "",
                "evidence_type": "interpreted",
                "suggested_status": "FAIL",  # Must be capped to DOUBLE_CHECK by Section 9 rules!
                "severity": "Minor",
                "extraction_confidence": 0.5,
                "compliance_confidence": 0.5,
                "page": 1,
                "region_description": "Center bore",
                "reference_text": "SEMI-DFM-GUIDE-003",
                "explanation": "AI guessed potential interference.",
                "recommendation": "Verify in CAD.",
            },
        ],
        "reference_comparisons": [],
    }

    def mock_gemini(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.5-pro",
                "candidates": [{"content": {"parts": [{"text": json.dumps(ai_payload)}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 250, "totalTokenCount": 750},
            },
        )

    registry.TEST_TRANSPORT = httpx.MockTransport(mock_gemini)
    upd = client.put("/api/agents/gemini", json={"enabled": True, "model": "gemini-2.5-pro", "api_key": "fake-test-key"})
    assert upd.status_code == 200
    assert upd.json()["has_api_key"] is True
    assert "fake-test-key" not in json.dumps(upd.json())  # key never exposed

    # 4. Upload fictional supplier drawing (contains known defect: Ø6.2 ±0.1 instead of 6.0 ±0.1)
    pdf_bytes = seed.build_fictional_drawing_pdf(extra_pages=1)
    up = client.post("/api/drawings/upload", files={"file": ("FICT-MP-1001.pdf", pdf_bytes, "application/pdf")})
    assert up.status_code == 200
    drawing_id = up.json()["id"]
    assert up.json()["page_count"] == 2

    # Verify page rendering works
    png_res = client.get(f"/api/drawings/{drawing_id}/page/1?dpi=120")
    assert png_res.status_code == 200
    assert png_res.content.startswith(b"\x89PNG")

    # 5. Create & run review synchronously (with benchmark expected issue)
    rev = client.post(
        "/api/reviews",
        json={
            "drawing_id": drawing_id,
            "product": "Wafer Prober WP-300",
            "platform": "300mm Vacuum Platform",
            "part_category": "Mounting Plate",
            "supplier": "Acme Precision Machining (Sample)",
            "project": "WP-300 Gen2",
            "reviewer": "J. Engineer",
            "selected_standard_ids": [std_id],
            "selected_reference_ids": [ref_id],
            "provider": "gemini",
            "ai_mode": "ai",
            "is_benchmark": True,
            "expected_issues": [{"description": "Oversized Ø6.2 mounting hole", "keywords": ["dim-001"], "expected_status": "FAIL"}],
        },
    )
    assert rev.status_code == 200
    review_id = rev.json()["id"]

    started = client.post(f"/api/reviews/{review_id}/start?sync=true", json={"provider": "gemini", "ai_mode": "ai"})
    assert started.status_code == 200
    data = started.json()
    assert data["status"] == "completed"
    assert data["provider"] == "gemini"

    # Deterministic rule DIM-001 must FAIL (6.2 outside 5.9-6.1)
    dim_f = next(f for f in data["findings"] if f["rule_code"] == "DIM-001")
    assert dim_f["status"] == "FAIL"
    assert dim_f["bbox"] is not None  # traceable to drawing coordinates

    # AI-only guess FAIL must be capped at DOUBLE_CHECK
    ai_guess = next(f for f in data["findings"] if "machining burr" in f["inspection_item"])
    assert ai_guess["status"] == "DOUBLE_CHECK"

    # Reference drawing comparison detects hole diameter diff (Ø6.2 vs Ø6.0)
    assert any(c["feature"] == "Hole / Feature Diameters" and c["attention_needed"] for c in data["reference_comparison"])

    # Benchmark recall is 100%
    assert data["benchmark"]["recall"] == 1.0

    # 6. Immutable rule version check: editing DIM-001 creates v2 without altering existing finding's rule_version_id
    orig_rv_id = dim_f["rule_version_id"]
    rule_id = dim_f["rule_id"]
    rule_edit = client.put(
        f"/api/rules/{rule_id}",
        json={
            "rule_code": "DIM-001",
            "title": "Updated Mounting Hole Diameter",
            "category": "Dimensions",
            "check_type": "numeric_range",
            "nominal": 6.5,
            "tol_plus": 0.1,
            "tol_minus": 0.1,
            "unit": "mm",
            "change_note": "Test version bump",
        },
    )
    assert rule_edit.status_code == 200
    assert rule_edit.json()["version"] == 2
    refreshed = client.get(f"/api/reviews/{review_id}").json()
    assert next(f for f in refreshed["findings"] if f["id"] == dim_f["id"])["rule_version_id"] == orig_rv_id

    # 7. Human verification edits + final decision + PDF report generation
    pf = client.patch(
        f"/api/reviews/{review_id}/findings/{dim_f['id']}",
        json={"reviewer_decision": "accepted", "reviewer_comment": "Confirmed Ø6.2 on sheet 1; supplier must revise to Ø6.0 ±0.1.", "resolved": False},
    )
    assert pf.status_code == 200
    assert pf.json()["reviewer_decision"] == "accepted"

    ur = client.patch(
        f"/api/reviews/{review_id}",
        json={
            "reviewer_comments": "Please revise mounting holes per SEMI-MECH-MP-010.",
            "final_assessment": "Not approved for production until Ø6.0 hole tolerance is corrected.",
            "final_decision": "Revision required",
        },
    )
    assert ur.status_code == 200
    assert ur.json()["final_decision"] == "Revision required"

    rep = client.post(f"/api/reviews/{review_id}/report")
    assert rep.status_code == 200
    assert Path(rep.json()["report_path"]).exists()

    dl = client.get(f"/api/reviews/{review_id}/report")
    assert dl.status_code == 200
    assert dl.content.startswith(b"%PDF")
    # Inspect generated PDF text to verify sections & content
    pdf_doc = fitz.open(stream=dl.content, filetype="pdf")
    full_text = "\n".join(p.get_text() for p in pdf_doc)
    embedded_images = sum(len(p.get_images()) for p in pdf_doc)
    pdf_doc.close()
    assert embedded_images > 0  # annotated drawing snapshots embedded
    assert "Drawing Snapshots with Highlighted Findings" in full_text
    assert "1. Review Information" in full_text
    assert "2. Executive Summary" in full_text
    assert "3. Detailed Engineering Review" in full_text
    assert "4. Engineering References" in full_text
    assert "5. Critical Findings" in full_text
    assert "6. Reviewer Comments" in full_text
    assert "7. Final Engineering Decision" in full_text
    assert "Revision required" in full_text
    assert "SEMI-MECH-MP-010" in full_text


def test_provider_failure_never_silently_switches_provider(client: TestClient):
    from app.services import seed
    from app.services.ai import registry

    # Only Gemini and Azure AI (Copilot) are listed
    agents = [a["provider"] for a in client.get("/api/agents").json()]
    assert agents == ["gemini", "azure"]

    registry.TEST_TRANSPORT = httpx.MockTransport(lambda _r: httpx.Response(503, json={"error": {"message": "Down"}}))
    client.put("/api/agents/gemini", json={"enabled": True, "model": "gemini-2.5-pro", "api_key": "k1"})
    client.put("/api/agents/azure", json={"enabled": True, "endpoint": "https://x.openai.azure.com", "model": "gpt-4o", "api_key": "k2"})

    up = client.post("/api/drawings/upload", files={"file": ("d.pdf", seed.build_fictional_drawing_pdf(), "application/pdf")})
    rev = client.post("/api/reviews", json={"drawing_id": up.json()["id"], "provider": "gemini", "ai_mode": "ai"}).json()
    res = client.post(f"/api/reviews/{rev['id']}/start?sync=true", json={"provider": "gemini", "ai_mode": "ai"}).json()

    assert res["status"] == "failed"
    assert res["provider"] == "gemini"
    assert "UNAVAILABLE" in res["error"] or "503" in res["error"]


def test_offline_rules_only_and_test_mode_clearly_labelled(client: TestClient):
    from app.services import seed

    up = client.post("/api/drawings/upload", files={"file": ("d.pdf", seed.build_fictional_drawing_pdf(), "application/pdf")})
    rev = client.post(
        "/api/reviews",
        json={"drawing_id": up.json()["id"], "part_category": "Mounting Plate", "provider": "gemini", "ai_mode": "test_mode"},
    ).json()
    res = client.post(f"/api/reviews/{rev['id']}/start?sync=true", json={"ai_mode": "test_mode"}).json()
    assert res["status"] == "completed"
    assert "TEST MODE" in res["ai_summary"]
    assert res["model"] == "LOCAL-TEST-MODE (No API)"


def test_five_review_limit_linked_revisions_and_permanent_delete(client: TestClient):
    from app import config
    from app.services import seed

    pdf_a = seed.build_fictional_drawing_pdf(drawing_number="FICT-LIM-1", revision="A", hole_dia="4x Ø6.2 ±0.1 THRU")
    pdf_b = seed.build_fictional_drawing_pdf(drawing_number="FICT-LIM-1", revision="B", hole_dia="4x Ø6.0 ±0.1 THRU")

    # Create 5 review containers (max_reviews_per_user default = 5)
    review_ids = []
    for i in range(5):
        up = client.post("/api/drawings/upload", files={"file": (f"dwg_{i}.pdf", pdf_a, "application/pdf")})
        assert up.status_code == 200
        rv = client.post(
            "/api/reviews",
            json={
                "drawing_id": up.json()["id"],
                "part_category": "Mounting Plate",
                "drawing_number": f"FICT-LIM-{i + 1}",
                "drawing_revision": "A",
                "ai_mode": "rules_only",
            },
        )
        assert rv.status_code == 200
        review_ids.append(rv.json()["id"])

    quota = client.get("/api/reviews/quota").json()
    assert quota["used"] == 5 and quota["limit"] == 5 and quota["full"] is True

    # 6th container must be blocked with 409 REVIEW_LIMIT_REACHED
    up6 = client.post("/api/drawings/upload", files={"file": ("dwg_6.pdf", pdf_a, "application/pdf")})
    blocked = client.post(
        "/api/reviews",
        json={"drawing_id": up6.json()["id"], "part_category": "Mounting Plate", "ai_mode": "rules_only"},
    )
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "REVIEW_LIMIT_REACHED"

    # Run Rev A on container #1, then upload linked Rev B into the SAME container (must NOT consume a 6th slot)
    target_id = review_ids[0]
    s1 = client.post(f"/api/reviews/{target_id}/start?sync=true", json={"ai_mode": "rules_only"})
    assert s1.status_code == 200
    assert next(f for f in s1.json()["findings"] if f["rule_code"] == "DIM-001")["status"] == "FAIL"

    up_rev_b = client.post("/api/drawings/upload", files={"file": ("dwg_revB.pdf", pdf_b, "application/pdf")})
    linked = client.post(
        f"/api/reviews/{target_id}/revisions?sync=true",
        json={"drawing_id": up_rev_b.json()["id"], "drawing_revision": "B", "ai_mode": "rules_only"},
    )
    assert linked.status_code == 200
    ldata = linked.json()
    assert ldata["revision_seq"] == 2
    assert ldata["drawing_revision"] == "B"
    assert len(ldata["revisions"]) == 1
    assert ldata["revisions"][0]["has_report"] is True
    # Corrected Ø6.0 hole now PASSes DIM-001!
    assert next(f for f in ldata["findings"] if f["rule_code"] == "DIM-001")["status"] == "PASS"

    # Archived Rev A PDF report is downloadable
    arch_id = ldata["revisions"][0]["id"]
    arch_pdf = client.get(f"/api/reviews/{target_id}/revisions/{arch_id}/report")
    assert arch_pdf.status_code == 200 and arch_pdf.content.startswith(b"%PDF")

    # Quota is still 5 / 5
    assert client.get("/api/reviews/quota").json()["used"] == 5

    # Generate final report for container #1, then permanently delete it -> files removed & slot freed
    rep = client.post(f"/api/reviews/{target_id}/report").json()
    rep_file = Path(rep["report_path"])
    assert rep_file.exists()
    dwg_files_before = list(config.data_path("drawings").glob("*.pdf"))

    deleted = client.delete(f"/api/reviews/{target_id}")
    assert deleted.status_code == 200 and deleted.json()["permanent"] is True
    assert not rep_file.exists()
    dwg_files_after = list(config.data_path("drawings").glob("*.pdf"))
    assert len(dwg_files_after) < len(dwg_files_before)
    assert client.get("/api/reviews/quota").json()["used"] == 4

    # Creating a new review now succeeds (back to 5 / 5), and auto_delete_oldest=True works at 5 / 5
    ok_new = client.post(
        "/api/reviews",
        json={"drawing_id": up6.json()["id"], "part_category": "Mounting Plate", "ai_mode": "rules_only"},
    )
    assert ok_new.status_code == 200
    assert client.get("/api/reviews/quota").json()["used"] == 5

    up7 = client.post("/api/drawings/upload", files={"file": ("dwg_7.pdf", pdf_b, "application/pdf")})
    auto_del = client.post(
        "/api/reviews",
        json={
            "drawing_id": up7.json()["id"],
            "part_category": "Mounting Plate",
            "ai_mode": "rules_only",
            "auto_delete_oldest": True,
        },
    )
    assert auto_del.status_code == 200
    assert client.get("/api/reviews/quota").json()["used"] == 5


def test_local_and_google_signin_per_user_isolation_and_logout(client: TestClient):
    from app.services import auth_service, seed

    def mock_tokeninfo(req: httpx.Request) -> httpx.Response:
        if "oauth2.googleapis.com/tokeninfo" in str(req.url):
            return httpx.Response(
                200,
                json={
                    "aud": "test-client-id.apps.googleusercontent.com",
                    "sub": "google-sub-123",
                    "email": "engineer@example.com",
                    "name": "Test Engineer",
                    "picture": "https://example.com/avatar.png",
                },
            )
        return httpx.Response(404)

    auth_service.OAUTH_TRANSPORT = httpx.MockTransport(mock_tokeninfo)

    # Create a review while unauthenticated (owner_id = local-user)
    up_local = client.post("/api/drawings/upload", files={"file": ("local.pdf", seed.build_fictional_drawing_pdf(), "application/pdf")})
    client.post("/api/reviews", json={"drawing_id": up_local.json()["id"], "ai_mode": "rules_only"}).raise_for_status()
    assert client.get("/api/reviews/quota").json()["used"] == 1

    # 1. Instant local profile sign-in isolates reviews to that email
    loc_login = client.post("/api/auth/local-login", json={"name": "Ashraf", "email": "ashraf@company.com"})
    assert loc_login.status_code == 200
    assert loc_login.json()["authenticated"] is True
    assert client.get("/api/reviews/quota").json()["owner_id"] == "ashraf@company.com"
    assert client.get("/api/reviews/quota").json()["used"] == 0

    # 2. Configure single Google Client ID (no secret/redirect URI needed) & sign in via Google GIS token
    cfg = client.put(
        "/api/auth/google/config",
        json={"client_id": "test-client-id.apps.googleusercontent.com"},
    )
    assert cfg.status_code == 200
    assert cfg.json()["google_configured"] is True

    g_res = client.post("/api/auth/google/token", json={"credential": "mock-google-id-token"})
    assert g_res.status_code == 200
    assert g_res.json()["user"]["email"] == "engineer@example.com"
    assert g_res.json()["user"]["provider"] == "google"

    me = client.get("/api/auth/me").json()
    assert me["authenticated"] is True
    assert me["user"]["email"] == "engineer@example.com"

    # Signed-in Google user gets an isolated review container quota (0 used, separate from local-user & local login)
    assert client.get("/api/reviews/quota").json()["used"] == 0
    assert len(client.get("/api/reviews").json()) == 0

    up_sso = client.post("/api/drawings/upload", files={"file": ("sso.pdf", seed.build_fictional_drawing_pdf(), "application/pdf")})
    client.post("/api/reviews", json={"drawing_id": up_sso.json()["id"], "ai_mode": "rules_only"}).raise_for_status()
    assert client.get("/api/reviews/quota").json()["used"] == 1

    # Logout clears session cookie -> returns to local-user scope
    out = client.post("/api/auth/logout")
    assert out.status_code == 200
    assert client.get("/api/auth/me").json()["authenticated"] is False
    assert client.get("/api/reviews/quota").json()["owner_id"] == "local-user"
