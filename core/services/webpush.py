from django.db.models import Q
"""Advertencias persistentes y entrega Web Push independiente del navegador."""
import base64
import datetime
import hashlib
import json
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.urls import reverse

from ..models import OperacionVehicular, PolizaSeguro, PushAlert, PushDelivery, PushSubscription
from .alerts import license_alerts, service_alerts, verification_alerts


def public_key():
    path = settings.WEBPUSH_PRIVATE_KEY_PATH
    if not path.exists():
        return ''
    private = serialization.load_pem_private_key(path.read_bytes(), password=None)
    encoded = private.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint,
    )
    return base64.urlsafe_b64encode(encoded).rstrip(b'=').decode('ascii')


def validate_subscription(data):
    if not isinstance(data, dict):
        raise ValueError('Suscripción inválida.')
    endpoint = data.get('endpoint', '')
    if not isinstance(endpoint, str) or len(endpoint) > 2048:
        raise ValueError('Dirección de notificaciones inválida.')
    try:
        url = urlsplit(endpoint)
        host = url.hostname or ''
        allowed = (
            host == 'fcm.googleapis.com'
            or host == 'updates.push.services.mozilla.com'
            or host.endswith('.push.services.mozilla.com')
            or host.endswith('.push.apple.com')
            or host.endswith('.notify.windows.com')
        )
        if url.scheme != 'https' or url.port not in (None, 443) or url.username or url.password or url.fragment or not allowed:
            raise ValueError('Proveedor de notificaciones no admitido.')
        keys = data.get('keys', {})
        for name, length in [('p256dh', 65), ('auth', 16)]:
            value = keys.get(name, '')
            if not isinstance(value, str) or len(value) > 150:
                raise ValueError('Claves de notificación inválidas.')
            raw = base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True)
            if len(raw) != length or (name == 'p256dh' and raw[0] != 4):
                raise ValueError('Claves de notificación inválidas.')
    except (TypeError, AttributeError, UnicodeError) as exc:
        raise ValueError('Suscripción inválida.') from exc
    return {'endpoint': endpoint, 'keys': {k: keys[k] for k in ('p256dh', 'auth')}}


def allowed_user(user, module):
    if not (user.is_active and user.tiene_acceso_panel):
        return False
    # Pólizas se encuentran en Vehículos; las demás alertas tienen módulo propio.
    return user.tiene_modulo(module)


def alert_record(source, module, title, body, url):
    return {
        'fingerprint': hashlib.sha256(source.encode()).hexdigest(),
        'module': module, 'title': title[:200], 'body': body[:500], 'url': url,
    }


def queue_resource_checkout_alert(operation_id, tag_taken=None, card_taken=None):
    """Registra un aviso único cuando una salida se lleva TAG y/o tarjeta."""
    operation = (
        OperacionVehicular.objects
        .select_related('vehiculo', 'tag', 'tarjeta_gasolina')
        .filter(pk=operation_id)
        .first()
    )
    if not operation:
        return None
    if tag_taken is None:
        tag_taken = bool(operation.tag_id and operation.tag_llevado is not False)
    if card_taken is None:
        card_taken = bool(
            operation.tarjeta_gasolina_id
            and operation.tarjeta_gasolina_llevada is not False
        )
    tag_taken = bool(tag_taken and operation.tag_id)
    card_taken = bool(card_taken and operation.tarjeta_gasolina_id)
    if not tag_taken and not card_taken:
        return None

    resources = []
    if tag_taken:
        tag_name = operation.tag.nombre
        resources.append(tag_name if tag_name.upper().startswith('TAG') else f'TAG {tag_name}')
    if card_taken:
        resources.append(f'tarjeta {operation.tarjeta_gasolina.nombre}')
    resource_text = ' y '.join(resources)
    vehicle = operation.vehiculo
    vehicle_name = vehicle.placas if vehicle else 'vehículo sin placa'
    driver_name = operation.conductor_nombre or 'Conductor sin nombre'
    record = alert_record(
        f'recursos-salida:{operation.pk}:{operation.tag_id if tag_taken else 0}:'
        f'{operation.tarjeta_gasolina_id if card_taken else 0}',
        'RECURSOS_VIAJE',
        f'Recursos de viaje: {vehicle_name}',
        f'{driver_name} se lleva {resource_text} en {vehicle_name}.',
        reverse('app_admin:recursos_viaje'),
    )
    alert, _ = PushAlert.objects.update_or_create(
        fingerprint=record['fingerprint'], defaults={**record, 'active': True},
    )
    for subscription in PushSubscription.objects.filter(active=True).select_related('user'):
        if allowed_user(subscription.user, alert.module):
            PushDelivery.objects.get_or_create(subscription=subscription, alert=alert)
    return alert


def current_alerts():
    """Mismas reglas del dashboard; sin truncar a sus primeras cinco tarjetas."""
    for service in service_alerts():
        vehicle = service.vehiculo
        name = f'{vehicle.placas} · {vehicle.nombre_vehiculo or vehicle.marca}'
        # Dos disparadores independientes: tiempo puede comenzar después que km.
        for criterion, warning, overdue, target, detail in (
            ('km', service.proximoPorKilometraje(), service.vencidoPorKilometraje(),
             service.proximo_servicio_km, f'Faltan {service.kmRestantesServicio()} km'),
            ('tiempo', service.proximoPorTiempo(), service.vencidoPorTiempo(),
             service.proximo_servicio_fecha, f'Faltan {service.diasRestantesServicio()} días'),
        ):
            if warning or overdue:
                stage = 'vencido' if overdue else 'proximo'
                body = f'Servicio {"vencido" if overdue else "próximo"} por {criterion}. '
                body += service.motivoAlertaServicio() if overdue else detail
                yield alert_record(
                    f'servicio:{service.pk}:{criterion}:{target}:{stage}', 'SERVICIOS',
                    f'Servicio por {criterion}: {name}', body,
                    reverse('app_admin:servicios_list'),
                )
    for period in verification_alerts():
        vehicle = period['vehiculo']
        yield alert_record(
            f'verificacion:{period["key"]}:{period["fecha_limite"]}:{period["estado_visual"]}',
            'VERIFICACIONES', f'Verificación: {vehicle.placas}',
            f'{period["periodo_nombre"]}: {period["detalle_alerta"]}',
            reverse('app_admin:verificaciones_list'),
        )
    for driver in license_alerts():
        stage = 'vencida' if driver.licencia_vencida() else 'proxima'
        yield alert_record(
            f'licencia:{driver.pk}:{driver.licencia_vencimiento}:{stage}',
            'CONDUCTORES', f'Licencia: {driver.nombre}',
            f'Licencia {"vencida" if stage == "vencida" else "próxima a vencer"}. Fecha: {driver.licencia_vencimiento:%d/%m/%Y}.',
            reverse('app_admin:conductores_list'),
        )
    for policy in PolizaSeguro.objects.select_related('empresa').filter(
        fecha_fin__lte=timezone.localdate() + datetime.timedelta(days=60),
    ):
        yield alert_record(
            f'poliza:{policy.pk}:{policy.fecha_fin}:{policy.estado_vigencia}',
            'VEHICULOS', f'Póliza: {policy.empresa.nombre}',
            f'Póliza {policy.numero_poliza}: vence el {policy.fecha_fin:%d/%m/%Y}.',
            reverse('app_admin:polizas_seguro_list'),
        )


def synchronize_alerts(records=None):
    # Calcular primero: si falla la base, no desactivar advertencias existentes.
    records = list(current_alerts() if records is None else records)
    with transaction.atomic():
        for record in records:
            PushAlert.objects.update_or_create(
                fingerprint=record['fingerprint'], defaults={**record, 'active': True},
            )
        PushAlert.objects.filter(active=True).exclude(module='RECURSOS_VIAJE').exclude(
            fingerprint__in=[record['fingerprint'] for record in records],
        ).update(active=False)
        PushAlert.objects.filter(
            module='RECURSOS_VIAJE', active=True,
            created_at__lt=timezone.now() - datetime.timedelta(days=1),
        ).update(active=False)
    return len(records)


def dispatch_notifications(sender=None):
    from pywebpush import webpush, WebPushException
    sender = sender or webpush
    if not public_key():
        raise RuntimeError('Ejecuta manage.py configurar_push antes de enviar.')
    # Una fila por dispositivo y advertencia, incluso con varios procesos.
    for sub in PushSubscription.objects.filter(active=True).select_related('user'):
        for alert in PushAlert.objects.filter(active=True):
            if allowed_user(sub.user, alert.module):
                PushDelivery.objects.get_or_create(subscription=sub, alert=alert)

    sent = 0
    now = timezone.now()
    # Recuperar entregas cuyo proceso se interrumpió, sin reenviar las confirmadas.
    PushDelivery.objects.filter(status='sending', next_attempt_at__lte=now).update(status='pending')
    due = PushDelivery.objects.filter(
        next_attempt_at__lte=now,
    ).filter(
        Q(status='pending') | Q(status='failed', alert__module='RECURSOS_VIAJE', error_code__in=(
            'network', 'ConnectionError', 'Timeout', 'ConnectTimeout', 'ReadTimeout',
            '429', '500', '502', '503', '504',
        )),
    ).select_related('subscription__user', 'alert')
    for delivery in due.iterator():
        sub, alert = delivery.subscription, delivery.alert
        if not sub.active or not alert.active or not allowed_user(sub.user, alert.module):
            continue
        claimed = PushDelivery.objects.filter(pk=delivery.pk, status=delivery.status, attempts=delivery.attempts).update(
            status='sending', next_attempt_at=now + datetime.timedelta(minutes=5),
            attempts=delivery.attempts + 1,
        )
        if not claimed:
            continue
        try:
            # No registrar endpoints, claves, nombres o mensajes en los logs.
            sender(
                subscription_info=validate_subscription(sub.subscription),
                data=json.dumps({
                    'title': alert.title, 'body': alert.body, 'url': alert.url,
                    'tag': alert.fingerprint,
                }, ensure_ascii=False),
                vapid_private_key=str(settings.WEBPUSH_PRIVATE_KEY_PATH),
                vapid_claims={'sub': settings.WEBPUSH_SUBJECT}, ttl=86400, timeout=15,
            )
        except WebPushException as exc:
            code = getattr(getattr(exc, 'response', None), 'status_code', None)
            if code in (404, 410):
                PushSubscription.objects.filter(pk=sub.pk).update(active=False)
                PushDelivery.objects.filter(pk=delivery.pk).update(status='expired', error_code=str(code))
            else:
                PushDelivery.objects.filter(pk=delivery.pk).update(
                    status='failed' if delivery.attempts + 1 >= 5 else 'pending',
                    error_code=str(code or 'network'),
                    next_attempt_at=now + datetime.timedelta(minutes=min(60, 2 ** min(delivery.attempts + 1, 6))),
                )
        except Exception as exc:
            PushDelivery.objects.filter(pk=delivery.pk).update(
                status='failed' if delivery.attempts + 1 >= 5 else 'pending',
                error_code=type(exc).__name__[:40],
                next_attempt_at=now + datetime.timedelta(minutes=min(60, 2 ** min(delivery.attempts + 1, 6))),
            )
        else:
            PushDelivery.objects.filter(pk=delivery.pk).update(status='sent', sent_at=timezone.now(), error_code='')
            sent += 1
    return sent
