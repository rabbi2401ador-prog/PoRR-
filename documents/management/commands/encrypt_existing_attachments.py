"""Encrypt PDF attachments that are still stored in plaintext (SEC-08).

Safe by design:
  * each file is read with a closed handle, encrypted, and the ciphertext is
    decrypted again and compared before anything is changed;
  * the new encrypted file + database row are committed atomically;
  * the old plaintext file is deleted only after the commit succeeded, and any
    file that cannot be deleted (e.g. locked on Windows) is reported, not lost;
  * --dry-run shows what would happen without changing anything.

Back up the database and storage/ before running, and keep the key safe:
encrypted files cannot be recovered without it.
"""
import uuid

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from documents.attachment_crypto import ENCRYPTED_SUFFIX, get_cipher
from documents.models import DocumentAttachment


class Command(BaseCommand):
    help = "Encrypt existing unencrypted PoRR PDF attachments in storage (verifies each file)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="List what would be encrypted; change nothing.")

    def handle(self, *args, dry_run=False, **options):
        cipher = get_cipher()
        if cipher is None:
            raise CommandError("PORR_ATTACHMENT_ENCRYPTION_KEY is missing from .env. Run generate_attachment_key first.")

        pending = list(DocumentAttachment.objects.filter(is_encrypted=False).order_by("pk"))
        if dry_run:
            for attachment in pending:
                self.stdout.write(f"would encrypt #{attachment.pk} {attachment.file.name} ({attachment.original_name})")
            self.stdout.write(self.style.WARNING(f"Dry run: {len(pending)} attachment(s) would be encrypted."))
            return

        encrypted, failed, orphaned = 0, [], []
        for attachment in pending:
            old_name = attachment.file.name
            storage = attachment.file.storage
            try:
                with attachment.file.open("rb") as handle:
                    raw = handle.read()
                token = cipher.encrypt(raw)
                if cipher.decrypt(token) != raw:  # never trust an unverified ciphertext
                    raise ValueError("decryption round-trip mismatch")
                with transaction.atomic():
                    attachment.file.save(f"{uuid.uuid4().hex}{ENCRYPTED_SUFFIX}", ContentFile(token), save=False)
                    attachment.is_encrypted = True
                    attachment.save(update_fields=["file", "is_encrypted"])
            except Exception as exc:  # keep going; report at the end
                failed.append(f"#{attachment.pk} {old_name}: {exc}")
                continue
            encrypted += 1
            try:
                if old_name and old_name != attachment.file.name:
                    storage.delete(old_name)
            except OSError as exc:
                orphaned.append(f"{old_name} ({exc})")

        self.stdout.write(self.style.SUCCESS(f"Encrypted {encrypted} attachment(s)."))
        for line in failed:
            self.stdout.write(self.style.ERROR(f"FAILED {line}"))
        for line in orphaned:
            self.stdout.write(self.style.WARNING(f"Plaintext copy could not be deleted - remove manually: {line}"))
        if failed:
            raise CommandError(f"{len(failed)} attachment(s) could not be encrypted; see messages above.")
