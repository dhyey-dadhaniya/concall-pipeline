"""Stage 2 (extract): PDF -> clean text -> chunks."""
import re
from collections import Counter

import pymupdf

MIN_CHARS = 6000  # a real transcript is much longer than a cover letter with a link


class NotATranscript(Exception):
    pass


def read_pages(pdf_bytes):
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        return [page.get_text() for page in doc]


def _shape(line):
    """'Page 3 of 20' and 'Page 4 of 20' get the same shape."""
    return re.sub(r"\d+", "#", line.strip().lower())


def clean_pages(pages):
    """Remove headers/footers, page numbers and the cover letter."""
    split = [[l.strip() for l in p.splitlines() if l.strip()] for p in pages]

    # A line near the top or bottom of most pages is a header or footer
    seen = Counter()
    for lines in split:
        seen.update({_shape(l) for l in lines[:4] + lines[-4:]})
    limit = max(3, len(split) // 2)
    # Speaker labels such as "Moderator:" also repeat, but must stay
    repeated = {shape for shape, n in seen.items() if n >= limit and not shape.endswith(":")}

    cleaned = []
    for lines in split:
        keep = []
        for i, line in enumerate(lines):
            at_edge = i < 4 or i >= len(lines) - 4
            if at_edge and _shape(line) in repeated:
                continue
            if re.fullmatch(r"(page\s*)?\d+(\s*of\s*\d+)?", line, re.IGNORECASE):
                continue
            keep.append(line)
        cleaned.append("\n".join(keep))

    # The call usually starts with "Moderator:"; pages before it are the cover letter
    for i, page in enumerate(cleaned[:5]):
        if re.search(r"^(moderator|operator)\s*:", page, re.IGNORECASE | re.MULTILINE):
            cleaned = cleaned[i:]
            break
    return "\n".join(cleaned)


def extract_text(pdf_bytes):
    """Returns (clean_text, raw_first_pages). The raw part still has the headers."""
    pages = read_pages(pdf_bytes)
    text = clean_pages(pages)
    if len(text) < MIN_CHARS:
        # Covers notices that only link to a recording, and scanned image PDFs
        raise NotATranscript(f"Only {len(text)} characters of text found")
    return text, "\n".join(pages[:3])


def chunk_text(text, size=30000, overlap=1000):
    """Split long text at line breaks. Chunks overlap so no point is cut in half."""
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = text.rfind("\n", start + size // 2, end)
            if cut != -1:
                end = cut
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks
