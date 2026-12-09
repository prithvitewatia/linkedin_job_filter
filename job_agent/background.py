"""Load the background document that generated answers are grounded in."""
from pathlib import Path

from django.conf import settings

# A line containing this marker is a fact the user still has to fill in.
PLACEHOLDER = "TODO"


class BackgroundDocumentError(Exception):
    """The background document is missing, empty or still has placeholders."""


def load_background(path=None) -> str:
    path = Path(path if path is not None else settings.BACKGROUND_PATH)
    if not path.is_file():
        raise BackgroundDocumentError(f"Background document not found: {path}")
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise BackgroundDocumentError(f"Background document is empty: {path}")
    unfilled = [
        number for number, line in enumerate(text.splitlines(), start=1)
        if PLACEHOLDER in line
    ]
    if unfilled:
        raise BackgroundDocumentError(
            f"Background document {path} still has {PLACEHOLDER} placeholders "
            f"on lines {unfilled}. Fill them in or delete those lines."
        )
    return text
