"""Tests for the deterministic engineering rule engine & unit conversion."""
from __future__ import annotations

from app.services.rule_engine import DOUBLE_CHECK, FAIL, NOT_CHECKED, PASS, RuleEngine, rule_applies
from app.services.units import convert


def _extraction(features=None, units="mm", title_block=None, materials=None, ocr_pages=None):
    return {
        "features": features or [],
        "runs": [],
        "title_block": title_block or {},
        "units": {"value": units, "evidence": f"UNITS: {units}" if units else "", "confidence": 0.95 if units else 0.0},
        "general_tolerance": {"value": "ISO 2768-mK", "standard": "ISO 2768", "class": "m", "confidence": 0.95},
        "projection": "third angle",
        "materials": materials or [],
        "surface_treatments": [],
        "ocr_pages": ocr_pages or [],
        "warnings": [],
    }


def _dia(val, unit="mm", up=0.1, lo=-0.1, conf=0.97, source="vector"):
    return {
        "id": "F1",
        "type": "diameter",
        "raw": f"Ø{val} +{up}/{lo}" if up is not None else f"Ø{val}",
        "value": val,
        "unit": unit,
        "upper_dev": up,
        "lower_dev": lo,
        "fit": "",
        "page": 1,
        "bbox": [0.1, 0.1, 0.2, 0.2],
        "source": source,
        "confidence": conf,
        "extra": {},
    }


def test_numeric_range_pass_fail_and_boundaries():
    rule = {
        "title": "Hole Diameter",
        "check_type": "numeric_range",
        "feature_type": "diameter",
        "nominal": 6.0,
        "tol_plus": 0.1,
        "tol_minus": 0.1,
        "unit": "mm",
    }
    # Out of range: 6.2 -> FAIL
    res_fail = RuleEngine(_extraction([_dia(6.2, up=None, lo=None)])).evaluate(rule)
    assert res_fail.status == FAIL

    # Exact boundaries: 5.9 and 6.1 -> PASS
    assert RuleEngine(_extraction([_dia(5.9, up=None, lo=None)])).evaluate(rule).status == PASS
    assert RuleEngine(_extraction([_dia(6.1, up=None, lo=None)])).evaluate(rule).status == PASS

    # Nominal inside (6.0), but drawing tolerance ±0.2 permits 5.8-6.2 (outside 5.9-6.1) -> FAIL
    res_band = RuleEngine(_extraction([_dia(6.0, up=0.2, lo=-0.2)])).evaluate(rule)
    assert res_band.status == FAIL

    # Nominal 6.0 ±0.05 -> inside 5.9-6.1 -> PASS
    res_ok = RuleEngine(_extraction([_dia(6.0, up=0.05, lo=-0.05)])).evaluate(rule)
    assert res_ok.status == PASS


def test_unit_conversion_inch_to_mm_and_roughness():
    assert abs(convert(1.0, "inch", "mm") - 25.4) < 1e-6
    assert abs(convert(63.0, "uin", "um") - 1.6002) < 1e-3

    # 0.236 inch = 5.9944 mm -> inside 6.0 ±0.1 mm -> PASS
    rule = {
        "title": "Hole Diameter",
        "check_type": "numeric_range",
        "feature_type": "diameter",
        "nominal": 6.0,
        "tol_plus": 0.1,
        "tol_minus": 0.1,
        "unit": "mm",
    }
    res = RuleEngine(_extraction([_dia(0.236, unit="inch", up=None, lo=None)], units="inch")).evaluate(rule)
    assert res.status == PASS

    # Missing unit on drawing caps result at DOUBLE_CHECK rather than silent PASS
    res_nounit = RuleEngine(_extraction([_dia(6.0, unit="", up=None, lo=None)], units=None)).evaluate(rule)
    assert res_nounit.status == DOUBLE_CHECK


def test_missing_information_mandatory_vs_optional():
    r_mand = {"title": "Drawing Number", "check_type": "required_info", "feature_type": "drawing_number", "mandatory": True}
    r_opt = {"title": "Drawing Number", "check_type": "required_info", "feature_type": "drawing_number", "mandatory": False}

    assert RuleEngine(_extraction()).evaluate(r_mand).status == FAIL
    assert RuleEngine(_extraction()).evaluate(r_opt).status == DOUBLE_CHECK
    # When OCR was used, missing mandatory info is capped at DOUBLE_CHECK (absence cannot be proven)
    assert RuleEngine(_extraction(ocr_pages=[1])).evaluate(r_mand).status == DOUBLE_CHECK


def test_material_thread_and_roughness_rules():
    mat_rule = {"title": "Approved Material", "check_type": "material", "allowed_values": ["SUS304", "A6061-T6"], "mandatory": True}
    feat_ok = {"id": "M1", "type": "material", "raw": "ALUMINUM 6061-T6", "label": "A6061-T6", "page": 1, "bbox": [0, 0, 0.1, 0.1], "source": "vector", "confidence": 0.95, "extra": {}}
    feat_bad = {"id": "M2", "type": "material", "raw": "SS400", "label": "SS400", "page": 1, "bbox": [0, 0, 0.1, 0.1], "source": "vector", "confidence": 0.95, "extra": {}}
    assert RuleEngine(_extraction([feat_ok], materials=["A6061-T6"])).evaluate(mat_rule).status == PASS
    assert RuleEngine(_extraction([feat_bad], materials=["SS400"])).evaluate(mat_rule).status == FAIL

    # Thread without depth/THRU fails when mandatory
    thr_rule = {"title": "Threads", "check_type": "thread_hole", "feature_type": "thread", "allowed_values": ["M5"], "mandatory": True}
    thr_no_depth = {"id": "T1", "type": "thread", "raw": "M5", "label": "M5", "value": 5.0, "page": 1, "bbox": [0, 0, 0.1, 0.1], "source": "vector", "confidence": 0.97, "extra": {"depth": None, "thru": False}}
    assert RuleEngine(_extraction([thr_no_depth])).evaluate(thr_rule).status == FAIL

    # Roughness exceeds max
    ra_rule = {"title": "Roughness", "check_type": "surface_finish", "feature_type": "roughness", "max_value": 3.2, "unit": "um"}
    ra_bad = {"id": "R1", "type": "roughness", "raw": "Ra 6.3 µm", "value": 6.3, "unit": "um", "page": 1, "bbox": [0, 0, 0.1, 0.1], "source": "vector", "confidence": 0.97, "extra": {}}
    assert RuleEngine(_extraction([ra_bad])).evaluate(ra_rule).status == FAIL


def test_rule_applicability_and_manual_check():
    rule = {"applicable_products": ["WP-300"], "applicable_platforms": [], "applicable_part_categories": ["Mounting Plate"]}
    assert rule_applies(rule, {"product": "Wafer Prober WP-300", "platform": "Vacuum", "part_category": "Mounting Plate"}) is True
    assert rule_applies(rule, {"product": "Etch ET-200", "platform": "Vacuum", "part_category": "Mounting Plate"}) is False
    assert rule_applies(rule, {"product": "WP-300", "platform": "Vacuum", "part_category": "Flange"}) is False

    manual_res = RuleEngine(_extraction()).evaluate({"title": "Visual Check", "check_type": "manual"})
    assert manual_res.status == NOT_CHECKED
