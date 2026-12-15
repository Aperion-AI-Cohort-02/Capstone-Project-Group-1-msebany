"""Turn a clean rendered PDF into an image-only "scanned" or "faxed" PDF.

Each page is rasterized with pypdfium2, degraded with an Augraphy pipeline and saved
back as a PDF with no text layer, so the intake tool must use OCR. Page count and the
order of lines on each page are unchanged, so sources.json page/line references taken
from the clean PDF still hold.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Literal

DPI = 200
Style = Literal["scan", "fax"]


def _pipeline(style: Style, seed: int):
    from augraphy import (
        AugraphyPipeline,
        DirtyDrum,
        Faxify,
        Geometric,
        InkBleed,
        LightingGradient,
        LowInkRandomLines,
        NoiseTexturize,
    )

    if style == "scan":
        ink = [InkBleed(intensity_range=(0.1, 0.3), kernel_size=(3, 3), severity=(0.2, 0.3))]
        paper = [NoiseTexturize(sigma_range=(2, 4), turbulence_range=(2, 4))]
        post = [
            LightingGradient(max_brightness=255, min_brightness=200),
            Geometric(rotate_range=(-1, 1), padding_value=(255, 255, 255)),
        ]
    elif style == "fax":
        ink = [LowInkRandomLines(count_range=(3, 6), use_consistent_lines=False)]
        paper = []
        post = [
            DirtyDrum(line_width_range=(1, 2), noise_intensity=0.2),
            Faxify(
                scale_range=(1.0, 1.1),
                monochrome=1,
                monochrome_method="threshold_otsu",
                halftone=0,
                numba_jit=0,
            ),
        ]
    else:
        raise ValueError(f"unknown scan style {style!r}")
    # OpenCV's RNG seed must fit a signed 32-bit int.
    return AugraphyPipeline(
        ink_phase=ink, paper_phase=paper, post_phase=post, random_seed=seed % 2**31
    )


def degrade_pdf(clean_pdf: Path, out_pdf: Path, style: Style, seed: int) -> int:
    """Write a degraded image-only copy of `clean_pdf` to `out_pdf`. Returns page count."""
    import numpy as np
    import pypdfium2
    from PIL import Image

    pipeline = _pipeline(style, seed)
    pages: list[Image.Image] = []
    pdf = pypdfium2.PdfDocument(str(clean_pdf))
    try:
        for page in pdf:
            gray = np.asarray(page.render(scale=DPI / 72).to_pil().convert("L"))
            out = pipeline(gray)
            if out.ndim == 3:
                out = out[..., 0]
            pages.append(Image.fromarray(out.astype(np.uint8), mode="L"))
    finally:
        pdf.close()
    # Fixed metadata so the same input always gives the same bytes.
    fixed = time.gmtime(1767225600)  # 2026-01-01T00:00:00Z
    pages[0].save(
        out_pdf,
        "PDF",
        resolution=DPI,
        save_all=True,
        append_images=pages[1:],
        title="Scanned document",
        creationDate=fixed,
        modDate=fixed,
    )
    return len(pages)
