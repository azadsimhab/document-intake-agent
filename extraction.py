"""
Real document text extraction. No mocks: this actually reads PDFs,
DOCX, and plain text files from disk using pdfplumber/python-docx.

pip install pdfplumber python-docx
"""
import os


def extract_text(file_path: str) -> tuple[str, float]:
    """Returns (extracted_text, confidence). Confidence is a real signal:
    fraction of pages that yielded non-trivial text, not a fabricated
    number -- a scanned/image-only PDF will legitimately score low here
    because pdfplumber can't extract text from an image without OCR."""
    ext = os.path.splitext(file_path)[1].lower()

    if ext == ".pdf":
        return _extract_pdf(file_path)
    elif ext == ".docx":
        return _extract_docx(file_path)
    elif ext in (".txt", ".md"):
        with open(file_path, "r", encoding="utf-8") as f:
            text = f.read()
        return text, 1.0 if text.strip() else 0.0
    else:
        raise ValueError(f"Unsupported file type: {ext}")


def _extract_pdf(file_path: str) -> tuple[str, float]:
    import pdfplumber

    pages_text = []
    pages_with_text = 0
    with pdfplumber.open(file_path) as pdf:
        total_pages = len(pdf.pages)
        for page in pdf.pages:
            text = page.extract_text() or ""
            if text.strip():
                pages_with_text += 1
            pages_text.append(text)

    confidence = pages_with_text / total_pages if total_pages else 0.0
    return "\n".join(pages_text), confidence


def _extract_docx(file_path: str) -> tuple[str, float]:
    import docx

    doc = docx.Document(file_path)
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    text = "\n".join(paragraphs)
    confidence = 1.0 if text.strip() else 0.0
    return text, confidence
