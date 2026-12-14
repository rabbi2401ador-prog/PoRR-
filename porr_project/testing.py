"""Test helpers: build real PDF files (clean and deliberately unsafe) with PyMuPDF."""
import pymupdf as fitz  # PyMuPDF ("import fitz" is deprecated)
from django.core.files.uploadedfile import SimpleUploadedFile


def make_pdf_bytes(text="PoRR test document", *, open_action=None, embedded_file=False, password=None):
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    if open_action:
        document.xref_set_key(document.pdf_catalog(), "OpenAction", open_action)
    if embedded_file:
        document.embfile_add("payload.exe", b"MZ fake executable")
    options = {}
    if password:
        options = {"encryption": fitz.PDF_ENCRYPT_AES_256, "user_pw": password, "owner_pw": password + "-owner"}
    data = document.tobytes(**options)
    document.close()
    return data


def pdf_upload(name="document.pdf", data=None, **kwargs):
    return SimpleUploadedFile(name, data if data is not None else make_pdf_bytes(**kwargs), content_type="application/pdf")
