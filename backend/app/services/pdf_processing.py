"""PDF processing: metadata, high-resolution rendering, vector text extraction,
OCR fallback for scanned pages and image tiling for large drawing sheets.

Coordinates returned by this module are *normalized* page coordinates
([x0, y0, x1, y1] in 0..1) in the displayed (rotation-applied) page space, so
the frontend can draw highlight boxes on the rendered image at any zoom level.
"""
from __future__ import annotations

import hashlib
import io
import logging
import math
import threading
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf as fitz

from .. import config

log = logging.getLogger(__name__)

MIN_TEXT_CHARS_FOR_VECTOR = 25  # below this a page is treated as scanned
_ocr_engine = None
_ocr_lock = threading.Lock()


class PdfError(Exception):
    pass


@dataclass
class TextRun:
    """A run of text on one visual line (adjacent spans merged)."""

    text: str
    page: int  # 1-based
    bbox: list[float]  # normalized, displayed page space
    source: str = "vector"  # vector | ocr
    confidence: float = 0.97
    vertical: bool = False
    height: float = 0.0  # normalized height (font size proxy)

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "page": self.page,
            "bbox": [round(v, 5) for v in self.bbox],
            "source": self.source,
            "confidence": round(self.confidence, 3),
            "vertical": self.vertical,
        }


@dataclass
class PageText:
    page: int
    width_pt: float
    height_pt: float
    rotation: int
    text_chars: int
    ocr_used: bool
    runs: list[TextRun] = field(default_factory=list)
    ocr_error: str = ""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def open_pdf(path: Path) -> fitz.Document:
    if not path.exists():
        raise PdfError(f"File not found: {path}")
    try:
        doc = fitz.open(path)
    except Exception as exc:  # pragma: no cover - library specific errors
        raise PdfError(f"Unable to open PDF: {exc}") from exc
    if doc.needs_pass:
        doc.close()
        raise PdfError("The PDF is password protected. Remove the password and upload again.")
    if doc.page_count == 0:
        doc.close()
        raise PdfError("The PDF has no pages.")
    return doc


def validate_pdf_bytes(data: bytes) -> int:
    """Validate uploaded bytes are a readable PDF; return the page count."""
    if not data.startswith(b"%PDF"):
        # some PDFs have leading garbage; let MuPDF decide but require a header somewhere early
        if b"%PDF" not in data[:1024]:
            raise PdfError("The uploaded file is not a PDF document.")
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise PdfError(f"Unable to read PDF: {exc}") from exc
    try:
        if doc.needs_pass:
            raise PdfError("The PDF is password protected.")
        if doc.page_count == 0:
            raise PdfError("The PDF has no pages.")
        return doc.page_count
    finally:
        doc.close()


def page_sizes(path: Path) -> list[dict]:
    doc = open_pdf(path)
    try:
        return [
            {
                "page": i + 1,
                "width_pt": round(p.rect.width, 2),
                "height_pt": round(p.rect.height, 2),
                "rotation": p.rotation,
            }
            for i, p in enumerate(doc)
        ]
    finally:
        doc.close()


def render_page_png(path: Path, page_no: int, dpi: int = 150, cache_key: str | None = None) -> bytes:
    """Render one page (1-based) to PNG, cached on disk."""
    dpi = max(36, min(int(dpi), 600))
    cache_file = None
    if cache_key:
        cache_file = config.data_path("page_cache", f"{cache_key}_p{page_no}_{dpi}.png")
        if cache_file.exists():
            return cache_file.read_bytes()
    doc = open_pdf(path)
    try:
        if page_no < 1 or page_no > doc.page_count:
            raise PdfError(f"Page {page_no} out of range (1-{doc.page_count}).")
        page = doc[page_no - 1]
        # guard against enormous pixmaps (A0 @ 600dpi ~ 20k px)
        max_px = 12000
        zoom = dpi / 72
        longest = max(page.rect.width, page.rect.height) * zoom
        if longest > max_px:
            zoom = max_px / max(page.rect.width, page.rect.height)
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        data = pix.tobytes("png")
    finally:
        doc.close()
    if cache_file:
        try:
            cache_file.write_bytes(data)
        except OSError:
            pass
    return data


def _norm_rect(rect: fitz.Rect, page: fitz.Page) -> list[float]:
    r = fitz.Rect(rect) * page.rotation_matrix
    r.normalize()
    w, h = page.rect.width, page.rect.height
    return [
        max(0.0, min(1.0, r.x0 / w)),
        max(0.0, min(1.0, r.y0 / h)),
        max(0.0, min(1.0, r.x1 / w)),
        max(0.0, min(1.0, r.y1 / h)),
    ]


def _merge_runs(lines: list[TextRun]) -> list[TextRun]:
    """Merge horizontally adjacent lines that share a baseline into runs."""
    horizontal = [l for l in lines if not l.vertical]
    vertical = [l for l in lines if l.vertical]
    horizontal.sort(key=lambda r: (round((r.bbox[1] + r.bbox[3]) / 2, 3), r.bbox[0]))
    merged: list[TextRun] = []
    used = [False] * len(horizontal)
    for i, base in enumerate(horizontal):
        if used[i]:
            continue
        used[i] = True
        cur = TextRun(base.text, base.page, list(base.bbox), base.source, base.confidence, False, base.height)
        changed = True
        while changed:
            changed = False
            cy = (cur.bbox[1] + cur.bbox[3]) / 2
            ch = max(cur.bbox[3] - cur.bbox[1], 1e-4)
            best_j, best_gap = -1, None
            for j, cand in enumerate(horizontal):
                if used[j]:
                    continue
                ny = (cand.bbox[1] + cand.bbox[3]) / 2
                nh = max(cand.bbox[3] - cand.bbox[1], 1e-4)
                if abs(ny - cy) > 0.45 * max(ch, nh):
                    continue
                gap = cand.bbox[0] - cur.bbox[2]
                if -0.25 * ch <= gap <= 1.4 * max(ch, nh):
                    if best_gap is None or gap < best_gap:
                        best_j, best_gap = j, gap
            if best_j >= 0:
                cand = horizontal[best_j]
                used[best_j] = True
                cur.text = f"{cur.text} {cand.text}".strip()
                cur.bbox = [
                    min(cur.bbox[0], cand.bbox[0]),
                    min(cur.bbox[1], cand.bbox[1]),
                    max(cur.bbox[2], cand.bbox[2]),
                    max(cur.bbox[3], cand.bbox[3]),
                ]
                cur.confidence = min(cur.confidence, cand.confidence)
                changed = True
        merged.append(cur)
    return merged + vertical


def _vector_lines(page: fitz.Page, page_no: int) -> list[TextRun]:
    out: list[TextRun] = []
    data = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE | fitz.TEXT_MEDIABOX_CLIP)
    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            text = "".join(s.get("text", "") for s in line.get("spans", [])).strip()
            if not text:
                continue
            dx, dy = line.get("dir", (1, 0))
            vertical = abs(dx) < 0.5
            # direction relative to display depends on page rotation
            if page.rotation in (90, 270):
                vertical = not vertical
            bbox = _norm_rect(fitz.Rect(line["bbox"]), page)
            out.append(
                TextRun(
                    text=" ".join(text.split()),
                    page=page_no,
                    bbox=bbox,
                    source="vector",
                    confidence=0.97,
                    vertical=vertical,
                    height=bbox[3] - bbox[1],
                )
            )
    return out


def _get_ocr():
    global _ocr_engine
    with _ocr_lock:
        if _ocr_engine is None:
            from rapidocr_onnxruntime import RapidOCR  # lazy: heavy import

            _ocr_engine = RapidOCR()
    return _ocr_engine


def ocr_page(page: fitz.Page, page_no: int, dpi: int = 300) -> list[TextRun]:
    """OCR a page image with RapidOCR (local, offline ONNX models)."""
    import numpy as np

    zoom = dpi / 72
    longest = max(page.rect.width, page.rect.height) * zoom
    if longest > 7000:
        zoom = 7000 / max(page.rect.width, page.rect.height)
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n == 1:
        import cv2

        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    else:
        img = img[:, :, ::-1].copy()  # RGB -> BGR
    engine = _get_ocr()
    with _ocr_lock:
        result, _ = engine(img)
    runs: list[TextRun] = []
    for box, text, score in result or []:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        bw, bh = max(xs) - min(xs), max(ys) - min(ys)
        bbox = [min(xs) / pix.width, min(ys) / pix.height, max(xs) / pix.width, max(ys) / pix.height]
        runs.append(
            TextRun(
                text=" ".join(str(text).split()),
                page=page_no,
                bbox=[max(0.0, min(1.0, v)) for v in bbox],
                source="ocr",
                confidence=float(score) * 0.85,  # OCR is never treated as certain
                vertical=bh > bw * 1.5 and len(str(text)) > 2,
                height=bbox[3] - bbox[1],
            )
        )
    return runs


def extract_text(path: Path, ocr_mode: str = "auto", ocr_dpi: int = 300) -> list[PageText]:
    """Extract text runs from every page.

    ocr_mode: "auto" (OCR pages with little vector text), "always", or "never".
    """
    doc = open_pdf(path)
    pages: list[PageText] = []
    try:
        for i, page in enumerate(doc):
            page_no = i + 1
            lines = _vector_lines(page, page_no)
            chars = sum(len(l.text) for l in lines)
            pt = PageText(
                page=page_no,
                width_pt=page.rect.width,
                height_pt=page.rect.height,
                rotation=page.rotation,
                text_chars=chars,
                ocr_used=False,
            )
            use_ocr = ocr_mode == "always" or (ocr_mode == "auto" and chars < MIN_TEXT_CHARS_FOR_VECTOR)
            if use_ocr:
                try:
                    ocr_lines = ocr_page(page, page_no, ocr_dpi)
                    pt.ocr_used = True
                    lines = lines + ocr_lines if ocr_mode == "always" else (lines + ocr_lines)
                except Exception as exc:  # OCR is best effort
                    log.exception("OCR failed on page %s", page_no)
                    pt.ocr_error = str(exc)
            pt.runs = _merge_runs(lines)
            pages.append(pt)
    finally:
        doc.close()
    return pages


def page_plain_text(path: Path, max_chars: int = 200_000) -> list[tuple[int, str]]:
    """Plain text per page for knowledge-library indexing (pdfplumber fallback)."""
    out: list[tuple[int, str]] = []
    doc = open_pdf(path)
    try:
        for i, page in enumerate(doc):
            out.append((i + 1, page.get_text("text", sort=True)))
    finally:
        doc.close()
    total = sum(len(t) for _, t in out)
    if total < 20:
        # try pdfplumber (different text engine) before giving up
        try:
            import pdfplumber

            with pdfplumber.open(str(path)) as pdf:
                alt = [(i + 1, p.extract_text() or "") for i, p in enumerate(pdf.pages)]
            if sum(len(t) for _, t in alt) > total:
                out = alt
        except Exception:  # pragma: no cover
            pass
    total = sum(len(t) for _, t in out)
    if total < 20:
        # scanned document: OCR
        pages = extract_text(path, ocr_mode="always", ocr_dpi=250)
        out = [(p.page, "\n".join(r.text for r in sorted(p.runs, key=lambda r: (r.bbox[1], r.bbox[0])))) for p in pages]
    joined = 0
    trimmed: list[tuple[int, str]] = []
    for page, text in out:
        if joined >= max_chars:
            break
        trimmed.append((page, text[: max_chars - joined]))
        joined += len(text)
    return trimmed


@dataclass
class ImageTile:
    page: int
    label: str
    region: list[float]  # normalized [x0,y0,x1,y1]
    png: bytes
    width: int
    height: int


def render_for_ai(
    path: Path,
    max_pages: int = 4,
    dpi: int = 200,
    tile_threshold_px: int = 2400,
    tile_max_px: int = 1800,
    overlap: float = 0.08,
) -> list[ImageTile]:
    """Render pages for multimodal AI input.

    Each page gets an overview image. Large sheets are additionally split into
    overlapping tiles so small dimension text stays legible for the model.
    """
    tiles: list[ImageTile] = []
    doc = open_pdf(path)
    try:
        for i, page in enumerate(doc):
            if i >= max_pages:
                break
            page_no = i + 1
            w_pt, h_pt = page.rect.width, page.rect.height
            # overview limited to tile_max_px on the long side
            ov_zoom = min(dpi / 72, tile_max_px / max(w_pt, h_pt))
            pix = page.get_pixmap(matrix=fitz.Matrix(ov_zoom, ov_zoom), alpha=False)
            tiles.append(ImageTile(page_no, f"Page {page_no} overview", [0, 0, 1, 1], pix.tobytes("png"), pix.width, pix.height))
            full_long = max(w_pt, h_pt) * dpi / 72
            if full_long <= tile_threshold_px:
                continue
            cols = max(1, math.ceil(w_pt * dpi / 72 / tile_max_px))
            rows = max(1, math.ceil(h_pt * dpi / 72 / tile_max_px))
            cols, rows = min(cols, 4), min(rows, 4)
            for r in range(rows):
                for c in range(cols):
                    x0 = max(0.0, c / cols - overlap / 2)
                    x1 = min(1.0, (c + 1) / cols + overlap / 2)
                    y0 = max(0.0, r / rows - overlap / 2)
                    y1 = min(1.0, (r + 1) / rows + overlap / 2)
                    # clip in displayed space -> convert to unrotated page space
                    disp = fitz.Rect(x0 * w_pt, y0 * h_pt, x1 * w_pt, y1 * h_pt)
                    clip = disp * page.derotation_matrix
                    clip.normalize()
                    zoom = min(dpi / 72, tile_max_px / max(disp.width, disp.height))
                    tp = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=clip, alpha=False)
                    tiles.append(
                        ImageTile(
                            page_no,
                            f"Page {page_no} tile row {r + 1}/{rows} col {c + 1}/{cols}",
                            [round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)],
                            tp.tobytes("png"),
                            tp.width,
                            tp.height,
                        )
                    )
    finally:
        doc.close()
    return tiles


def pdf_bytes(path: Path) -> bytes:
    return Path(path).read_bytes()


def png_from_bytes(data: bytes) -> io.BytesIO:
    return io.BytesIO(data)
