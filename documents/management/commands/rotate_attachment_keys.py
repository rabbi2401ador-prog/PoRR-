"""Re-encrypt every encrypted attachment under the newest key.

Key rotation steps:
  1. python manage.py generate_attachment_key            (new key)
  2. In .env: PORR_ATTACHMENT_ENCRYPTION_KEY=<new key>,<old key>
  3. python manage.py rotate_attachment_keys
  4. Remove the old key from .env once this reports 0 failures.
"""
import uuid

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from documents.attachment_crypto import ENCRYPTED_SUFFIX, configured_keys, get_cipher
from documents.models import DocumentAttachment


class Command(BaseCommand):
    help = "Re-encrypt all encrypted attachments with the first key in PORR_ATTACHMENT_ENCRYPTION_KEY."

    def handle(self, *args, **options):
        cipher = get_cipher()
        if cipher is None:
            raise CommandError("PORR_ATTACHMENT_ENCRYPTION_KEY is not configured.")
        if len(configured_keys()) < 2:
            self.stdout.write(self.style.WARNING("Only one key configured: files will be re-encrypted with the same key."))
        rotated, failed, orphaned = 0, [], []
        for attachment in DocumentAttachment.objects.filter(is_encrypted=True).order_by("pk"):
            old_name = attachment.file.name
            storage = attachment.file.storage
            try:
                with attachment.file.open("rb") as handle:
                    token = handle.read()
                plaintext = cipher.decrypt(token)
                new_token = cipher.rotate(token)
                if cipher.decrypt(new_token) != plaintext:
                    raise ValueError("decryption round-trip mismatch")
                # Write a NEW file and switch the row atomically; never overwrite in place.
                with transaction.atomic():
                    attachment.file.save(f"{uuid.uuid4().hex}{ENCRYPTED_SUFFIX}", ContentFile(new_token), save=False)
                    attachment.save(update_fields=["file"])
            except Exception as exc:
                failed.append(f"#{attachment.pk} {old_name}: {exc}")
                continue
            rotated += 1
            try:
                storage.delete(old_name)
            except OSError as exc:
                orphaned.append(f"{old_name} ({exc})")
        self.stdout.write(self.style.SUCCESS(f"Rotated {rotated} attachment(s)."))
        for line in failed:
            self.stdout.write(self.style.ERROR(f"FAILED {line}"))
        for line in orphaned:
            self.stdout.write(self.style.WARNING(f"Old encrypted copy could not be deleted - remove manually: {line}"))
        if failed:
            raise CommandError(f"{len(failed)} attachment(s) could not be rotated; keep the old key until fixed.")
