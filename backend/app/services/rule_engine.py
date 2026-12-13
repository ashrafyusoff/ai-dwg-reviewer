"""Deterministic engineering rule engine.

Numerical compliance is computed here with ordinary programming logic. The AI
is never trusted to decide whether a number is in tolerance. AI-located values
can be evaluated, but if the value is not corroborated by extracted PDF text
the result is capped at DOUBLE-CHECK.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .extraction import find_text_location, normalize_material, to_float
from .units import UnitError, convert, normalize_unit

PASS, FAIL, DOUBLE_CHECK, NOT_CHECKED = "PASS", "FAIL", "DOUBLE_CHECK", "NOT_CHECKED"
STATUSES = [PASS, FAIL, DOUBLE_CHECK, NOT_CHECKED]
EPS = 1e-9
LOW_EXTRACTION_CONF = 0.6

CHECK_TYPES = {
    "numeric_range": "Numerical range / tolerance compliance",
    "exact_value": "Exact value",
    "required_info": "Required information present",
    "material": "Material specification",
    "tolerance": "Tolerance specification",
    "thread_hole": "Thread and hole specification",
    "surface_finish": "Surface finish / treatment",
    "manual": "Manual engineering inspection",
    "ai_qualitative": "Qualitative AI-assisted check",
}

FEATURE_TYPES = ["diameter", "linear", "radius", "chamfer", "angle", "thread", "roughness", "gdt", "material", "surface_treatment", "heat_treatment", "counterbore", "countersink"]

REQUIRED_INFO_FIELDS = {
    "drawing_number": "Drawing number",
    "revision": "Revision",
    "title": "Drawing title",
    "scale": "Scale",
    "units": "Units",
    "material": "Material specification",
    "finish": "Surface treatment / finish",
    "general_tolerance": "General tolerance",
    "projection": "Projection method",
    "drawn_by": "Drawn by",
    "checked_by": "Checked by",
    "approved_by": "Approved by",
    "date": "Date",
    "roughness": "Surface roughness callout",
    "gdt": "Geometric tolerancing",
    "thread": "Thread specification",
}


@dataclass
class RuleResult:
    status: str
    inspection_item: str
    requirement: str
    drawing_result: str = ""
    extracted_value: str = ""
    evidence_text: str = ""
    evidence_type: str = "none"  # extracted | interpreted | none
    explanation: str = ""
    recommendation: str = ""
    extraction_confidence: float | None = None
    compliance_confidence: float | None = None
    page: int | None = None
    bbox: list | None = None
    details: dict = field(default_factory=dict)


def _lower(s: str) -> str:
    return (s or "").strip().lower()


def rule_applies(rule: dict, ctx: dict) -> bool:
    def ok(values: list, actual: str) -> bool:
        vals = [v.strip().lower() for v in (values or []) if str(v).strip()]
        if not vals or any(v in ("*", "all", "any") for v in vals):
            return True
        a = _lower(actual)
        if not a:
            return False
        return any(v == a or v in a or a in v for v in vals)

    return (
        ok(rule.get("applicable_products"), ctx.get("product", ""))
        and ok(rule.get("applicable_platforms"), ctx.get("platform", ""))
        and ok(rule.get("applicable_part_categories"), ctx.get("part_category", ""))
    )


def acceptance_range(rule: dict) -> tuple[float | None, float | None]:
    nominal = rule.get("nominal")
    if nominal is not None and (rule.get("tol_plus") is not None or rule.get("tol_minus") is not None):
        tp = rule.get("tol_plus") or 0.0
        tm = rule.get("tol_minus")
        tm = abs(tm) if tm is not None else tp
        return nominal - tm, nominal + abs(tp)
    lo, hi = rule.get("min_value"), rule.get("max_value")
    if nominal is not None and lo is None and hi is None:
        return nominal, nominal
    return lo, hi


def requirement_text(rule: dict) -> str:
    unit = rule.get("unit") or ""
    nominal = rule.get("nominal")
    if rule.get("required_value"):
        base = rule["required_value"]
    elif nominal is not None and (rule.get("tol_plus") is not None or rule.get("tol_minus") is not None):
        tp, tm = rule.get("tol_plus") or 0, rule.get("tol_minus")
        tm = abs(tm) if tm is not None else tp
        base = f"{nominal:g} ±{tp:g} {unit}".strip() if math.isclose(tp, tm) else f"{nominal:g} +{tp:g}/-{tm:g} {unit}".strip()
    elif rule.get("min_value") is not None or rule.get("max_value") is not None:
        lo, hi = rule.get("min_value"), rule.get("max_value")
        if lo is not None and hi is not None:
            base = f"{lo:g} – {hi:g} {unit}".strip()
        elif lo is not None:
            base = f"≥ {lo:g} {unit}".strip()
        else:
            base = f"≤ {hi:g} {unit}".strip()
    elif rule.get("allowed_values"):
        base = "One of: " + ", ".join(map(str, rule["allowed_values"]))
    else:
        base = rule.get("description") or rule.get("title", "")
    if rule.get("acceptance_criteria"):
        base = f"{base} (Acceptance: {rule['acceptance_criteria']})"
    return base


def _keyword_ok(feature: dict, keyword: str) -> bool:
    if not keyword:
        return True
    hay = " ".join([feature.get("raw", ""), feature.get("label", ""), feature.get("extra", {}).get("context", "")]).lower()
    return all(k.strip() in hay for k in keyword.lower().split("&") if k.strip())


def _candidates(extraction: dict, rule: dict) -> list[dict]:
    ft = rule.get("feature_type") or ""
    kw = rule.get("feature_keyword") or ""
    out = []
    for f in extraction.get("features", []):
        if ft and f["type"] != ft:
            continue
        if not _keyword_ok(f, kw):
            continue
        out.append(f)
    return out


def _convert_value(value: float, f_unit: str, r_unit: str) -> tuple[float, str | None]:
    """Convert feature value into rule unit. Returns (value, warning)."""
    fu, ru = normalize_unit(f_unit), normalize_unit(r_unit)
    if not ru or fu == ru:
        return value, None
    if not fu:
        return value, f"Drawing unit not stated; value assumed to be in {r_unit} for comparison."
    try:
        return convert(value, fu, ru), None
    except UnitError as exc:
        return value, str(exc)


def _status_from_extraction(status: str, conf: float, evidence_type: str, warnings: list[str]) -> str:
    """Cap status when evidence is weak (never PASS/FAIL on low confidence)."""
    if status in (PASS, FAIL):
        if evidence_type != "extracted" or conf < LOW_EXTRACTION_CONF or warnings:
            return DOUBLE_CHECK
    return status


def _fmt(v: float | None) -> str:
    return "—" if v is None else f"{v:g}"


def _feature_display(f: dict) -> str:
    return f.get("raw") or _fmt(f.get("value"))


def _ai_candidate(ai_eval: dict | None, extraction: dict) -> dict | None:
    """Turn an AI rule evaluation into a pseudo feature, corroborated if possible."""
    if not ai_eval:
        return None
    val = ai_eval.get("numeric_value")
    if val is None:
        val = to_float(str(ai_eval.get("value_found") or "").strip()) if ai_eval.get("value_found") else None
    if val is None:
        return None
    evidence = ai_eval.get("evidence_text") or ai_eval.get("value_found") or ""
    loc = find_text_location(extraction, evidence, ai_eval.get("page"))
    corroborated = bool(loc) and (f"{val:g}" in loc["text"].replace(",", ".") or str(val) in loc["text"])
    return {
        "id": "AI",
        "type": "ai_located",
        "raw": evidence or f"{val:g}",
        "value": float(val),
        "unit": ai_eval.get("unit") or "",
        "upper_dev": ai_eval.get("upper_dev"),
        "lower_dev": ai_eval.get("lower_dev"),
        "page": (loc or {}).get("page") or ai_eval.get("page"),
        "bbox": (loc or {}).get("bbox") or ai_eval.get("region"),
        "source": "vector" if corroborated else "ai",
        "confidence": min(float(ai_eval.get("confidence") or 0.5), (loc or {}).get("confidence", 1.0)) if corroborated else min(float(ai_eval.get("confidence") or 0.5), 0.55),
        "corroborated": corroborated,
        "extra": {},
    }


class RuleEngine:
    def __init__(self, extraction: dict):
        self.x = extraction
        self.units = (extraction.get("units") or {}).get("value") or ""

    def evaluate(self, rule: dict, ai_eval: dict | None = None) -> RuleResult:
        ct = rule.get("check_type", "manual")
        fn = getattr(self, f"_check_{ct}", None)
        if fn is None:
            return RuleResult(NOT_CHECKED, rule.get("title", ""), requirement_text(rule), explanation=f"Unknown check type '{ct}'.")
        res: RuleResult = fn(rule, ai_eval)
        if not res.inspection_item:
            res.inspection_item = rule.get("title", "")
        if not res.requirement:
            res.requirement = requirement_text(rule)
        return res

    # ------------------------------------------------------------ numeric range
    def _check_numeric_range(self, rule: dict, ai_eval: dict | None) -> RuleResult:
        lo, hi = acceptance_range(rule)
        req = requirement_text(rule)
        if lo is None and hi is None:
            return RuleResult(NOT_CHECKED, rule["title"], req, explanation="Rule has no numeric limits defined.")
        r_unit = rule.get("unit") or ""
        cands = _candidates(self.x, rule)
        nominal = rule.get("nominal")
        if nominal is not None and cands:
            half = max(abs((hi or nominal) - (lo or nominal)) / 2, 0.01)
            window = max(5 * half, 0.15 * abs(nominal), 0.05)
            near = []
            for f in cands:
                if f.get("value") is None:
                    continue
                v, _ = _convert_value(f["value"], f.get("unit", ""), r_unit)
                if abs(v - nominal) <= window:
                    near.append(f)
            cands = near
        cands = [f for f in cands if f.get("value") is not None]
        ai_c = _ai_candidate(ai_eval, self.x)
        if not cands and ai_c:
            cands = [ai_c]
        if not cands:
            return RuleResult(
                NOT_CHECKED,
                rule["title"],
                req,
                drawing_result="No matching dimension found in extracted drawing text.",
                explanation="The rule engine could not locate a dimension matching this rule (feature type"
                + (f" '{rule.get('feature_type')}'" if rule.get("feature_type") else "")
                + (f", keyword '{rule.get('feature_keyword')}'" if rule.get("feature_keyword") else "")
                + "). Verify manually.",
                recommendation="Locate the dimension on the drawing and enter the value as a correction.",
            )
        evals = []
        for f in cands:
            v, warn = _convert_value(f["value"], f.get("unit", ""), r_unit)
            warnings = [warn] if warn else []
            ok_nom = (lo is None or v >= lo - EPS) and (hi is None or v <= hi + EPS)
            band_note = ""
            status = PASS if ok_nom else FAIL
            # drawing tolerance band must lie inside the acceptance range when rule is tolerance based
            if ok_nom and f.get("upper_dev") is not None and rule.get("nominal") is not None and (rule.get("tol_plus") is not None or rule.get("tol_minus") is not None):
                d_hi = v + convert_dev(f.get("upper_dev"), f.get("unit", ""), r_unit)
                d_lo = v + convert_dev(f.get("lower_dev") if f.get("lower_dev") is not None else -(f.get("upper_dev") or 0), f.get("unit", ""), r_unit)
                if (lo is not None and d_lo < lo - EPS) or (hi is not None and d_hi > hi + EPS):
                    status = FAIL
                    band_note = f"Drawing tolerance permits {d_lo:g}–{d_hi:g} {r_unit}, outside the acceptance range {_fmt(lo)}–{_fmt(hi)} {r_unit}."
            evidence_type = "extracted" if f.get("source") in ("vector", "ocr") and f.get("id") != "AI" or f.get("corroborated") else "interpreted"
            conf = float(f.get("confidence") or 0)
            if f.get("source") == "ocr":
                warnings.append("Value read by OCR.")
            final = _status_from_extraction(status, conf, evidence_type, warnings)
            evals.append((f, v, status, final, warnings, band_note, evidence_type, conf))
        finals = {e[3] for e in evals}
        primary = min(evals, key=lambda e: abs(e[1] - nominal) if nominal is not None else 0)
        f, v, status, final, warnings, band_note, evidence_type, conf = primary
        if len(finals) > 1:
            final = DOUBLE_CHECK
        if len(evals) > 1:
            others = ", ".join(_feature_display(e[0]) for e in evals if e is not primary)
            warnings.append(f"{len(evals)} candidate dimensions matched ({others}); the closest was evaluated.")
        expl = f"Extracted value {v:g} {r_unit} compared with acceptance range {_fmt(lo)}–{_fmt(hi)} {r_unit}: computed {status}."
        if band_note:
            expl += " " + band_note
        if final != status:
            expl += " Status set to DOUBLE-CHECK because " + (
                "the value was only interpreted by AI from the image and is not corroborated by PDF text." if evidence_type != "extracted" else
                "of low extraction confidence or ambiguity: " + " ".join(warnings) if (warnings or conf < LOW_EXTRACTION_CONF) else "candidates disagree."
            )
        elif warnings:
            expl += " Notes: " + " ".join(warnings)
        return RuleResult(
            final,
            rule["title"],
            req,
            drawing_result=f"{_feature_display(f)}" + (f" (converted: {v:g} {r_unit})" if normalize_unit(f.get("unit")) not in ("", normalize_unit(r_unit)) else ""),
            extracted_value=f"{v:g}",
            evidence_text=f.get("extra", {}).get("context") or f.get("raw", ""),
            evidence_type=evidence_type,
            explanation=expl,
            recommendation="Request supplier to correct the dimension/tolerance to meet the requirement." if final == FAIL else "",
            extraction_confidence=round(conf, 3),
            compliance_confidence=0.98 if final in (PASS, FAIL) else 0.5,
            page=f.get("page"),
            bbox=f.get("bbox"),
            details={"candidates": [e[0].get("raw") for e in evals], "computed_status": status},
        )

    # ------------------------------------------------------------ exact value
    def _check_exact_value(self, rule: dict, ai_eval: dict | None) -> RuleResult:
        req = requirement_text(rule)
        if rule.get("nominal") is not None:
            r = dict(rule)
            r["tol_plus"], r["tol_minus"] = 0.0, 0.0
            r["min_value"] = r["max_value"] = None
            res = self._check_numeric_range(r, ai_eval)
            res.requirement = req
            return res
        target = _lower(rule.get("required_value"))
        if not target:
            return RuleResult(NOT_CHECKED, rule["title"], req, explanation="No required value defined.")
        field_name = rule.get("feature_type") or ""
        tb = self.x.get("title_block", {})
        if field_name in tb:
            val = tb[field_name]
            ok = _lower(val["value"]) == target or re.sub(r"\s+", "", _lower(val["value"])) == re.sub(r"\s+", "", target)
            status = _status_from_extraction(PASS if ok else FAIL, val["confidence"], "extracted", [])
            return RuleResult(status, rule["title"], req, drawing_result=val["value"], extracted_value=val["value"], evidence_text=val["value"], evidence_type="extracted", explanation=f"Title block {field_name} = '{val['value']}', required '{rule.get('required_value')}'.", extraction_confidence=val["confidence"], compliance_confidence=0.95, page=val["page"], bbox=val["bbox"])
        # search features / runs for the exact text
        loc = find_text_location(self.x, rule["required_value"])
        if loc:
            return RuleResult(_status_from_extraction(PASS, loc["confidence"], "extracted", []), rule["title"], req, drawing_result=loc["text"], extracted_value=rule["required_value"], evidence_text=loc["text"], evidence_type="extracted", explanation="Required text found on the drawing.", extraction_confidence=loc["confidence"], compliance_confidence=0.9, page=loc["page"], bbox=loc["bbox"])
        return self._missing(rule, req, "Required value not found in extracted text.")

    def _missing(self, rule: dict, req: str, what: str) -> RuleResult:
        if rule.get("mandatory"):
            ocr = bool(self.x.get("ocr_pages"))
            status = DOUBLE_CHECK if ocr else FAIL
            expl = f"{what} The requirement is mandatory."
            if ocr:
                expl += " Because OCR was used, absence cannot be confirmed; verify manually."
            return RuleResult(status, rule["title"], req, drawing_result="Not found", explanation=expl, recommendation="Request supplier to add the missing information.", compliance_confidence=0.85 if status == FAIL else 0.5)
        return RuleResult(DOUBLE_CHECK, rule["title"], req, drawing_result="Not found", explanation=f"{what} Missing information is not automatically a failure because the rule is not marked mandatory.", recommendation="Confirm whether this information is required.", compliance_confidence=0.5)

    # ------------------------------------------------------------ required info
    def _check_required_info(self, rule: dict, ai_eval: dict | None) -> RuleResult:
        fld = rule.get("feature_type") or rule.get("required_value") or ""
        label = REQUIRED_INFO_FIELDS.get(fld, fld or rule["title"])
        req = rule.get("description") or f"{label} must be specified on the drawing."
        x = self.x
        found = None
        if fld in x.get("title_block", {}):
            v = x["title_block"][fld]
            found = (v["value"], v["page"], v["bbox"], v["confidence"])
        elif fld == "units" and x.get("units", {}).get("value"):
            u = x["units"]
            loc = find_text_location(x, u["evidence"])
            found = (f"{u['value']} ({u['evidence']})", (loc or {}).get("page"), (loc or {}).get("bbox"), u["confidence"])
        elif fld == "general_tolerance" and x.get("general_tolerance", {}).get("value"):
            g = x["general_tolerance"]
            loc = find_text_location(x, g["value"][:40])
            found = (g["value"], (loc or {}).get("page"), (loc or {}).get("bbox"), g["confidence"])
        elif fld == "projection" and x.get("projection"):
            loc = find_text_location(x, x["projection"].split()[0] + " ANGLE")
            found = (x["projection"], (loc or {}).get("page"), (loc or {}).get("bbox"), 0.9)
        elif fld == "material" and x.get("materials"):
            f = next(f for f in x["features"] if f["type"] == "material")
            found = (", ".join(x["materials"]), f["page"], f["bbox"], f["confidence"])
        elif fld == "finish" and x.get("surface_treatments"):
            f = next(f for f in x["features"] if f["type"] == "surface_treatment")
            found = (", ".join(x["surface_treatments"]), f["page"], f["bbox"], f["confidence"])
        elif fld in ("roughness", "gdt", "thread"):
            feats = [f for f in x.get("features", []) if f["type"] == fld]
            if feats:
                found = (", ".join(sorted({f["raw"] for f in feats})[:8]), feats[0]["page"], feats[0]["bbox"], max(f["confidence"] for f in feats))
        if found is None and ai_eval and ai_eval.get("value_found"):
            loc = find_text_location(x, ai_eval.get("evidence_text") or ai_eval["value_found"], ai_eval.get("page"))
            if loc:
                found = (ai_eval["value_found"], loc["page"], loc["bbox"], loc["confidence"])
            else:
                return RuleResult(DOUBLE_CHECK, rule["title"], req, drawing_result=f"AI reports: {ai_eval['value_found']}", extracted_value=str(ai_eval["value_found"]), evidence_text=ai_eval.get("evidence_text", ""), evidence_type="interpreted", explanation="Not found in extracted PDF text; the AI reported it from the drawing image. Verify on the drawing.", extraction_confidence=min(float(ai_eval.get("confidence") or 0.5), 0.55), compliance_confidence=0.5, page=ai_eval.get("page"), bbox=ai_eval.get("region"))
        if found is None:
            return self._missing(rule, req, f"{label} was not found in the extracted drawing text.")
        value, page, bbox, conf = found
        status = _status_from_extraction(PASS, conf, "extracted", [])
        return RuleResult(status, rule["title"], req, drawing_result=str(value), extracted_value=str(value)[:200], evidence_text=str(value), evidence_type="extracted", explanation=f"{label} found: '{value}'." + (" Low extraction confidence – verify." if status != PASS else ""), extraction_confidence=round(conf, 3), compliance_confidence=0.95 if status == PASS else 0.5, page=page, bbox=bbox)

    # ------------------------------------------------------------ material
    def _check_material(self, rule: dict, ai_eval: dict | None) -> RuleResult:
        allowed = [normalize_material(str(a)) for a in rule.get("allowed_values") or [] if str(a).strip()]
        req = requirement_text(rule)
        mats = [f for f in self.x.get("features", []) if f["type"] == "material"]
        if not mats:
            if ai_eval and ai_eval.get("value_found"):
                return RuleResult(DOUBLE_CHECK, rule["title"], req, drawing_result=f"AI reports: {ai_eval['value_found']}", extracted_value=str(ai_eval["value_found"]), evidence_type="interpreted", explanation="Material not found in extracted text; AI-reported value requires verification.", extraction_confidence=0.5, compliance_confidence=0.4, page=ai_eval.get("page"), bbox=ai_eval.get("region"))
            return self._missing(rule, req, "No material specification found in extracted text.")
        labels = sorted({m["label"] for m in mats})
        if not allowed:
            return RuleResult(DOUBLE_CHECK, rule["title"], req, drawing_result=", ".join(labels), extracted_value=", ".join(labels), evidence_type="extracted", explanation="Rule defines no allowed materials; verify manually.", page=mats[0]["page"], bbox=mats[0]["bbox"])
        bad = [l for l in labels if not any(l == a or l.startswith(a) or a.startswith(l) for a in allowed)]
        conf = min(m["confidence"] for m in mats)
        status = FAIL if bad else PASS
        target = next((m for m in mats if m["label"] in bad), mats[0])
        final = _status_from_extraction(status, conf, "extracted", [] if len(labels) == 1 else ([f"Multiple materials found: {', '.join(labels)}"] if status == PASS else []))
        return RuleResult(final, rule["title"], req, drawing_result=", ".join(labels), extracted_value=", ".join(labels), evidence_text=target.get("extra", {}).get("context", target["raw"]), evidence_type="extracted", explanation=(f"Material(s) {', '.join(bad)} not in allowed list {', '.join(allowed)}." if bad else f"Material {', '.join(labels)} is in the allowed list."), recommendation="Confirm material with supplier / update drawing." if bad else "", extraction_confidence=round(conf, 3), compliance_confidence=0.95, page=target["page"], bbox=target["bbox"])

    # ------------------------------------------------------------ tolerance
    def _check_tolerance(self, rule: dict, ai_eval: dict | None) -> RuleResult:
        req = requirement_text(rule)
        cands = _candidates(self.x, rule)
        if rule.get("nominal") is not None:
            cands = [f for f in cands if f.get("value") is not None and abs(f["value"] - rule["nominal"]) <= max(0.15 * abs(rule["nominal"]), 0.05)]
        if not cands:
            return RuleResult(NOT_CHECKED, rule["title"], req, drawing_result="No matching toleranced feature found.", explanation="No feature matching the rule was extracted.")
        lo, hi = rule.get("min_value"), rule.get("max_value")
        r_unit = rule.get("unit") or ""
        issues, checked, untoleranced = [], 0, []
        for f in cands:
            if f.get("upper_dev") is None and f.get("lower_dev") is None:
                if f.get("fit"):
                    continue
                untoleranced.append(f)
                continue
            band = (f.get("upper_dev") or 0) - (f.get("lower_dev") or 0)
            band = convert_dev(band, f.get("unit", ""), r_unit)
            checked += 1
            if (lo is not None and band < lo - EPS) or (hi is not None and band > hi + EPS):
                issues.append((f, band))
        if lo is None and hi is None:
            # presence check: all matching features must carry a tolerance (or general tolerance applies)
            if untoleranced:
                gt = (self.x.get("general_tolerance") or {}).get("value")
                f = untoleranced[0]
                if gt:
                    return RuleResult(DOUBLE_CHECK, rule["title"], req, drawing_result=f"{len(untoleranced)} feature(s) without explicit tolerance (general tolerance '{gt}' present)", evidence_text=f.get("raw"), evidence_type="extracted", explanation="Features without explicit tolerance fall under the general tolerance; confirm this is acceptable for these features.", extraction_confidence=f["confidence"], page=f["page"], bbox=f["bbox"])
                status = FAIL if rule.get("mandatory") else DOUBLE_CHECK
                status = _status_from_extraction(status, f["confidence"], "extracted", [])
                return RuleResult(status, rule["title"], req, drawing_result=f"{len(untoleranced)} feature(s) without tolerance, e.g. {', '.join(x['raw'] for x in untoleranced[:5])}", evidence_text=f.get("raw"), evidence_type="extracted", explanation="No explicit tolerance and no general tolerance found.", recommendation="Request tolerances for these features.", extraction_confidence=f["confidence"], compliance_confidence=0.85, page=f["page"], bbox=f["bbox"])
            f = cands[0]
            return RuleResult(_status_from_extraction(PASS, min(c["confidence"] for c in cands), "extracted", []), rule["title"], req, drawing_result=f"All {len(cands)} matching features toleranced", evidence_type="extracted", explanation="Every matching feature carries an explicit tolerance or fit.", extraction_confidence=min(c["confidence"] for c in cands), compliance_confidence=0.9, page=f["page"], bbox=f["bbox"])
        if not checked:
            return RuleResult(NOT_CHECKED, rule["title"], req, drawing_result="Matching features have no explicit numeric tolerance.", explanation="Tolerance band could not be computed.")
        if issues:
            f, band = issues[0]
            status = _status_from_extraction(FAIL, f["confidence"], "extracted", [])
            return RuleResult(status, rule["title"], req, drawing_result=f"{f['raw']} (band {band:g} {r_unit})", extracted_value=f"{band:g}", evidence_text=f.get("extra", {}).get("context", f["raw"]), evidence_type="extracted", explanation=f"{len(issues)} of {checked} toleranced features have a tolerance band outside {_fmt(lo)}–{_fmt(hi)} {r_unit}: " + ", ".join(i[0]["raw"] for i in issues[:6]), recommendation="Review tolerance with supplier (manufacturability / function).", extraction_confidence=f["confidence"], compliance_confidence=0.95, page=f["page"], bbox=f["bbox"])
        f = cands[0]
        return RuleResult(_status_from_extraction(PASS, f["confidence"], "extracted", []), rule["title"], req, drawing_result=f"{checked} toleranced features within limits", evidence_type="extracted", explanation=f"All {checked} tolerance bands are within {_fmt(lo)}–{_fmt(hi)} {r_unit}.", extraction_confidence=f["confidence"], compliance_confidence=0.95, page=f["page"], bbox=f["bbox"])

    # ------------------------------------------------------------ thread / hole
    def _check_thread_hole(self, rule: dict, ai_eval: dict | None) -> RuleResult:
        req = requirement_text(rule)
        ft = rule.get("feature_type") or "thread"
        r = dict(rule)
        r["feature_type"] = ft
        cands = _candidates(self.x, r)
        if not cands:
            return RuleResult(NOT_CHECKED, rule["title"], req, drawing_result=f"No {ft} callouts found.", explanation=f"No {ft} specification was extracted from the drawing text.")
        allowed = [re.sub(r"\s+", "", str(a)).upper().replace("X", "x") for a in rule.get("allowed_values") or [] if str(a).strip()]
        lo, hi = rule.get("min_value"), rule.get("max_value")
        bad = []
        for f in cands:
            spec = (f.get("label") or f.get("raw") or "").upper().replace("X", "x")
            base = spec.split("x")[0]
            if allowed and not any(spec == a or base == a or spec.startswith(a + "x") for a in allowed):
                bad.append((f, f"{spec} not in allowed list"))
                continue
            v = f.get("value")
            if v is not None and ((lo is not None and v < lo - EPS) or (hi is not None and v > hi + EPS)):
                bad.append((f, f"size {v:g} outside {_fmt(lo)}–{_fmt(hi)}"))
            if rule.get("mandatory") and ft == "thread" and not f.get("extra", {}).get("thru") and f.get("extra", {}).get("depth") is None:
                bad.append((f, f"{spec}: thread depth / THRU not specified"))
        conf = min(f["confidence"] for f in cands)
        if bad:
            f, why = bad[0]
            status = _status_from_extraction(FAIL, f["confidence"], "extracted", [])
            return RuleResult(status, rule["title"], req, drawing_result="; ".join(b[1] for b in bad[:6]), extracted_value=", ".join(sorted({c.get('label') or c['raw'] for c in cands}))[:200], evidence_text=f.get("extra", {}).get("context", f["raw"]), evidence_type="extracted", explanation=f"{len(bad)} issue(s) among {len(cands)} {ft} callouts.", recommendation="Request supplier to use a standard / permitted specification.", extraction_confidence=round(f["confidence"], 3), compliance_confidence=0.95, page=f["page"], bbox=f["bbox"])
        f = cands[0]
        return RuleResult(_status_from_extraction(PASS, conf, "extracted", []), rule["title"], req, drawing_result=", ".join(sorted({c.get('label') or c['raw'] for c in cands}))[:300], evidence_type="extracted", explanation=f"All {len(cands)} {ft} callouts comply.", extraction_confidence=round(conf, 3), compliance_confidence=0.95, page=f["page"], bbox=f["bbox"])

    # ------------------------------------------------------------ surface finish
    def _check_surface_finish(self, rule: dict, ai_eval: dict | None) -> RuleResult:
        req = requirement_text(rule)
        ft = rule.get("feature_type") or "roughness"
        if ft in ("surface_treatment", "heat_treatment"):
            feats = [f for f in self.x.get("features", []) if f["type"] == ft and _keyword_ok(f, rule.get("feature_keyword", ""))]
            allowed = [str(a).strip().lower() for a in rule.get("allowed_values") or [] if str(a).strip()]
            if not feats:
                return self._missing(rule, req, f"No {ft.replace('_', ' ')} found in extracted text.")
            labels = sorted({f["label"] for f in feats})
            bad = [l for l in labels if allowed and not any(a in l.lower() or l.lower() in a for a in allowed)]
            f = feats[0]
            status = _status_from_extraction(FAIL if bad else PASS, min(x["confidence"] for x in feats), "extracted", [])
            return RuleResult(status, rule["title"], req, drawing_result=", ".join(labels), extracted_value=", ".join(labels), evidence_text=f.get("extra", {}).get("context", f["raw"]), evidence_type="extracted", explanation=(f"Not permitted: {', '.join(bad)}." if bad else "Specified treatment is permitted." if allowed else "Treatment specified."), extraction_confidence=f["confidence"], compliance_confidence=0.9, page=f["page"], bbox=f["bbox"])
        r = dict(rule)
        r["feature_type"] = "roughness"
        feats = [f for f in _candidates(self.x, r) if f.get("value") is not None]
        if not feats:
            return self._missing(rule, req, "No surface roughness callouts found in extracted text.")
        lo, hi = rule.get("min_value"), rule.get("max_value")
        r_unit = rule.get("unit") or "um"
        bad = []
        for f in feats:
            v, _ = _convert_value(f["value"], f.get("unit") or "um", r_unit)
            if (lo is not None and v < lo - EPS) or (hi is not None and v > hi + EPS):
                bad.append((f, v))
        conf = min(f["confidence"] for f in feats)
        if bad:
            f, v = bad[0]
            status = _status_from_extraction(FAIL, f["confidence"], "extracted", [])
            return RuleResult(status, rule["title"], req, drawing_result=", ".join(b[0]["raw"] for b in bad[:6]), extracted_value=f"{v:g}", evidence_text=f.get("extra", {}).get("context", f["raw"]), evidence_type="extracted", explanation=f"{len(bad)} roughness value(s) outside {_fmt(lo)}–{_fmt(hi)} {r_unit}.", recommendation="Review surface finish requirement with supplier.", extraction_confidence=f["confidence"], compliance_confidence=0.95, page=f["page"], bbox=f["bbox"])
        f = feats[0]
        return RuleResult(_status_from_extraction(PASS, conf, "extracted", []), rule["title"], req, drawing_result=", ".join(sorted({x['raw'] for x in feats}))[:300], evidence_type="extracted", explanation=f"All {len(feats)} roughness values within limits.", extraction_confidence=conf, compliance_confidence=0.95, page=f["page"], bbox=f["bbox"])

    # ------------------------------------------------------------ manual / AI
    def _check_manual(self, rule: dict, ai_eval: dict | None) -> RuleResult:
        return RuleResult(NOT_CHECKED, rule["title"], requirement_text(rule), drawing_result="Manual inspection required", explanation="This rule requires manual engineering inspection by the reviewer.", recommendation="Inspect the drawing and set the status manually.")

    def _check_ai_qualitative(self, rule: dict, ai_eval: dict | None) -> RuleResult:
        req = requirement_text(rule)
        if not ai_eval:
            return RuleResult(NOT_CHECKED, rule["title"], req, drawing_result="No AI assessment available", explanation="Qualitative check requires AI analysis (not performed or no answer for this rule).")
        ai_status = str(ai_eval.get("ai_assessment") or "").upper().replace("-", "_").replace(" ", "_")
        evidence = ai_eval.get("evidence_text") or ""
        loc = find_text_location(self.x, evidence, ai_eval.get("page")) if evidence else None
        conf = float(ai_eval.get("confidence") or 0.5)
        if ai_status == "PASS" and evidence and conf >= 0.8:
            status = PASS
        elif ai_status in ("PASS", "FAIL", "DOUBLE_CHECK"):
            status = DOUBLE_CHECK  # never FAIL from an AI opinion alone
        else:
            status = NOT_CHECKED
        expl = ai_eval.get("explanation") or ""
        if ai_status == "FAIL":
            expl = "AI indicates a potential violation (not confirmed by deterministic check): " + expl
        return RuleResult(status, rule["title"], req, drawing_result=str(ai_eval.get("value_found") or ai_status or ""), extracted_value=str(ai_eval.get("value_found") or "")[:200], evidence_text=evidence, evidence_type="extracted" if loc else ("interpreted" if evidence else "none"), explanation=expl, recommendation=ai_eval.get("recommendation") or "", extraction_confidence=round(conf if loc else min(conf, 0.6), 3), compliance_confidence=round(conf * 0.8, 3), page=(loc or {}).get("page") or ai_eval.get("page"), bbox=(loc or {}).get("bbox") or ai_eval.get("region"), details={"ai_status": ai_status})


def convert_dev(dev: float | None, f_unit: str, r_unit: str) -> float:
    if dev is None:
        return 0.0
    v, _ = _convert_value(dev, f_unit, r_unit)
    return v
