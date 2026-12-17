import hashlib
import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from ..models import PushSubscription
from ..services.webpush import public_key, validate_subscription


@login_required
@never_cache
@require_GET
def preferences(request):
    if not request.user.is_active or not request.user.tiene_acceso_panel:
        return HttpResponse(status=403)
    recent_scan = False
    try:
        status = json.loads((settings.BASE_DIR / 'private' / 'push-status.json').read_text(encoding='utf-8'))
        checked = parse_datetime(status.get('checked_at', ''))
        recent_scan = bool(checked and 0 <= (timezone.now() - checked).total_seconds() < 180)
    except (OSError, ValueError, TypeError):
        pass
    return render(request, 'notifications/preferences.html', {
        'push_public_key': public_key(), 'push_recent_scan': recent_scan,
    })


@login_required
@never_cache
@require_POST
def subscription(request):
    if not request.user.is_active or not request.user.tiene_acceso_panel:
        return JsonResponse({'error': 'Acceso denegado.'}, status=403)
    if not public_key():
        return JsonResponse({'error': 'Las notificaciones todavía no están configuradas.'}, status=503)
    if len(request.body) > 8192:
        return JsonResponse({'error': 'Solicitud demasiado grande.'}, status=400)
    try:
        payload = json.loads(request.body)
        info = validate_subscription(payload.get('subscription'))
    except (ValueError, AttributeError):
        return JsonResponse({'error': 'Suscripción inválida.'}, status=400)
    fingerprint = hashlib.sha256(info['endpoint'].encode()).hexdigest()
    if payload.get('action') == 'disable':
        PushSubscription.objects.filter(endpoint_hash=fingerprint, user=request.user).update(active=False)
        request.session.pop('push_subscription_id', None)
        return JsonResponse({'active': False})
    if payload.get('action') == 'test':
        sub = PushSubscription.objects.filter(endpoint_hash=fingerprint, user=request.user, active=True).first()
        if not sub:
            return JsonResponse({'error': 'Activa primero las notificaciones en este dispositivo.'}, status=409)
        now = timezone.now().timestamp()
        if now - request.session.get('push_test_at', 0) < 30:
            return JsonResponse({'error': 'Espera 30 segundos antes de enviar otra prueba.'}, status=429)
        request.session['push_test_at'] = now
        try:
            from pywebpush import webpush
            webpush(subscription_info=sub.subscription,
                    data=json.dumps({'title': 'Prueba de Parque Vehicular',
                                     'body': 'Este dispositivo puede recibir las notificaciones del sistema.',
                                     'url': '/notificaciones/', 'tag': 'parque-prueba'}),
                    vapid_private_key=str(settings.WEBPUSH_PRIVATE_KEY_PATH),
                    vapid_claims={'sub': settings.WEBPUSH_SUBJECT}, ttl=300, timeout=15)
        except Exception as exc:
            code = getattr(getattr(exc, 'response', None), 'status_code', None)
            if code in (404, 410):
                sub.active = False
                sub.save(update_fields=['active'])
                message = 'La suscripción caducó. Desactiva y vuelve a activar este dispositivo.'
            elif code in (401, 403):
                message = 'El proveedor rechazó la clave de envío. Desactiva y vuelve a activar este dispositivo.'
            else:
                message = f'Falló el envío al proveedor ({code or type(exc).__name__}).'
            return JsonResponse({'error': message}, status=502)
        return JsonResponse({'message': 'El proveedor aceptó la prueba. Si no aparece, revisa los permisos y notificaciones del sistema operativo.'})
    if payload.get('action') not in ('enable', 'status'):
        return JsonResponse({'error': 'Acción inválida.'}, status=400)
    if payload['action'] == 'status':
        active = PushSubscription.objects.filter(
            endpoint_hash=fingerprint, user=request.user, active=True,
        ).exists()
        return JsonResponse({'active': active})
    sub, _ = PushSubscription.objects.update_or_create(
        endpoint_hash=fingerprint,
        defaults={'user': request.user, 'subscription': info, 'active': True},
    )
    request.session['push_subscription_id'] = sub.pk
    return JsonResponse({'active': True})


@never_cache
@require_GET
def service_worker(request):
    content = (settings.BASE_DIR / 'core' / 'templates' / 'notifications' / 'service-worker.js').read_text(encoding='utf-8')
    response = HttpResponse(content, content_type='application/javascript')
    response['Service-Worker-Allowed'] = '/'
    return response


@require_GET
def manifest(request, tablet=False):
    return JsonResponse({
        'id': '/tablet/' if tablet else '/',
        'name': 'Parque Vehicular - PC Oficina' if tablet else 'Parque Vehicular',
        'short_name': 'PC Oficina' if tablet else 'Vehículos',
        'start_url': '/tablet/' if tablet else '/notificaciones/',
        'scope': '/tablet/' if tablet else '/',
        'display': 'standalone',
        'background_color': '#f8fafc', 'theme_color': '#2563eb',
        'icons': [
            {'src': '/static/images/push-192.png', 'sizes': '192x192', 'type': 'image/png'},
            {'src': '/static/images/push-512.png', 'sizes': '512x512', 'type': 'image/png'},
        ],
    }, content_type='application/manifest+json')
