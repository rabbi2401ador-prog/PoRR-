"""Reject PDFs that carry active content (SEC-09).

Approvers must open every uploaded PDF, so a PDF with JavaScript, a launch
action or an embedded executable is a direct path to an approver's workstation.
The file is parsed with PyMuPDF (not searched as raw bytes), so obfuscated names
such as ``/J#61vaScript`` are normalised before checking.
"""
import re

import pymupdf as fitz  # PyMuPDF ("import fitz" is deprecated)

# PDF name -> human-readable reason shown to the user.
BLOCKED_NAMES = {
    "/JavaScript": "JavaScript",
    "/JS": "JavaScript",
    "/Launch": "a launch action (can start programs)",
    "/EmbeddedFile": "embedded files",
    "/EmbeddedFiles": "embedded files",
    "/RichMedia": "embedded media",
    "/XFA": "XFA scripted forms",
    "/SubmitForm": "a form that submits data to a website",
    "/ImportData": "a form data import action",
}
_PDF_NAME = re.compile(r"/[A-Za-z0-9]+")


def find_active_content(data):
    """Return a sorted list of reasons the PDF is unsafe; empty list if it looks clean."""
    try:
        document = fitz.open(stream=data, filetype="pdf")
    except Exception:
        return ["content that could not be read as a valid PDF"]
    with document:
        if not document.is_pdf:
            return ["content that is not a PDF"]
        if document.needs_pass:
            return ["password protection (it cannot be checked)"]
        reasons = set()
        if document.embfile_count():
            reasons.add("embedded files")
        for xref in range(1, document.xref_length()):
            try:
                source = document.xref_object(xref, compressed=True)
            except Exception:
                continue
            for name in _PDF_NAME.findall(source):
                if name in BLOCKED_NAMES:
                    reasons.add(BLOCKED_NAMES[name])
        return sorted(reasons)
