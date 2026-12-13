"""Deterministic extraction of engineering information from drawing text.

This module turns text runs (vector text or OCR) into structured features:
dimensions, tolerances, threads, surface roughness, GD&T callouts, materials,
surface treatments and title-block fields. Every feature keeps its page,
normalized bounding box, source (vector/ocr) and an extraction confidence.

Nothing here guesses: only text that is actually present is extracted.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from .pdf_processing import PageText, TextRun

NUM = r"(?:\d+(?:[.,]\d+)?|[.,]\d+)"
DIA = r"(?:Ø|ø|⌀|∅|%%[cC]|\bDIA\.?\s*|\bPHI\s*)"

GDT_SYMBOLS = {
    "⏥": "flatness",
    "▱": "flatness",
    "⌒": "profile of a line",
    "⌓": "profile of a surface",
    "⊥": "perpendicularity",
    "∥": "parallelism",
    "//": "parallelism",
    "⌖": "position",
    "⊕": "position",
    "◎": "concentricity",
    "⌭": "cylindricity",
    "○": "circularity",
    "∠": "angularity",
    "⌯": "symmetry",
    "↗": "circular runout",
    "⌰": "total runout",
}
GDT_WORDS = {
    "FLATNESS": "flatness",
    "PARALLELISM": "parallelism",
    "PERPENDICULARITY": "perpendicularity",
    "POSITION": "position",
    "TRUE POSITION": "position",
    "CONCENTRICITY": "concentricity",
    "CYLINDRICITY": "cylindricity",
    "CIRCULARITY": "circularity",
    "ROUNDNESS": "circularity",
    "STRAIGHTNESS": "straightness",
    "ANGULARITY": "angularity",
    "SYMMETRY": "symmetry",
    "RUNOUT": "circular runout",
    "TOTAL RUNOUT": "total runout",
    "PROFILE": "profile of a surface",
}

MATERIAL_PATTERNS = [
    r"SUS\s?-?\s?3\d{2}L?",
    r"SUS\s?-?\s?4\d{2}[A-Z]?\d?",
    r"AISI\s?-?\s?\d{3}L?",
    r"(?:SS|STAINLESS(?:\s+STEEL)?)\s?-?\s?3\d{2}L?",
    r"\b3(?:03|04|16)L?\s+STAINLESS(?:\s+STEEL)?",
    r"\bA\s?[25-7]\d{3}(?:\s?-\s?T\d{1,4})?",
    r"\bAL(?:UMINI?UM)?\s?-?\s?[25-7]\d{3}(?:\s?-\s?T\d{1,4})?",
    r"\b[25-7]0[0-9]{2}\s?-\s?T\d{1,4}",
    r"\bS\d{2}C\b",
    r"\bSS\s?400\b",
    r"\bSPCC\b",
    r"\bSPHC\b",
    r"\bSKD\s?\d{1,2}\b",
    r"\bSKS\s?\d\b",
    r"\bSUJ\s?2\b",
    r"\bSCM\s?\d{3}\b",
    r"\bC\s?(?:1100|3604|2801)\b",
    r"\bTI(?:TANIUM)?\s?-?\s?6AL\s?-?\s?4V\b",
    r"\bTI\s?GR(?:ADE)?\.?\s?\d\b",
    r"\bPEEK\b",
    r"\bPOM(?:-[CH])?\b",
    r"\bDELRIN\b",
    r"\bPTFE\b",
    r"\bTEFLON\b",
    r"\bULTEM\b",
    r"\bPEI\b",
    r"\bPVC\b",
    r"\bPVDF\b",
    r"\bPPS\b",
    r"\bMC\s?NYLON\b",
    r"\bVESPEL\b",
    r"\bCERAMIC\b",
    r"\bALUMINA\b",
    r"\bQUARTZ\b",
]
_MATERIAL_RE = re.compile("|".join(f"(?:{p})" for p in MATERIAL_PATTERNS), re.IGNORECASE)

TREATMENT_PATTERNS = {
    r"HARD\s+ANODI[SZ](?:E|ED|ING)": "Hard anodize",
    r"(?<!HARD )ANODI[SZ](?:E|ED|ING)|ALUMITE": "Anodize",
    r"ALODINE|CHROMATE\s+CONVERSION|CHEM(?:ICAL)?\s+FILM": "Chromate conversion",
    r"ELECTROLESS\s+NI(?:CKEL)?|E\.?N\.?\s+PLAT|KANIGEN": "Electroless nickel",
    r"NICKEL\s+PLAT(?:E|ED|ING)": "Nickel plating",
    r"PASSIVAT(?:E|ED|ION)": "Passivation",
    r"ELECTRO\s?-?POLISH(?:ED|ING)?": "Electropolish",
    r"BLACK\s+OXIDE": "Black oxide",
    r"ZINC\s+PLAT(?:E|ED|ING)|\bZN\s+PLAT": "Zinc plating",
    r"POWDER\s+COAT(?:ED|ING)?": "Powder coat",
    r"\bPAINT(?:ED)?\b": "Paint",
    r"BEAD\s+BLAST(?:ED)?|SAND\s+BLAST(?:ED)?": "Blasting",
    r"TEFLON\s+COAT(?:ED|ING)?|PTFE\s+COAT(?:ED|ING)?": "PTFE coating",
    r"CHROME\s+PLAT(?:E|ED|ING)|HARD\s+CHROME": "Chrome plating",
    r"RAYDENT": "Raydent",
}
HEAT_PATTERNS = {
    r"HRC\s*\d{2}(?:\s*[-~]\s*\d{2})?|\d{2}\s*[-~]\s*\d{2}\s*HRC": "Hardness (HRC)",
    r"QUENCH(?:ED|ING)?|HARDEN(?:ED|ING)": "Quench / harden",
    r"TEMPER(?:ED|ING)": "Temper",
    r"NITRID(?:E|ED|ING)": "Nitriding",
    r"CARBURI[SZ](?:E|ED|ING)": "Carburizing",
    r"STRESS\s+RELIEV(?:E|ED|ING)": "Stress relief",
    r"ANNEAL(?:ED|ING)?": "Annealing",
}

TITLE_LABELS = {
    "drawing_number": r"(?:DWG|DRAWING|DRG)\.?\s*(?:NO|NUMBER|#)\.?|PART\s*(?:NO|NUMBER)\.?|P/N",
    "revision": r"\bREV(?:ISION)?\.?(?!\w)",
    "title": r"\bTITLE\b|\bDESCRIPTION\b|\bPART\s+NAME\b",
    "scale": r"\bSCALE\b",
    "material": r"\bMAT(?:ERIAL|'L|L)?\b\.?",
    "finish": r"\bFINISH\b|SURFACE\s+TREATMENT|\bTREATMENT\b|\bCOATING\b",
    "drawn_by": r"\bDRAWN(?:\s+BY)?\b|\bDESIGNED(?:\s+BY)?\b",
    "checked_by": r"\bCHECKED(?:\s+BY)?\b",
    "approved_by": r"\bAPPROVED(?:\s+BY)?\b|\bAPPD\b",
    "date": r"\bDATE\b",
    "sheet": r"\bSHEET\b",
    "weight": r"\bWEIGHT\b|\bMASS\b",
    "quantity": r"\bQTY\b|\bQUANTITY\b",
}


@dataclass
class Feature:
    id: str
    type: str
    raw: str
    page: int
    bbox: list[float]
    source: str
    confidence: float
    value: float | None = None
    unit: str = ""
    upper_dev: float | None = None
    lower_dev: float | None = None
    fit: str = ""
    count: int | None = None
    label: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def has_tolerance(self) -> bool:
        return self.upper_dev is not None or self.lower_dev is not None or bool(self.fit)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["bbox"] = [round(v, 5) for v in self.bbox]
        d["confidence"] = round(self.confidence, 3)
        return d


def to_float(s: str | None) -> float | None:
    if s is None:
        return None
    s = s.replace(" ", "").replace(",", ".")
    if s.startswith("."):
        s = "0" + s
    try:
        return float(s)
    except ValueError:
        return None


_TOL_PM = re.compile(rf"^\s*(?:±|\+/-|\+-|\+/−)\s*({NUM})")
_TOL_UL = re.compile(rf"^\s*\+\s*({NUM})\s*/?\s*(?:[-−]\s*({NUM})|(0(?:[.,]0+)?)(?![\d.]))")
_TOL_0L = re.compile(rf"^\s*0(?:[.,]0+)?\s*/?\s*[-−]\s*({NUM})")
_TOL_LU = re.compile(rf"^\s*[-−]\s*({NUM})\s*/?\s*\+\s*({NUM})")
_FIT = re.compile(r"^\s*([A-HJ-NP-Z]{1,2}\d{1,2}|[a-hj-np-z]{1,2}\d{1,2}|JS\d{1,2}|js\d{1,2})(?![\w.])")
_LIMIT = re.compile(r"^\s*(MAX|MIN)\b", re.IGNORECASE)


def parse_tolerance(tail: str) -> tuple[float | None, float | None, str, int, str]:
    """Parse a tolerance immediately following a value.

    Returns (upper_dev, lower_dev, fit, consumed_chars, limit) with signed deviations.
    """
    m = _TOL_PM.match(tail)
    if m:
        t = to_float(m.group(1))
        return t, -t if t is not None else None, "", m.end(), ""
    m = _TOL_UL.match(tail)
    if m:
        up = to_float(m.group(1))
        lo = -to_float(m.group(2)) if m.group(2) else 0.0
        return up, lo, "", m.end(), ""
    m = _TOL_0L.match(tail)
    if m:
        return 0.0, -to_float(m.group(1)), "", m.end(), ""
    m = _TOL_LU.match(tail)
    if m:
        return to_float(m.group(2)), -to_float(m.group(1)), "", m.end(), ""
    m = _FIT.match(tail)
    if m:
        up, lo, _f, consumed, _l = parse_tolerance(tail[m.end():])
        return up, lo, m.group(1), m.end() + consumed, ""
    m = _LIMIT.match(tail)
    if m:
        return None, None, "", m.end(), m.group(1).upper()
    return None, None, "", 0, ""


class FeatureExtractor:
    def __init__(self) -> None:
        self.features: list[Feature] = []
        self._n = 0

    def _add(self, run: TextRun, ftype: str, raw: str, conf_factor: float = 1.0, **kw) -> Feature:
        self._n += 1
        f = Feature(
            id=f"F{self._n}",
            type=ftype,
            raw=raw.strip(),
            page=run.page,
            bbox=list(run.bbox),
            source=run.source,
            confidence=max(0.0, min(1.0, run.confidence * conf_factor)),
            **kw,
        )
        f.extra.setdefault("context", run.text[:200])
        self.features.append(f)
        return f

    # ------------------------------------------------------------------ parsers
    def parse_run(self, run: TextRun) -> None:
        text = run.text
        consumed: list[tuple[int, int]] = []

        def free(a: int, b: int) -> bool:
            return all(b <= x or a >= y for x, y in consumed)

        # Threads (metric)
        for m in re.finditer(
            rf"(?:(?P<count>\d+)\s*[xX×-]\s*)?(?<![A-Za-z])(?P<spec>M(?P<d>\d+(?:[.,]\d+)?)(?:\s*[xX×]\s*(?P<p>\d+(?:[.,]\d+)?))?)"
            rf"(?:\s*-\s*(?P<cls>\d[a-hA-H](?:\d[a-hA-H])?))?(?P<tail>[^,;]*)",
            text,
        ):
            if not free(m.start(), m.end()):
                continue
            tail = m.group("tail") or ""
            depth = re.search(rf"(?:↧|DEEP|DP\.?|DEPTH)\s*({NUM})|({NUM})\s*(?:DEEP|DP\b)", tail, re.IGNORECASE)
            thru = bool(re.search(r"\bTHRU\b|\bTHROUGH\b", tail, re.IGNORECASE))
            spec = re.sub(r"\s+", "", m.group("spec")).replace("×", "x").replace("X", "x")
            self._add(
                run,
                "thread",
                m.group(0),
                value=to_float(m.group("d")),
                unit="mm",
                count=int(m.group("count")) if m.group("count") else None,
                label=spec,
                extra={
                    "pitch": to_float(m.group("p")),
                    "class": m.group("cls") or "",
                    "depth": to_float((depth.group(1) or depth.group(2)) if depth else None),
                    "thru": thru,
                    "standard": "ISO metric",
                },
            )
            consumed.append((m.start(), m.end()))

        # Threads (unified / NPT)
        for m in re.finditer(
            r"(?:(?P<count>\d+)\s*[xX×]\s*)?(?P<spec>(?:\d+/\d+|#\d+|\d+)\s*-\s*\d+\s*(?:UNC|UNF|UNEF|UNS|NPT))(?:\s*-\s*(?P<cls>\d[AB]))?",
            text,
            re.IGNORECASE,
        ):
            if not free(m.start(), m.end()):
                continue
            self._add(
                run,
                "thread",
                m.group(0),
                unit="inch",
                count=int(m.group("count")) if m.group("count") else None,
                label=re.sub(r"\s+", "", m.group("spec")).upper(),
                extra={"class": m.group("cls") or "", "standard": "Unified/NPT"},
            )
            consumed.append((m.start(), m.end()))

        # Diameters
        for m in re.finditer(rf"(?:(?P<count>\d+)\s*[xX×-]\s*)?{DIA}\s*(?P<val>{NUM})", text):
            if not free(m.start(), m.end()):
                continue
            up, lo, fit, used, limit = parse_tolerance(text[m.end():])
            end = m.end() + used
            tail = text[end:]
            extra: dict = {}
            if re.search(r"\bTHRU\b|\bTHROUGH\b", tail, re.IGNORECASE):
                extra["thru"] = True
            depth = re.search(rf"(?:↧|DEEP|DP\.?|DEPTH)\s*({NUM})", tail, re.IGNORECASE)
            if depth:
                extra["depth"] = to_float(depth.group(1))
            if re.search(r"⌴|C'?BORE|COUNTERBORE|SPOT\s?FACE", text, re.IGNORECASE):
                extra["counterbore_context"] = True
            if re.search(r"⌵|C'?SINK|CSK|COUNTERSINK", text, re.IGNORECASE):
                extra["countersink_context"] = True
            if limit:
                extra["limit"] = limit
            self._add(
                run,
                "diameter",
                text[m.start():end],
                value=to_float(m.group("val")),
                upper_dev=up,
                lower_dev=lo,
                fit=fit,
                count=int(m.group("count")) if m.group("count") else None,
                extra=extra,
            )
            consumed.append((m.start(), end))

        # Surface roughness
        for m in re.finditer(rf"\b(?P<p>Ra|Rz|Rmax|Ry)\s*[=:]?\s*(?P<val>{NUM})\s*(?P<u>µm|um|μm|µin|uin|μin)?", text):
            if not free(m.start(), m.end()):
                continue
            u = (m.group("u") or "").replace("μ", "µ")
            self._add(
                run,
                "roughness",
                m.group(0),
                value=to_float(m.group("val")),
                unit={"µm": "um", "um": "um", "µin": "uin", "uin": "uin"}.get(u, ""),
                label=m.group("p"),
            )
            consumed.append((m.start(), m.end()))

        # Chamfers
        for m in re.finditer(rf"(?<![A-Za-z0-9])C\s?(?P<val>{NUM})(?![\w.])|(?P<val2>{NUM})\s*[xX×]\s*45\s*°?", text):
            if not free(m.start(), m.end()):
                continue
            self._add(run, "chamfer", m.group(0), value=to_float(m.group("val") or m.group("val2")))
            consumed.append((m.start(), m.end()))

        # Radii
        for m in re.finditer(rf"(?:(?P<count>\d+)\s*[xX×-]\s*)?(?<![A-Za-z])R\s?(?P<val>{NUM})(?![\w])", text):
            if not free(m.start(), m.end()):
                continue
            up, lo, _fit, used, limit = parse_tolerance(text[m.end():])
            self._add(
                run,
                "radius",
                text[m.start(): m.end() + used],
                value=to_float(m.group("val")),
                upper_dev=up,
                lower_dev=lo,
                count=int(m.group("count")) if m.group("count") else None,
                extra={"limit": limit} if limit else {},
            )
            consumed.append((m.start(), m.end() + used))

        # Counterbore / countersink callouts
        if re.search(r"⌴|C'?BORE|COUNTERBORE|SPOT\s?FACE", text, re.IGNORECASE):
            self._add(run, "counterbore", text)
        if re.search(r"⌵|C'?SINK|\bCSK\b|COUNTERSINK", text, re.IGNORECASE):
            self._add(run, "countersink", text)

        # GD&T
        for sym, name in GDT_SYMBOLS.items():
            idx = text.find(sym)
            if idx >= 0 and not (sym == "//" and "http" in text):
                tail = text[idx + len(sym):]
                tm = re.search(rf"(Ø|⌀)?\s*({NUM})\s*(Ⓜ|Ⓛ|\(M\)|\(L\))?((?:\s*\|?\s*[A-Z](?![a-z])){{0,3}})", tail)
                datums = re.findall(r"[A-Z]", tm.group(4)) if tm else []
                self._add(
                    run,
                    "gdt",
                    text,
                    conf_factor=0.9,
                    value=to_float(tm.group(2)) if tm else None,
                    label=name,
                    extra={"datums": datums, "diametral": bool(tm and tm.group(1))},
                )
        upper = text.upper()
        for word, name in GDT_WORDS.items():
            if re.search(rf"\b{word}\b", upper):
                tm = re.search(rf"\b{word}\b\D{{0,12}}({NUM})", upper)
                self._add(run, "gdt", text, conf_factor=0.85, value=to_float(tm.group(1)) if tm else None, label=name, extra={"datums": [], "from_text": True})
                break
        dm = re.fullmatch(r"\s*(?:DATUM\s+)?\[?([A-Z])\]?\s*", text)
        if dm and run.source == "vector" and len(text.strip()) <= 9 and "DATUM" in upper:
            self._add(run, "datum", text, label=dm.group(1))

        # Linear / angular dimensions with tolerance
        for m in re.finditer(rf"(?<![\w.Ø⌀∅/#-])(?P<val>{NUM})(?P<ang>\s*°)?", text):
            if not free(m.start(), m.end()):
                continue
            up, lo, fit, used, limit = parse_tolerance(text[m.end():])
            if up is None and lo is None and not fit and not limit:
                continue
            ftype = "angle" if m.group("ang") else "linear"
            self._add(
                run,
                ftype,
                text[m.start(): m.end() + used],
                value=to_float(m.group("val")),
                unit="deg" if ftype == "angle" else "",
                upper_dev=up,
                lower_dev=lo,
                fit=fit,
                extra={"limit": limit} if limit else {},
            )
            consumed.append((m.start(), m.end() + used))

        # Thickness callouts
        for m in re.finditer(rf"(?:\bt\s*=\s*|\bTHK\.?\s*|\bTHICKNESS\s*[:=]?\s*)(?P<val>{NUM})|(?P<val2>{NUM})\s*(?:THK|THICK)\b", text, re.IGNORECASE):
            if not free(m.start(), m.end()):
                continue
            self._add(run, "linear", m.group(0), value=to_float(m.group("val") or m.group("val2")), label="thickness")
            consumed.append((m.start(), m.end()))

        # Standalone dimension values (e.g. "120", "(45)", "25.5")
        sm = re.fullmatch(rf"\s*(?P<ref>\()?\s*(?P<val>{NUM})\s*(?P<ang>°)?\s*\)?\s*", text)
        if sm and not consumed and run.height < 0.05:
            v = to_float(sm.group("val"))
            if v is not None and v > 0:
                self._add(
                    run,
                    "angle" if sm.group("ang") else "linear",
                    text,
                    conf_factor=0.85,
                    value=v,
                    unit="deg" if sm.group("ang") else "",
                    extra={"standalone": True, "reference_dimension": bool(sm.group("ref"))},
                )

        # Material grades and surface treatments anywhere in text
        for m in _MATERIAL_RE.finditer(text):
            self._add(run, "material", m.group(0), conf_factor=0.95, label=normalize_material(m.group(0)))
        for pat, name in TREATMENT_PATTERNS.items():
            if re.search(pat, text, re.IGNORECASE):
                self._add(run, "surface_treatment", text, label=name)
        for pat, name in HEAT_PATTERNS.items():
            if re.search(pat, text, re.IGNORECASE):
                self._add(run, "heat_treatment", text, label=name)


def normalize_material(s: str) -> str:
    t = re.sub(r"[\s\-]+", "", s.upper())
    t = t.replace("ALUMINIUM", "AL").replace("ALUMINUM", "AL")
    t = re.sub(r"^STAINLESS(STEEL)?", "SUS", t)
    t = re.sub(r"^(\d{3}L?)STAINLESS(STEEL)?$", r"SUS\1", t)
    t = re.sub(r"^AISI", "SUS", t)
    t = re.sub(r"^SS(3\d\dL?)$", r"SUS\1", t)
    t = re.sub(r"^AL?(\d{4})", r"A\1", t)
    t = re.sub(r"^(\d{4})(T\d+)$", r"A\1\2", t)
    t = t.replace("A6061T6", "A6061-T6").replace("A6061T651", "A6061-T651")
    m = re.match(r"^(A\d{4})(T\d+)$", t)
    if m:
        t = f"{m.group(1)}-{m.group(2)}"
    return t


def _nearest_value(runs: list[TextRun], label_run: TextRun, label_re: re.Pattern) -> TextRun | None:
    lb = label_run.bbox
    lh = max(lb[3] - lb[1], 0.004)
    best, best_d = None, None
    for r in runs:
        if r is label_run or r.page != label_run.page or not r.text.strip():
            continue
        if label_re.match(r.text.strip()):
            continue
        b = r.bbox
        # right of label on the same line
        if abs((b[1] + b[3]) / 2 - (lb[1] + lb[3]) / 2) < lh * 0.7 and 0 <= b[0] - lb[2] < 0.15:
            d = b[0] - lb[2]
        # below the label (title block cell)
        elif 0 <= b[1] - lb[3] < lh * 3.5 and b[0] < lb[2] + 0.03 and b[2] > lb[0] - 0.03:
            d = (b[1] - lb[3]) + 0.01
        else:
            continue
        if best_d is None or d < best_d:
            best, best_d = r, d
    return best


def extract_title_block(runs: list[TextRun]) -> dict:
    found: dict = {}
    for key, pat in TITLE_LABELS.items():
        label_re = re.compile(rf"^\s*(?:{pat})\s*[:：.#]?\s*", re.IGNORECASE)
        any_label_re = re.compile(
            r"^\s*(?:" + "|".join(TITLE_LABELS.values()) + r")\s*[:：.]?\s*$", re.IGNORECASE
        )
        for run in runs:
            m = label_re.match(run.text)
            if not m:
                continue
            rest = run.text[m.end():].strip()
            if rest and not any_label_re.match(rest):
                value_run, value = run, rest
            else:
                nr = _nearest_value(runs, run, any_label_re)
                if not nr:
                    continue
                value_run, value = nr, nr.text.strip()
            if key == "revision" and len(value) > 12:
                continue
            if key in found and found[key]["confidence"] >= value_run.confidence:
                continue
            found[key] = {
                "value": value,
                "page": value_run.page,
                "bbox": [round(v, 5) for v in value_run.bbox],
                "confidence": round(value_run.confidence * (0.95 if value_run is run else 0.85), 3),
                "source": value_run.source,
            }
    return found


def detect_units(all_text: str) -> dict:
    t = all_text.upper()
    patterns_mm = [r"UNITS?\s*[:=]?\s*(MM|MILLIMET)", r"DIMENSIONS?\s+(?:ARE\s+)?IN\s+(MM|MILLIMET)", r"ALL\s+DIMENSIONS\s+(?:ARE\s+)?(?:IN\s+)?(MM|MILLIMET)", r"\bUNIT\s*[:=]?\s*MM\b"]
    patterns_in = [r"UNITS?\s*[:=]?\s*(INCH|IN\b)", r"DIMENSIONS?\s+(?:ARE\s+)?IN\s+INCH", r"ALL\s+DIMENSIONS\s+(?:ARE\s+)?(?:IN\s+)?INCH"]
    for p in patterns_mm:
        m = re.search(p, t)
        if m:
            return {"value": "mm", "evidence": m.group(0), "confidence": 0.95}
    for p in patterns_in:
        m = re.search(p, t)
        if m:
            return {"value": "inch", "evidence": m.group(0), "confidence": 0.95}
    return {"value": None, "evidence": "", "confidence": 0.0}


def detect_general_tolerance(all_text: str) -> dict:
    t = all_text.upper()
    m = re.search(r"ISO\s*2768\s*[-–]?\s*([FMCV])([HKL])?", t)
    if m:
        return {"value": m.group(0), "standard": "ISO 2768", "class": m.group(1).lower(), "confidence": 0.95}
    m = re.search(r"(UNLESS\s+OTHERWISE\s+SPECIFIED|GENERAL\s+TOLERANCES?|UNTOLERANCED\s+DIMENSIONS?)[^\n]{0,80}", t)
    if m:
        return {"value": m.group(0).strip(), "standard": "", "class": "", "confidence": 0.8}
    return {"value": None, "standard": "", "class": "", "confidence": 0.0}


def detect_projection(all_text: str) -> str | None:
    t = all_text.upper()
    if re.search(r"THIRD\s+ANGLE|3RD\s+ANGLE", t):
        return "third angle"
    if re.search(r"FIRST\s+ANGLE|1ST\s+ANGLE", t):
        return "first angle"
    return None


def extract_notes(runs: list[TextRun]) -> list[dict]:
    notes = []
    in_notes = False
    for r in sorted(runs, key=lambda r: (r.page, r.bbox[1], r.bbox[0])):
        t = r.text.strip()
        if re.match(r"^(GENERAL\s+)?NOTES?\s*[:：]?\s*$", t, re.IGNORECASE):
            in_notes = True
            continue
        if re.match(r"^\d{1,2}\s*[.)]\s+\S", t) or (in_notes and len(t) > 8):
            notes.append({"text": t, "page": r.page, "bbox": [round(v, 5) for v in r.bbox], "source": r.source})
    return notes[:60]


def extract_from_pages(pages: list[PageText]) -> dict:
    """Run full deterministic extraction and return a JSON-serializable dict."""
    fx = FeatureExtractor()
    all_runs: list[TextRun] = []
    for p in pages:
        for run in p.runs:
            fx.parse_run(run)
            all_runs.append(run)
    all_text = "\n".join(r.text for r in all_runs)
    units = detect_units(all_text)
    feats = fx.features
    # Apply drawing units to length features without explicit unit
    for f in feats:
        if f.type in ("diameter", "linear", "radius", "chamfer") and not f.unit:
            f.unit = units["value"] or ""
    title = extract_title_block(all_runs)
    materials = sorted({f.label for f in feats if f.type == "material"})
    treatments = sorted({f.label for f in feats if f.type == "surface_treatment"})
    counts: dict[str, int] = {}
    for f in feats:
        counts[f.type] = counts.get(f.type, 0) + 1
    ocr_pages = [p.page for p in pages if p.ocr_used]
    low_conf = [f.id for f in feats if f.confidence < 0.6]
    warnings = []
    if ocr_pages:
        warnings.append(f"OCR used on page(s) {ocr_pages}: extracted values have reduced confidence and must be verified.")
    for p in pages:
        if p.ocr_error:
            warnings.append(f"OCR failed on page {p.page}: {p.ocr_error}")
        if p.text_chars == 0 and not p.ocr_used:
            warnings.append(f"Page {p.page} contains no extractable text.")
    if not units["value"]:
        warnings.append("Drawing units could not be determined from the text; millimetres are NOT assumed for unit conversion.")
    return {
        "pages": [
            {
                "page": p.page,
                "width_pt": round(p.width_pt, 2),
                "height_pt": round(p.height_pt, 2),
                "rotation": p.rotation,
                "text_chars": p.text_chars,
                "ocr_used": p.ocr_used,
                "run_count": len(p.runs),
            }
            for p in pages
        ],
        "runs": [r.to_dict() for r in all_runs],
        "features": [f.to_dict() for f in feats],
        "feature_counts": counts,
        "title_block": title,
        "units": units,
        "general_tolerance": detect_general_tolerance(all_text),
        "projection": detect_projection(all_text),
        "materials": materials,
        "surface_treatments": treatments,
        "notes": extract_notes(all_runs),
        "ocr_pages": ocr_pages,
        "low_confidence_feature_ids": low_conf,
        "warnings": warnings,
    }


def find_text_location(extraction: dict, snippet: str, page: int | None = None) -> dict | None:
    """Locate a text snippet (e.g. AI-quoted evidence) in extracted runs."""
    if not snippet:
        return None

    def norm(s: str) -> str:
        return re.sub(r"\s+", "", s).upper().replace("⌀", "Ø").replace("∅", "Ø").replace("ø", "Ø")

    target = norm(snippet)
    if len(target) < 2:
        return None
    best = None
    for r in extraction.get("runs", []):
        if page and r["page"] != page:
            continue
        rt = norm(r["text"])
        if target in rt or (len(rt) >= 3 and rt in target and len(rt) / len(target) > 0.5):
            score = len(target) / max(len(rt), 1)
            if best is None or score > best[0]:
                best = (score, r)
    if best is None and page:
        return find_text_location(extraction, snippet, None)
    return best[1] if best else None
