"""Read a clinic document into numbered lines, following render.py's line convention.

    PDF   - (page, line within the page as pdfplumber's extract_text().splitlines() gives it)
    DOCX  - (None, index of the non-empty paragraph, from 1)
    Image - (1, text line counted from the top, from 1)

Everything returned here is untrusted text from outside the system.

OCR results are cached under Settings.cache_dir / "ocr" (".cache/ocr" locally,
/tmp/priorauth-cache/ocr in containers, where only /tmp is writable).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Literal

from priorauth.config import Settings, get_settings
from priorauth.tracing import doc_summary, file_name, traceable

OCR_CACHE_SUBDIR = "ocr"
# Pins the OCR cache folder when set (tests do); None = Settings.cache_dir / "ocr".
DEFAULT_CACHE: Path | None = None
SUPPORTED = {".pdf", ".docx", ".png", ".jpg", ".jpeg"}
MIN_TEXT_CHARS = 20  # a PDF page with fewer non-space characters is an image page


@dataclass(frozen=True)
class Line:
    page: int | None
    number: int
    text: str
    ocr: bool = False


@dataclass
class DocText:
    file: str
    lines: list[Line]
    is_scan: bool
    is_image: bool
    page_count: int

    @property
    def text(self) -> str:
        return "\n".join(ln.text for ln in self.lines)


class _Default(Enum):
    """read_document's "cache_dir not given": the OCR cache from ocr_cache_dir().
    (None already means "no cache".)"""

    CACHE = "default"


def ocr_cache_dir() -> Path:
    """The OCR cache folder, decided at call time: DEFAULT_CACHE if pinned, else Settings."""
    if DEFAULT_CACHE is not None:
        return DEFAULT_CACHE
    return get_settings().cache_dir / OCR_CACHE_SUBDIR


def _read_trace_in(inputs: dict) -> dict:
    return {"file": file_name(inputs.get("path")), "cache": inputs.get("cache_dir") is not None}


@traceable(name="intake.read_document", process_inputs=_read_trace_in, process_outputs=doc_summary)
def read_document(
    path: Path, cache_dir: Path | None | Literal[_Default.CACHE] = _Default.CACHE
) -> DocText:
    """The document's numbered lines. cache_dir: omitted = ocr_cache_dir(), a folder = that
    folder, None = no OCR cache."""
    path = Path(path)
    if cache_dir is _Default.CACHE:
        cache_dir = ocr_cache_dir()
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _read_pdf(path, cache_dir)
    if suffix == ".docx":
        return _read_docx(path)
    if suffix in {".png", ".jpg", ".jpeg"}:
        return _read_image(path, cache_dir)
    return DocText(path.name, [], False, False, 1)


# ---------------------------------------------------------------------------
# Text layers
# ---------------------------------------------------------------------------


def _read_pdf(path: Path, cache_dir: Path | None) -> DocText:
    import pdfplumber

    pages: list[list[str] | None] = []  # None = needs OCR
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            pages.append(
                text.splitlines() if len("".join(text.split())) >= MIN_TEXT_CHARS else None
            )

    image_pages = [i for i, p in enumerate(pages) if p is None]
    if image_pages:
        ocred = _cached(path, cache_dir, lambda: _ocr_pdf_pages(path, image_pages))
        for i, page_lines in zip(image_pages, ocred, strict=True):
            pages[i] = page_lines

    lines = [
        Line(p, i, t, ocr=(p - 1) in image_pages)
        for p, page_lines in enumerate(pages, 1)
        for i, t in enumerate(page_lines or [], 1)
    ]
    return DocText(path.name, lines, bool(image_pages), False, max(len(pages), 1))


def _read_docx(path: Path) -> DocText:
    import docx

    paras = [p.text for p in docx.Document(str(path)).paragraphs if p.text.strip()]
    return DocText(path.name, [Line(None, i, t) for i, t in enumerate(paras, 1)], False, False, 1)


def _read_image(path: Path, cache_dir: Path | None) -> DocText:
    from PIL import Image

    def run() -> list[list[str]]:
        with Image.open(path) as img:
            return [ocr_image(img.convert("RGB"))]

    page_lines = _cached(path, cache_dir, run)[0]
    lines = [Line(1, i, t, ocr=True) for i, t in enumerate(page_lines, 1)]
    return DocText(path.name, lines, False, True, 1)


# ---------------------------------------------------------------------------
# OCR
# ---------------------------------------------------------------------------

OCR_DPI = 300
MIN_WORD_CONF = 40  # Tesseract word confidence (0-100); lower is mostly noise
MIN_LINE_ALNUM = 4  # a kept OCR line has at least this many letters/digits
WINDOWS_DEFAULT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
_tesseract_cmd: str | None = None


def _find_tesseract() -> str | None:
    """TESSERACT_CMD (Settings: environment, then .env), then PATH, then the default Windows
    install folder. A TESSERACT_CMD that does not exist means no Tesseract."""
    import shutil

    # A fresh Settings: the setting is read now, and .env is never loaded into os.environ.
    cmd = Settings().tesseract_cmd
    if cmd is not None:
        return str(cmd) if cmd.exists() else None
    found = shutil.which("tesseract")
    if found:
        return found
    return str(WINDOWS_DEFAULT) if WINDOWS_DEFAULT.exists() else None


def tesseract_available() -> bool:
    return _find_tesseract() is not None


def _configure() -> bool:
    import pytesseract

    cmd = _find_tesseract()
    if cmd is None:
        return False
    pytesseract.pytesseract.tesseract_cmd = cmd
    return True


def preprocess(img, blur: bool = True):
    """Grayscale, light denoise, deskew, Otsu threshold. Takes and returns a numpy array.

    blur=False skips the median blur: it removes fax speckle, but a speck touching a thin
    digit can merge into it (a "1" read as "4"), so intake re-reads such pages without it."""
    import cv2
    import numpy as np

    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY) if img.ndim == 3 else img
    if blur:
        gray = cv2.medianBlur(gray, 3)
    dark = np.column_stack(np.where(gray < 128))
    if len(dark) > 50:
        angle = cv2.minAreaRect(dark[:, ::-1].astype(np.float32))[-1]
        if angle > 45:
            angle -= 90
        if 0.3 < abs(angle) < 10:
            h, w = gray.shape
            m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
            gray = cv2.warpAffine(
                gray, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
            )
    _, out = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return out


@traceable(
    name="intake.ocr_page",  # the image never goes into a trace: only its size
    process_inputs=lambda i: {"size": getattr(i.get("img"), "size", None)},
    process_outputs=lambda lines: {"lines": len(lines)},
)
def ocr_image(img, blur: bool = True) -> list[str]:
    """OCR a PIL image into text lines, top to bottom. No Tesseract → no lines (logged)."""
    import logging

    import numpy as np
    import pytesseract

    if not _configure():
        logging.getLogger(__name__).warning("Tesseract not found; image text skipped")
        return []
    try:
        data = pytesseract.image_to_data(
            preprocess(np.array(img), blur=blur),
            config="--psm 4",
            output_type=pytesseract.Output.DICT,
        )
    except (pytesseract.TesseractError, OSError) as e:
        logging.getLogger(__name__).warning("Tesseract failed: %s", e)
        return []
    groups: dict[tuple[int, int, int], list[tuple[int, int, str]]] = {}
    for i, word in enumerate(data["text"]):
        if word.strip() and float(data["conf"][i]) >= MIN_WORD_CONF:
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            groups.setdefault(key, []).append((data["top"][i], data["left"][i], word))
    ordered = sorted(groups.values(), key=lambda ws: min(t for t, _, _ in ws))
    lines = [" ".join(w for _, _, w in sorted(ws, key=lambda x: x[1])) for ws in ordered]
    # Fax speckle reads as short junk lines ("&", "eon"); they would shift line numbers.
    return [ln for ln in lines if sum(c.isalnum() for c in ln) >= MIN_LINE_ALNUM]


def _ocr_pdf_pages(path: Path, indexes: list[int], blur: bool = True) -> list[list[str]]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        return [
            ocr_image(pdf[i].render(scale=OCR_DPI / 72).to_pil().convert("RGB"), blur=blur)
            for i in indexes
        ]
    finally:
        pdf.close()


def ocr_page(
    path: Path,
    page: int,
    *,
    blur: bool = True,
    cache_dir: Path | None | Literal[_Default.CACHE] = _Default.CACHE,
) -> list[str]:
    """OCR one page (from 1) of a PDF, or an image (page 1), with the given settings.

    For re-reading a page differently from read_document (blur=False); cached apart from
    read_document's results."""
    from PIL import Image

    path = Path(path)
    if cache_dir is _Default.CACHE:
        cache_dir = ocr_cache_dir()

    def run() -> list[list[str]]:
        if path.suffix.lower() == ".pdf":
            return _ocr_pdf_pages(path, [page - 1], blur=blur)
        with Image.open(path) as img:
            return [ocr_image(img.convert("RGB"), blur=blur)]

    variant = f"p{page}-{'blur' if blur else 'noblur'}"
    return _cached(path, cache_dir, run, variant=variant)[0]


def _cached(path: Path, cache_dir: Path | None, run, variant: str = "") -> list[list[str]]:
    """OCR results keyed by the file's bytes (plus variant, for other OCR settings).
    Empty results are not cached."""
    import hashlib
    import json

    if cache_dir is None:
        return run()
    key = hashlib.sha256(path.read_bytes()).hexdigest() + (f"-{variant}" if variant else "")
    hit = Path(cache_dir) / f"{key}.json"
    if hit.exists():
        return json.loads(hit.read_text(encoding="utf-8"))["pages"]
    pages = run()
    if any(pages):
        hit.parent.mkdir(parents=True, exist_ok=True)
        hit.write_text(json.dumps({"pages": pages}), encoding="utf-8")
    return pages
