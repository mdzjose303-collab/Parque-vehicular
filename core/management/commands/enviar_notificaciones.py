import json
import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections
from django.utils import timezone

from core.services.verification_calendar import ensure_annual_verifications
from core.services.webpush import dispatch_notifications, synchronize_alerts

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Revisa advertencias y entrega notificaciones aun con las páginas cerradas.'

    def add_arguments(self, parser):
        parser.add_argument('--watch', action='store_true', help='Mantener el proceso activo.')
        parser.add_argument('--interval', type=int, default=15)

    def handle(self, **options):
        if options['interval'] < 15:
            raise CommandError('El intervalo mínimo es de 15 segundos.')
        ultimo_dia = None
        while True:
            close_old_connections()
            try:
                hoy = timezone.localdate()
                if hoy != ultimo_dia:
                    ensure_annual_verifications(hoy.year)
                    ultimo_dia = hoy
                count = synchronize_alerts()
                sent = dispatch_notifications()
                status = {'checked_at': timezone.now().isoformat(), 'alerts': count, 'sent': sent}
                path = settings.BASE_DIR / 'private' / 'push-status.json'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(status), encoding='utf-8')
                self.stdout.write(f'Advertencias activas: {count}. Notificaciones enviadas: {sent}.')
            except KeyboardInterrupt:
                return
            except Exception as exc:
                # Solo el tipo: los errores de terceros pueden contener endpoints privados.
                if not options['watch']:
                    raise CommandError(f'No se pudo completar la revisión ({type(exc).__name__}).') from None
                logger.error('Revisión push fallida: %s', type(exc).__name__)
            if not options['watch']:
                return
            time.sleep(options['interval'])
