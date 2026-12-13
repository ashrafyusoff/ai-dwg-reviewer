# Deployment Stages & Scalability Guide

This project is architected to start as a **single-user local Windows application (Stage 1)** and scale cleanly to a **department server (Stage 2)** and **company-wide platform (Stage 3)** without rewriting the core engineering review engine.

---

## Stage 1 — Local Single-User Workstation (Default)

- **Database:** Local SQLite (`application_data/reviewer.db`, WAL mode).
- **File Storage:** Local disk (`application_data/`).
- **Credentials:** Windows Credential Manager (`keyring`) + optional `.env`.
- **Review Container Cap:** Enforced at **5 active review containers** per user (`max_reviews_per_user: 5`), keeping local disk clean while supporting unlimited **linked revisions** inside each container and **visual PDF report export** (with embedded annotated drawing snapshots) before permanent deletion.
- **Startup:** Run `start.bat` or `.\start.ps1`.

---

## Stage 2 — Department Pilot (5–20 Engineers)

Use the ready-made Docker stack in `deploy/`:

1. **PostgreSQL Database (`MDR_DATABASE_URL`)**
   - `backend/app/database.py` automatically switches between SQLite and PostgreSQL connection pooling (`psycopg[binary]`).
   - Schema changes are tracked via **Alembic** (`backend/alembic/`). Run `alembic upgrade head` on startup.
2. **Shared File Storage (`MDR_DATA_DIR` / `MDR_STORAGE_BACKEND`)**
   - Mount an internal NAS/SMB/NFS share or Azure Files volume to `/data/application_data`, or implement an Azure Blob adapter in `backend/app/services/storage.py`.
3. **Corporate SSO & Enterprise AI Policy**
   - Place the Nginx + FastAPI deployment behind **Microsoft Entra ID (Azure AD)** OAuth2/OIDC reverse proxy (e.g., `oauth2-proxy` or Azure App Service EasyAuth) and map the authenticated user email/UPN to `owner_id` and `reviewer`.
   - Store **Azure AI** credentials in **Azure Key Vault** or **Managed Identity** instead of per-user keyring, and disable free-tier personal providers (`gemini`/`deepseek`) in production environments.
4. **Launch with Docker Compose:**
   ```bash
   docker compose -f deploy/docker-compose.yml up -d --build
   ```

---

## Stage 3 — Company-Wide Production

1. **Concurrent Job Queue (Redis + Worker Pool)**
   - Move `review_engine.run_review` out of FastAPI's in-process `BackgroundTasks` into dedicated ARQ/Celery workers backed by the `redis` service included in `deploy/docker-compose.yml` so multiple engineers uploading large A0/A1 multi-page drawings never contend for CPU/OCR resources.
2. **Vector Search at Scale (`pgvector`)**
   - `deploy/docker-compose.yml` uses `pgvector/pgvector:pg16`. Migrate RAG chunk embeddings from in-memory BM25/TF-IDF into `pgvector` HNSW indexes + PostgreSQL full-text `tsvector` for tens of thousands of company standards.
3. **High Availability & Governance**
   - Use Managed PostgreSQL with automated daily backups and Point-in-Time Recovery (PITR), separate `dev`/`staging`/`prod` environments, and role-based access control (Reviewer, Approver, Standards Admin).
