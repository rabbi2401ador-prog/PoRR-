"""Encryption at rest for uploaded PDF attachments (SEC-08).

``PORR_ATTACHMENT_ENCRYPTION_KEY`` holds one Fernet key, or a comma-separated
list for key rotation: the FIRST key encrypts new files, every key is tried when
decrypting (cryptography's MultiFernet). To rotate: put the new key first, keep
the old key after it, run ``manage.py rotate_attachment_keys``, then remove the
old key.

When a key is configured, every new upload is encrypted before it touches disk.
Without a key (development only — production refuses to start, see settings.py)
files are stored as before.
"""
import uuid

from cryptography.fernet import Fernet, InvalidToken, MultiFernet  # noqa: F401  (InvalidToken re-exported)
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.files.base import ContentFile

ENCRYPTED_SUFFIX = ".pdf.enc"


def configured_keys():
    raw = getattr(settings, "PORR_ATTACHMENT_ENCRYPTION_KEY", "") or ""
    return [key.strip() for key in raw.split(",") if key.strip()]


def get_cipher():
    """MultiFernet for the configured key(s), or None when no key is set."""
    keys = configured_keys()
    if not keys:
        return None
    try:
        return MultiFernet([Fernet(key.encode()) for key in keys])
    except (ValueError, TypeError) as exc:
        raise ImproperlyConfigured(
            "PORR_ATTACHMENT_ENCRYPTION_KEY is not a valid Fernet key (or comma-separated list of keys). "
            "Generate one with: python manage.py generate_attachment_key"
        ) from exc


def store_attachment(document, uploaded):
    """Create a DocumentAttachment for ``uploaded``, encrypting it when a key is configured."""
    from .models import DocumentAttachment

    attachment = DocumentAttachment(document=document, original_name=uploaded.name, size_bytes=uploaded.size)
    cipher = get_cipher()
    if cipher is None:
        attachment.file = uploaded
        attachment.save()
        return attachment
    uploaded.seek(0)
    token = cipher.encrypt(uploaded.read())
    attachment.is_encrypted = True
    attachment.file.save(f"{uuid.uuid4().hex}{ENCRYPTED_SUFFIX}", ContentFile(token), save=False)
    attachment.save()
    return attachment


def read_attachment(attachment):
    """Return the plaintext PDF bytes. Raises ImproperlyConfigured / InvalidToken on key problems."""
    with attachment.file.open("rb") as handle:
        data = handle.read()
    if not attachment.is_encrypted:
        return data
    cipher = get_cipher()
    if cipher is None:
        raise ImproperlyConfigured("Attachment is encrypted but PORR_ATTACHMENT_ENCRYPTION_KEY is not configured.")
    return cipher.decrypt(data)
