import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))      # steps 1-2 import as `ingestion.*` / `chunking.*`
sys.path.insert(0, str(ROOT))              # steps 3-4 import as `src.retrieval.*`

from ingestion.config import Config  # noqa: E402
from ingestion.layout import Line, Span  # noqa: E402

SOURCE_PDF = ROOT / "data" / "raw" / "CGI-2026.pdf"
TABLES_PDF = ROOT / "data" / "raw" / "CGI-2026-Tableaux de référence.pdf"


@pytest.fixture
def cfg():
    return Config()


def make_line(text, page=1, x0=56.7, y0=100.0, size=11.0, bold=False, spans=None):
    """Synthetic Line. ``spans`` = list of (text, size, flags) to build mixed styles."""
    flags = 16 if bold else 0
    if spans is None:
        spans = [(text, size, flags)]
    sp, x = [], x0
    for t, s, f in spans:
        w = len(t) * s * 0.5
        sp.append(Span(t, s, f, "Tahoma-Bold" if f & 16 else "Tahoma", (x, y0, x + w, y0 + s * 1.2),
                       y0 + s))
        x += w
    ln = Line(page, sp, x0, y0, x, y0 + size * 1.2, y0 + size)
    ln.text = "".join(t for t, _, _ in spans).strip()
    return ln


@pytest.fixture
def line():
    return make_line


@pytest.fixture(scope="session")
def pdf():
    if not SOURCE_PDF.exists():
        pytest.skip("CGI 2026 PDF not available")
    import pymupdf
    return pymupdf.open(SOURCE_PDF)


@pytest.fixture(scope="session")
def tables_pdf():
    if not TABLES_PDF.exists():
        pytest.skip("reference tables PDF not available")
    import pymupdf
    return pymupdf.open(TABLES_PDF)
