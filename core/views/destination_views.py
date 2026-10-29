from decimal import Decimal, InvalidOperation
import json

from django.db import IntegrityError
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from ..models import DestinoGuardado


def puede_guardar_destinos(user):
    return user.is_authenticated and user.is_active and user.tiene_acceso_panel and (
        user.tiene_modulo('TABLET') or user.tiene_modulo('VEHICULOS')
    )


def destinos_para_mapa():
    return [
        {'id': d.pk, 'main_text': d.nombre, 'secondary_text': d.direccion,
         'display_name': f'{d.nombre} · {d.direccion}' if d.direccion else d.nombre,
         'lat': str(d.latitud), 'lon': str(d.longitud), 'saved': True}
        for d in DestinoGuardado.objects.all()
    ]


@require_POST
def guardar_destino(request):
    if not puede_guardar_destinos(request.user):
        return JsonResponse({'error': 'Inicia sesión con permiso de Tablet o Vehículos para guardar destinos.'}, status=403)
    if len(request.body) > 4096:
        return JsonResponse({'error': 'Solicitud demasiado grande.'}, status=400)
    try:
        data = json.loads(request.body)
        nombre = ' '.join(str(data.get('nombre', '')).split())
        direccion = str(data.get('direccion', '')).strip()
        lat = Decimal(str(data.get('latitud', '')))
        lon = Decimal(str(data.get('longitud', '')))
        if not nombre or len(nombre) > 150 or len(direccion) > 500:
            raise ValueError
        if not lat.is_finite() or not lon.is_finite() or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError
    except (ValueError, InvalidOperation, AttributeError, TypeError):
        return JsonResponse({'error': 'Escribe un nombre y selecciona una ubicación válida en el mapa.'}, status=400)
    if DestinoGuardado.objects.filter(nombre__iexact=nombre).exists():
        return JsonResponse({'error': 'Ya existe un destino con ese nombre. Usa un nombre distinto para cada sucursal.'}, status=409)
    try:
        destino = DestinoGuardado.objects.create(
            nombre=nombre, direccion=direccion, latitud=lat.quantize(Decimal('.000001')),
            longitud=lon.quantize(Decimal('.000001')), creado_por=request.user,
        )
    except IntegrityError:
        return JsonResponse({'error': 'Ya existe un destino con ese nombre.'}, status=409)
    return JsonResponse({'destination': {
        'id': destino.pk, 'main_text': destino.nombre, 'secondary_text': destino.direccion,
        'display_name': f'{destino.nombre} · {destino.direccion}' if destino.direccion else destino.nombre,
        'lat': str(destino.latitud), 'lon': str(destino.longitud), 'saved': True,
    }}, status=201)
