import os

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Crea la clave privada Web Push si no existe; nunca sobrescribe suscripciones.'

    def handle(self, **options):
        path = settings.WEBPUSH_PRIVATE_KEY_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            private = ec.generate_private_key(ec.SECP256R1())
            data = private.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
            with open(path, 'xb') as output:
                output.write(data)
            os.chmod(path, 0o600)
        self.stdout.write(self.style.SUCCESS('Clave Web Push preparada. Conserva una copia privada al migrar de servidor.'))
