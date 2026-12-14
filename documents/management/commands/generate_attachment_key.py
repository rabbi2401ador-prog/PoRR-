from django.core.management.base import BaseCommand
from cryptography.fernet import Fernet


class Command(BaseCommand):
    help = "Generate a Fernet key for PoRR attachment encryption."

    def handle(self, *args, **options):
        self.stdout.write(Fernet.generate_key().decode())
        self.stdout.write(self.style.WARNING(
            "Copy this key into PORR_ATTACHMENT_ENCRYPTION_KEY in .env. Keep it outside the project backup and never commit it."
        ))
