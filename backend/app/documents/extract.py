from pathlib import Path

import pymupdf

from app.schemas.models import TextSource

MIN_CHARS = 30
MAX_PAGES = 5


class ExtractionError(Exception):
    pass


def extract_text(path: Path) -> tuple[str | None, TextSource]:
    """Text is None when Gemini has to read the file itself."""
    try:
        doc = pymupdf.open(path)
    except Exception as e:
        raise ExtractionError(f"unreadable file: {e}")

    with doc:
        if doc.needs_pass:
            raise ExtractionError("password-protected file")
        if doc.page_count > MAX_PAGES:
            raise ExtractionError("too many pages")
        if not doc.is_pdf:  # PNG or JPG
            return None, TextSource.VISION
        pages = [page.get_text().strip() for page in doc]

    if any(len(text) < MIN_CHARS for text in pages):
        return None, TextSource.VISION
    return "\n".join(pages), TextSource.PDF_TEXT