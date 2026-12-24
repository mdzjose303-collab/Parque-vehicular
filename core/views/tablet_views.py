from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.http import JsonResponse, HttpResponseForbidden
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.urls import reverse
from django.db import models
import requests as http_requests
import hashlib
import json, secrets
from django.conf import settings
from ..models import Vehiculo, Conductor, AcompananteExterno, OperacionVehicular, Checklist, ServicioVehicular, OperacionEvidencia, TagVehicular, TarjetaGasolina
from ..constants import FUNCIONES_VEHICULARES, etiqueta_funcion_vehicular
from .destination_views import destinos_para_mapa, puede_guardar_destinos
from ..services.facial_recognition import FacialRecognitionError, recognize_from_base64
from ..services.webpush import queue_resource_checkout_alert

MOTIVOS_MANUALES = {
    'RECOLECCION_PAQUETE': 'Recolección de paquete',
    'ENTREGA_PAQUETE': 'Entrega de paquete',
    'COMPRA_MATERIALES': 'Compra de materiales',
    'COMBUSTIBLE': 'Carga de combustible',
    'TRAMITE': 'Trámite administrativo',
    'TRASLADO_INTERNO': 'Traslado interno',
    'INSTALACION': 'Instalación',
    'LEVANTAMIENTO': 'Levantamiento',
    'ENTREGA_PROYECTOS': 'Entrega de proyectos',
    'ENTREGA_DOCUMENTACION': 'Entrega de documentación',
    'EQUIPOS_LICITACION': 'Equipos de licitación',
    'DILIGENCIAS_OFICINA': 'Diligencias de oficina',
    'OTRO': 'Otro',
}


# ---------------------------------------------------------------------------
# Helpers privados
# ---------------------------------------------------------------------------

def _flujo_valido(request, vehiculo):
    """Devuelve el dict de sesión 'tablet_operacion' si es válido para este vehículo."""
    flujo = request.session.get('tablet_operacion')
    if not flujo or int(flujo.get('vehiculo_id', 0)) != vehiculo.pk:
        return None
    return flujo


def _puede_gestionar_incidencias(request):
    """Las incidencias de Mobile son información operativa exclusiva del administrador."""
    usuario = getattr(request, 'user', None)
    return bool(
        usuario
        and usuario.is_authenticated
        and (usuario.is_superuser or getattr(usuario, 'rol', None) == 'ADMIN')
    )


def _funciones_para_pc(vehiculos=None):
    funciones = dict(FUNCIONES_VEHICULARES)
    if vehiculos is None:
        vehiculos = Vehiculo.objects.only('funcion_vehicular', 'funciones_vehiculares')
    for vehiculo in vehiculos:
        for clave in vehiculo.funciones_asignadas():
            funciones.setdefault(clave, etiqueta_funcion_vehicular(clave))

    return funciones


def _generar_token_checklist():
    """Genera un token URL-safe único de 48 chars (equivalente a Str::random(48))."""
    while True:
        token = secrets.token_urlsafe(36)[:48]
        if not OperacionVehicular.objects.filter(mobile_checklist_token=token).exists():
            return token


def _generar_codigo_checklist():
    from ..services.mobile_codes import generate_mobile_code
    return generate_mobile_code()


def _reporte_servicios_endpoint():
    return str(getattr(settings, 'REPORTE_SERVICIOS_URL', '') or '').rstrip('/')


def _primer_texto(*valores):
    for valor in valores:
        if valor is None:
            continue
        texto = str(valor).strip()
        if texto:
            return texto
    return ''


def _coordenada(valor):
    if valor in (None, ''):
        return None
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _incidencias_mobile(limit=30):
    incidencias = []
    media_url = getattr(settings, 'MEDIA_URL', '/media/')

    evidencias = list(
        OperacionEvidencia.objects
        .filter(path__isnull=False)
        .filter(estado=OperacionEvidencia.ESTADO_PENDIENTE)
        .exclude(path='')
        .select_related('operacion_vehicular', 'operacion_vehicular__vehiculo')
        .order_by('-capturada_en', '-created_at')[:limit * 2]
    )
    evidencias_por_operacion_etapa = {}
    for evidencia in evidencias:
        key = (evidencia.operacion_vehicular_id, evidencia.etapa)
        evidencias_por_operacion_etapa.setdefault(key, evidencia)

    for evidencia in evidencias:
        if evidencia.tipo != 'DANIO':
            continue
        operacion = evidencia.operacion_vehicular
        vehiculo = operacion.vehiculo
        fecha = evidencia.capturada_en or evidencia.created_at or operacion.updated_at
        incidencias.append({
            'id': f'evidencia-{evidencia.id}',
            'tipo': 'Daño reportado',
            'etapa': 'Salida' if evidencia.etapa == 'SALIDA' else 'Regreso',
            'vehiculo': vehiculo.placas if vehiculo else 'Unidad sin registro',
            'vehiculo_nombre': str(vehiculo) if vehiculo else '',
            'conductor': operacion.conductor_nombre,
            'destino': operacion.destino,
            'descripcion': evidencia.descripcion or 'Daño reportado desde Mobile.',
            'fecha': fecha,
            'foto_url': f"{media_url}{evidencia.path}" if evidencia.path else '',
            'evidencia_id': evidencia.id,
        })

    evidencias_usadas = {
        int(item['id'].replace('evidencia-', ''))
        for item in incidencias
        if item['id'].startswith('evidencia-')
    }

    operaciones = (
        OperacionVehicular.objects
        .select_related('vehiculo')
        .filter(
            models.Q(observaciones_salida__isnull=False) |
            models.Q(observaciones_regreso__isnull=False)
        )
        .order_by('-updated_at')[:limit]
    )

    for operacion in operaciones:
        if (
            operacion.observaciones_salida
            and operacion.mobile_checklist_completed_at
            and evidencias_por_operacion_etapa.get((operacion.id, 'SALIDA'))
        ):
            vehiculo = operacion.vehiculo
            evidencia = evidencias_por_operacion_etapa.get((operacion.id, 'SALIDA'))
            if evidencia:
                evidencias_usadas.add(evidencia.id)
            incidencias.append({
                'id': f'obs-salida-{operacion.id}',
                'tipo': 'Observación',
                'etapa': 'Salida',
                'vehiculo': vehiculo.placas if vehiculo else 'Unidad sin registro',
                'vehiculo_nombre': str(vehiculo) if vehiculo else '',
                'conductor': operacion.conductor_nombre,
                'destino': operacion.destino,
                'descripcion': operacion.observaciones_salida,
                'fecha': operacion.mobile_checklist_completed_at,
                'foto_url': f"{media_url}{evidencia.path}" if evidencia and evidencia.path else '',
                'evidencia_id': evidencia.id if evidencia else None,
            })
        if (
            operacion.observaciones_regreso
            and operacion.mobile_regreso_completed_at
            and evidencias_por_operacion_etapa.get((operacion.id, 'REGRESO'))
        ):
            vehiculo = operacion.vehiculo
            evidencia = evidencias_por_operacion_etapa.get((operacion.id, 'REGRESO'))
            if evidencia:
                evidencias_usadas.add(evidencia.id)
            incidencias.append({
                'id': f'obs-regreso-{operacion.id}',
                'tipo': 'Observación',
                'etapa': 'Regreso',
                'vehiculo': vehiculo.placas if vehiculo else 'Unidad sin registro',
                'vehiculo_nombre': str(vehiculo) if vehiculo else '',
                'conductor': operacion.conductor_nombre,
                'destino': operacion.destino,
                'descripcion': operacion.observaciones_regreso,
                'fecha': operacion.mobile_regreso_completed_at,
                'foto_url': f"{media_url}{evidencia.path}" if evidencia and evidencia.path else '',
                'evidencia_id': evidencia.id if evidencia else None,
            })

    for evidencia in evidencias:
        if evidencia.id in evidencias_usadas:
            continue
        operacion = evidencia.operacion_vehicular
        vehiculo = operacion.vehiculo
        fecha = evidencia.capturada_en or evidencia.created_at or operacion.updated_at
        incidencias.append({
            'id': f'evidencia-general-{evidencia.id}',
            'tipo': 'Evidencia mobile',
            'etapa': 'Salida' if evidencia.etapa == 'SALIDA' else 'Regreso',
            'vehiculo': vehiculo.placas if vehiculo else 'Unidad sin registro',
            'vehiculo_nombre': str(vehiculo) if vehiculo else '',
            'conductor': operacion.conductor_nombre,
            'destino': operacion.destino,
            'descripcion': evidencia.descripcion or 'Fotografia registrada desde Mobile.',
            'fecha': fecha,
            'foto_url': f"{media_url}{evidencia.path}" if evidencia.path else '',
            'evidencia_id': evidencia.id,
        })

    incidencias.sort(key=lambda item: item['fecha'] or timezone.now(), reverse=True)
    return incidencias[:limit]


@require_POST
def atender_incidencia_mobile(request, evidencia_id):
    if not _puede_gestionar_incidencias(request):
        return HttpResponseForbidden('No tienes permiso para atender incidencias.')

    evidencia = get_object_or_404(
        OperacionEvidencia,
        pk=evidencia_id,
        estado=OperacionEvidencia.ESTADO_PENDIENTE,
    )
    evidencia.estado = OperacionEvidencia.ESTADO_ATENDIDA
    evidencia.atendida_en = timezone.now()
    evidencia.atendida_por = request.user.get_username()
    evidencia.save(update_fields=['estado', 'atendida_en', 'atendida_por', 'updated_at'])

    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or reverse('tablet:vehiculos')
    return redirect(next_url)


def _motivo_desde_tipo(tipo):
    return {
        'site_survey': 'Levantamiento',
        'reporte': 'Reporte de servicio',
    }.get(tipo, 'Ubicacion externa')


def _tipo_servicio_label(tipo):
    return {
        'site_survey': 'Levantamiento',
        'report': 'Reporte de servicio',
        'reporte': 'Reporte de servicio',
    }.get(tipo, 'Servicio externo')


def _descripcion_desde_ubicacion(cliente, item):
    partes = []
    if cliente:
        partes.append(f"Cliente: {cliente}")
    fecha = item.get('fecha') or item.get('date')
    if fecha:
        partes.append(f"Fecha: {fecha}")
    if item.get('lat') and item.get('lng'):
        partes.append(f"Coordenadas: {item.get('lat')}, {item.get('lng')}")
    return ' | '.join(partes)


def _normalizar_servicio_externo(item, conductor_id):
    if not isinstance(item, dict):
        return None

    cliente = item.get('cliente') if isinstance(item.get('cliente'), dict) else {}
    cliente_texto = _primer_texto(
        item.get('cliente') if isinstance(item.get('cliente'), str) else '',
        item.get('client'),
    )
    ubicacion = item.get('ubicacion') if isinstance(item.get('ubicacion'), dict) else {}
    ubicacion_texto = item.get('ubicacion') if isinstance(item.get('ubicacion'), str) else ''

    tipo = str(item.get('type') or item.get('tipo') or '')
    servicio_id = _primer_texto(
        item.get('id'),
        item.get('location_id'),
        item.get('ubicacion_id'),
        item.get('servicio_id'),
        item.get('folio'),
        item.get('orden'),
    )
    destino = _primer_texto(
        item.get('destino'),
        item.get('ubicacion_destino'),
        ubicacion_texto,
        item.get('direccion'),
        item.get('address'),
        item.get('full_address'),
        item.get('nombre'),
        item.get('name'),
        item.get('title'),
        item.get('location'),
        ubicacion.get('direccion'),
        ubicacion.get('address'),
        ubicacion.get('nombre'),
        ubicacion.get('name'),
        cliente.get('direccion'),
        cliente.get('address'),
        cliente.get('nombre'),
        cliente.get('name'),
        cliente_texto,
    )

    if not destino:
        return None

    if not servicio_id:
        servicio_id = f"LOC-{hashlib.md5(destino.encode('utf-8')).hexdigest()[:10]}"
    elif tipo:
        servicio_id = f"{tipo}-{servicio_id}"

    lat = _coordenada(item.get('lat') or item.get('latitude') or ubicacion.get('lat'))
    lng = _coordenada(
        item.get('lng')
        or item.get('lon')
        or item.get('long')
        or item.get('longitude')
        or ubicacion.get('lng')
        or ubicacion.get('lon')
    )

    return {
        'id': servicio_id,
        'folio': _primer_texto(item.get('folio'), item.get('orden'), item.get('code'), item.get('codigo')),
        'titulo': _primer_texto(item.get('title'), item.get('motivo'), item.get('tipo_servicio'), item.get('actividad'), _motivo_desde_tipo(tipo)),
        'tipo_label': _tipo_servicio_label(tipo),
        'destino': destino,
        'motivo': _primer_texto(item.get('motivo'), item.get('tipo_servicio'), item.get('actividad'), item.get('title'), _motivo_desde_tipo(tipo)),
        'descripcion': _primer_texto(item.get('descripcion'), item.get('detalle'), item.get('observaciones'), item.get('status_label'), _descripcion_desde_ubicacion(cliente_texto, item)),
        'horario': _primer_texto(item.get('horario'), item.get('hora_programada'), item.get('fecha_programada'), item.get('date')),
        'lat': lat,
        'lng': lng,
        'conductor_id': str(item.get('conductor_id') or conductor_id),
        'origen': 'reporte_servicios',
        'raw': item,
    }


def _servicios_para_conductor(conductor_id, vehiculo):
    """
    Consulta la API externa de servicios para el conductor.
    Si la integración no está habilitada, continúa sin servicios externos.
    """
    if not getattr(settings, 'REPORTE_SERVICIOS_ENABLED', False):
        return []

    try:
        url = _reporte_servicios_endpoint()
        if not url:
            return []

        headers = {'Accept': 'application/json'}
        token = getattr(settings, 'REPORTE_SERVICIOS_TOKEN', '')
        api_key = getattr(settings, 'REPORTE_SERVICIOS_API_KEY', '')
        if token:
            headers['Authorization'] = f"Bearer {token}"
        if api_key:
            headers[str(getattr(settings, 'REPORTE_SERVICIOS_API_KEY_HEADER', 'X-GDS-API-KEY'))] = api_key
        if getattr(settings, 'REPORTE_SERVICIOS_SKIP_NGROK_WARNING', True):
            headers['ngrok-skip-browser-warning'] = 'true'

        resp = http_requests.get(
            url,
            headers=headers,
            params={
                'conductor_id': conductor_id,
                'vehiculo_id': vehiculo.pk,
                'placas': vehiculo.placas,
                'estado': 'pendiente',
            },
            timeout=getattr(settings, 'REPORTE_SERVICIOS_TIMEOUT', 10),
        )
        if resp.ok:
            payload = resp.json()
            if isinstance(payload, dict):
                items = (
                    payload.get('data')
                    or payload.get('locations')
                    or payload.get('ubicaciones')
                    or payload.get('servicios')
                    or payload.get('items')
                    or []
                )
            else:
                items = payload

            if not isinstance(items, list):
                return []

            return [
                servicio
                for servicio in (_normalizar_servicio_externo(item, str(conductor_id)) for item in items)
                if servicio
            ]
    except Exception:
        pass

    return []


def _servicio_por_id(servicio_id, conductor_id, vehiculo):
    """
    Busca un servicio específico por su ID en la lista disponible.
    """
    servicios = _servicios_para_conductor(conductor_id, vehiculo)
    for s in servicios:
        if str(s.get('id')) == str(servicio_id):
            return s
    return None


def _reconocer_desde_base64(imagen_b64):
    """
    Llama al servicio de reconocimiento facial con una imagen en base64.
    Retorna el dict resultado o None si falla / no reconoce.
    Si el reconocimiento está deshabilitado, no confirma ninguna identidad.
    """
    if not getattr(settings, 'FACIAL_RECOGNITION_ENABLED', True):
        return None

    try:
        conductores = (
            Conductor.objects
            .select_related('empresa')
            .filter(activo=True, rostro_activo=True)
            .exclude(rostro_embedding__isnull=True)
        )
        result = recognize_from_base64(imagen_b64, conductores)
        if not result:
            return None
        return {
            'conductor': result['conductor'],
            'confianza': result.get('confianza', 0.0),
        }
    except (FacialRecognitionError, Exception):
        return None


# ---------------------------------------------------------------------------
# Vistas: Index de funciones
# ---------------------------------------------------------------------------

def index(request):
    """
    Equivalente a TabletOperacionController::index().
    Muestra un resumen de vehículos agrupados por función vehicular.
    """
    funciones = []
    vehiculos = list(Vehiculo.objects.only('funcion_vehicular', 'funciones_vehiculares', 'estado'))
    for key, label in _funciones_para_pc(vehiculos).items():
        # Conserva la unión de la función antigua y las múltiples, sin contar dos veces.
        coinciden = [v for v in vehiculos if v.funcion_vehicular == key or (
            isinstance(v.funciones_vehiculares, list) and key in v.funciones_vehiculares
        )]
        total = len(coinciden)
        disponibles = sum(v.estado == 'DISPONIBLE' for v in coinciden)
        en_uso = sum(v.estado == 'EN_USO' for v in coinciden)
        funciones.append({
            'key': key,
            'label': label,
            'total': total,
            'disponibles': disponibles,
            'en_uso': en_uso,
        })

    vehiculos_en_operacion = list(
        OperacionVehicular.objects
        .filter(estado='ABIERTA')
        .select_related('vehiculo')
        .prefetch_related('acompanantes', 'acompanantes_externos')
        .order_by('-hora_salida', '-id')
    )

    return render(request, 'tablet/funciones.html', {
        'funciones': funciones,
        'vehiculos_en_operacion': vehiculos_en_operacion,
    })


# ---------------------------------------------------------------------------
# Vistas: Vehículos por función
# ---------------------------------------------------------------------------

def vehiculos_por_funcion(request, funcion):
    """
    Equivalente a TabletOperacionController::vehiculosPorFuncion().
    Lista los vehículos de una función vehicular concreta.
    """
    funciones_pc = _funciones_para_pc()
    if funcion not in funciones_pc:
        messages.error(request, 'Selecciona una función válida para continuar.')
        return redirect('tablet:vehiculos')

    from django.db.models import Case, When, Value, IntegerField
    vehiculos = (
        Vehiculo.objects
        .filter(models.Q(funciones_vehiculares__contains=[funcion]) | models.Q(funcion_vehicular=funcion))
        .annotate(
            orden_modelo_3d=Case(
                When(modelo_3d__isnull=False, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            ),
            orden_estado=Case(
                When(estado='DISPONIBLE', then=Value(1)),
                When(estado='EN_USO', then=Value(2)),
                When(estado='EN_MANTENIMIENTO', then=Value(3)),
                When(estado='BAJA', then=Value(4)),
                default=Value(5),
                output_field=IntegerField(),
            )
        )
        .order_by('orden_modelo_3d', 'orden_estado', 'placas')
        .prefetch_related(models.Prefetch(
            'operaciones_vehiculares',
            queryset=OperacionVehicular.objects.filter(estado='ABIERTA').order_by('-id'),
            to_attr='_operaciones_abiertas',
        ))
    )

    vehiculos = list(vehiculos)
    resumen = {
        'total': len(vehiculos),
        'disponibles': sum(v.estado == 'DISPONIBLE' for v in vehiculos),
        'en_uso': sum(v.estado == 'EN_USO' for v in vehiculos),
        'no_disponibles': sum(v.estado in ['EN_MANTENIMIENTO', 'NO_DISPONIBLE', 'BAJA'] for v in vehiculos),
    }

    # Pre-calcular propiedades de renderizado para evitar lógica PHP en el template
    for v in vehiculos:
        v.modelo_3d_tablet_activo = v.modelo_3d_tablet or v.modelo_3d
        v.disponible_bool = (v.estado == 'DISPONIBLE')
        if v.estado == 'DISPONIBLE':
            v.estado_label = 'Disponible'
            v.estado_badge_class = 'text-emerald-700 bg-emerald-50'
            v.estado_bar_class = 'bg-emerald-500'
        elif v.estado == 'EN_USO':
            v.estado_label = 'En uso'
            v.estado_badge_class = 'text-emerald-700 bg-emerald-50'
            v.estado_bar_class = 'bg-emerald-500'
        elif v.estado == 'EN_MANTENIMIENTO':
            v.estado_label = 'Mantenimiento'
            v.estado_badge_class = 'text-orange-700 bg-orange-50'
            v.estado_bar_class = 'bg-orange-500'
        else:
            v.estado_label = v.get_estado_display()
            v.estado_badge_class = 'text-red-700 bg-red-50'
            v.estado_bar_class = 'bg-red-500'
            
        parts = []
        if v.marca:
            parts.append(v.marca)
        if v.nombre_vehiculo:
            parts.append(v.nombre_vehiculo)
        elif v.tipo_vehiculo:
            parts.append(v.tipo_vehiculo)
        v.nombre_completo = " ".join(parts) if parts else 'Vehículo'

    puede_gestionar_incidencias = _puede_gestionar_incidencias(request)
    incidencias_mobile = _incidencias_mobile() if puede_gestionar_incidencias else []
    primer_modelo_3d = next((v.modelo_3d_tablet_activo for v in vehiculos if v.modelo_3d_tablet_activo), None)
    media_url = getattr(settings, 'MEDIA_URL', '/media/')

    return render(request, 'tablet/vehiculos.html', {
        'vehiculos': vehiculos,
        'resumen': resumen,
        'funcion': funcion,
        'funcionLabel': funciones_pc[funcion],
        'incidenciasMobile': incidencias_mobile,
        'incidenciasMobileTotal': len(incidencias_mobile),
        'puedeGestionarIncidencias': puede_gestionar_incidencias,
        'primerModelo3dUrl': f'{media_url}{primer_modelo_3d}' if primer_modelo_3d else '',
    })


# ---------------------------------------------------------------------------
# Vistas: Identificación de conductor
# ---------------------------------------------------------------------------

def identificar(request, vehiculo_id):
    """
    Equivalente a TabletOperacionController::identificar().
    Muestra la pantalla de identificacion facial para un vehiculo DISPONIBLE.
    """
    vehiculo = get_object_or_404(Vehiculo, pk=vehiculo_id)

    if vehiculo.estado != 'DISPONIBLE':
        messages.error(request, 'La unidad seleccionada ya no está disponible.')
        return redirect('tablet:vehiculos')

    liveness_nonce = secrets.token_urlsafe(24)
    request.session['facial_liveness'] = {
        'vehiculo_id': vehiculo.pk,
        'nonce': liveness_nonce,
        'created_at': timezone.now().timestamp(),
    }
    request.session.modified = True
    return render(request, 'tablet/identificar.html', {
        'vehiculo': vehiculo,
        'liveness_nonce': liveness_nonce,
    })


@require_POST
def validar_rostro_local(request, vehiculo_id):
    """
    Equivalente a TabletOperacionController::validarRostroLocal().
    Recibe una imagen en base64 y llama al servicio de reconocimiento facial local.
    """
    vehiculo = get_object_or_404(Vehiculo, pk=vehiculo_id)

    if vehiculo.estado != 'DISPONIBLE':
        messages.error(request, 'La unidad seleccionada ya no está disponible.')
        return redirect('tablet:vehiculos')

    rostro_captura = request.POST.get('rostro_captura', '').strip()
    if not rostro_captura:
        messages.error(request, 'La captura del rostro es requerida.')
        return redirect('tablet:identificar', vehiculo_id=vehiculo_id)

    liveness = request.session.get('facial_liveness') or {}
    liveness_nonce = request.POST.get('liveness_nonce', '').strip()
    liveness_completed = request.POST.get('liveness_completed') == '1'
    challenge_age = timezone.now().timestamp() - float(liveness.get('created_at') or 0)
    nonce_valido = bool(
        liveness_nonce
        and liveness.get('nonce')
        and secrets.compare_digest(liveness_nonce, str(liveness.get('nonce')))
    )
    if (
        not liveness_completed
        or not nonce_valido
        or liveness.get('vehiculo_id') != vehiculo.pk
        or challenge_age < 0
        or challenge_age > 180
    ):
        messages.error(request, 'Completa la prueba de vida frente a la cámara. No se aceptan fotografías estáticas.')
        return redirect('tablet:identificar', vehiculo_id=vehiculo_id)

    request.session.pop('facial_liveness', None)
    request.session.modified = True

    resultado = _reconocer_desde_base64(rostro_captura)

    if not resultado:
        messages.error(
            request,
            'No se pudo reconocer al conductor. Intenta de nuevo o solicita apoyo administrativo.',
        )
        return redirect('tablet:identificar', vehiculo_id=vehiculo_id)

    conductor_obj = resultado['conductor']

    if not conductor_obj.rostro_activo:
        messages.error(request, 'Este conductor no tiene rostro de referencia registrado.')
        return redirect('tablet:identificar', vehiculo_id=vehiculo_id)

    conductor = {
        'id': str(conductor_obj.pk),
        'nombre': conductor_obj.nombre,
        'empresa_id': str(conductor_obj.empresa_id) if conductor_obj.empresa_id else None,
        'empresa': conductor_obj.empresa.nombre if conductor_obj.empresa_id else None,
        'confianza_facial': resultado['confianza'],
    }

    request.session['tablet_operacion'] = {
        'vehiculo_id': vehiculo.pk,
        'conductor': conductor,
    }

    return redirect('tablet:identidad_confirmada', vehiculo_id=vehiculo_id)


def identidad_confirmada(request, vehiculo_id):
    """
    Equivalente a TabletOperacionController::identidadConfirmada().
    Muestra la pantalla de confirmación de identidad del conductor reconocido.
    """
    vehiculo = get_object_or_404(Vehiculo, pk=vehiculo_id)
    flujo = request.session.get('tablet_operacion')

    if not flujo or int(flujo.get('vehiculo_id', 0)) != vehiculo.pk:
        return redirect('tablet:identificar', vehiculo_id=vehiculo_id)

    return render(request, 'tablet/identidad_confirmada.html', {
        'vehiculo': vehiculo,
        'conductor': flujo['conductor'],
    })


# ---------------------------------------------------------------------------
# Vistas: Selección de movimiento
# ---------------------------------------------------------------------------

def movimiento(request, vehiculo_id):
    """
    Equivalente a TabletOperacionController::movimiento().
    Muestra la pantalla para escoger el tipo de movimiento (servicio externo o manual).
    """
    vehiculo = get_object_or_404(Vehiculo, pk=vehiculo_id)
    flujo = _flujo_valido(request, vehiculo)

    if not flujo:
        return redirect('tablet:identificar', vehiculo_id=vehiculo_id)

    servicios_externos = _servicios_para_conductor(
        flujo['conductor']['id'], vehiculo
    )

    return render(request, 'tablet/movimiento.html', {
        'vehiculo': vehiculo,
        'conductor': flujo['conductor'],
        'serviciosExternos': servicios_externos,
        'motivos_manuales': MOTIVOS_MANUALES,
        'destinos_guardados': destinos_para_mapa(),
        'puede_guardar_destinos': puede_guardar_destinos(request.user),
    })


@require_POST
def seleccionar_servicio(request, vehiculo_id):
    """
    Equivalente a TabletOperacionController::seleccionarServicio().
    Guarda el servicio externo elegido en la sesión y redirige al resumen.
    """
    vehiculo = get_object_or_404(Vehiculo, pk=vehiculo_id)
    flujo = _flujo_valido(request, vehiculo)

    if not flujo:
        return redirect('tablet:identificar', vehiculo_id=vehiculo_id)

    servicio_id = request.POST.get('servicio_id', '').strip()
    if not servicio_id:
        messages.error(request, 'Debes seleccionar un servicio.')
        return redirect('tablet:movimiento', vehiculo_id=vehiculo_id)

    servicio = _servicio_por_id(servicio_id, flujo['conductor']['id'], vehiculo)

    if not servicio:
        messages.error(request, 'El servicio seleccionado ya no está disponible.')
        return redirect('tablet:movimiento', vehiculo_id=vehiculo_id)

    flujo['movimiento'] = {
        'tipo': 'SERVICIO_EXTERNO',
        'motivo': servicio['motivo'],
        'destino': servicio['destino'],
        'descripcion': servicio.get('descripcion'),
        'servicio': servicio,
    }
    request.session['tablet_operacion'] = flujo

    return redirect('tablet:resumen', vehiculo_id=vehiculo_id)


@require_POST
def guardar_movimiento_manual(request, vehiculo_id):
    """
    Equivalente a TabletOperacionController::guardarMovimientoManual().
    Valida y guarda un movimiento manual en la sesión.
    """
    vehiculo = get_object_or_404(Vehiculo, pk=vehiculo_id)
    flujo = _flujo_valido(request, vehiculo)

    if not flujo:
        return redirect('tablet:identificar', vehiculo_id=vehiculo_id)

    motivo = request.POST.get('motivo', '').strip()
    destino = request.POST.get('destino', '').strip()
    descripcion = request.POST.get('descripcion', '').strip()
    servicio_id = request.POST.get('servicio_id', '').strip()

    motivos_validos = list(MOTIVOS_MANUALES.keys())
    errores = {}

    if motivo not in motivos_validos:
        errores['motivo'] = 'Selecciona un motivo válido.'
    if not destino or len(destino) > 255:
        errores['destino'] = 'El destino es requerido (máx. 255 caracteres).'
    if motivo == 'OTRO' and not descripcion:
        errores['descripcion'] = 'Describe el motivo cuando seleccionas Otro.'

    if errores:
        for campo, msg in errores.items():
            messages.error(request, msg)
        return redirect('tablet:movimiento', vehiculo_id=vehiculo_id)

    servicio = None
    if servicio_id:
        servicio = _servicio_por_id(servicio_id, flujo['conductor']['id'], vehiculo)

    flujo['movimiento'] = {
        'tipo': 'SERVICIO_EXTERNO' if servicio else 'MANUAL',
        'motivo': servicio['motivo'] if servicio else MOTIVOS_MANUALES[motivo],
        'destino': destino,
        'descripcion': descripcion or (servicio.get('descripcion') if servicio else None),
        'servicio': servicio,
    }
    request.session['tablet_operacion'] = flujo

    return redirect('tablet:resumen', vehiculo_id=vehiculo_id)


# ---------------------------------------------------------------------------
# Vistas: Resumen y checklist de salida
# ---------------------------------------------------------------------------

def _ids_conductores_en_operacion():
    """IDs de conductores que ya están en un viaje abierto (como principal o acompañante)."""
    ops_abiertas = OperacionVehicular.objects.filter(estado='ABIERTA')
    ocupados = {
        int(cid) for cid in ops_abiertas.values_list('conductor_externo_id', flat=True)
        if str(cid or '').isdigit()
    }
    ocupados.update(
        ops_abiertas.filter(acompanantes__isnull=False)
        .values_list('acompanantes__id', flat=True)
    )
    return ocupados


def _ids_acompanantes_externos_en_operacion():
    """IDs de acompañantes externos que ya están en un viaje abierto."""
    return set(
        OperacionVehicular.objects
        .filter(estado='ABIERTA', acompanantes_externos__isnull=False)
        .values_list('acompanantes_externos__id', flat=True)
    )


def resumen(request, vehiculo_id):
    """
    Equivalente a TabletOperacionController::resumen().
    Muestra el resumen del movimiento antes de proceder al checklist/salida.
    """
    vehiculo = get_object_or_404(Vehiculo, pk=vehiculo_id)
    flujo = _flujo_valido(request, vehiculo)

    if not flujo or not flujo.get('movimiento'):
        return redirect('tablet:movimiento', vehiculo_id=vehiculo_id)

    conductores_ocupados = _ids_conductores_en_operacion()
    conductores_acompanantes = (
        Conductor.objects
        .filter(activo=True)
        .exclude(pk__in=conductores_ocupados)
        .select_related('empresa')
        .order_by('nombre')
    )
    conductor_principal_id = str(flujo['conductor'].get('id') or '')
    if conductor_principal_id.isdigit():
        conductores_acompanantes = conductores_acompanantes.exclude(pk=int(conductor_principal_id))
    acompanantes_externos = (
        AcompananteExterno.objects
        .filter(activo=True)
        .exclude(pk__in=_ids_acompanantes_externos_en_operacion())
        .order_by('nombre', 'id')
    )

    return render(request, 'tablet/resumen.html', {
        'vehiculo': vehiculo,
        'conductor': flujo['conductor'],
        'movimiento': flujo['movimiento'],
        'tags': TagVehicular.objects.order_by('id'),
        'tarjetas_gasolina': TarjetaGasolina.objects.order_by('id'),
        'conductores_acompanantes': conductores_acompanantes,
        'acompanantes_externos': acompanantes_externos,
    })


def cambiar_vehiculo(request):
    """Permite sustituir la unidad sin repetir identidad ni datos del viaje."""
    flujo = request.session.get('tablet_operacion') or {}
    if not flujo.get('conductor') or not flujo.get('movimiento'):
        messages.error(request, 'Primero identifica al conductor y registra el destino del viaje.')
        return redirect('tablet:vehiculos')

    vehiculo_actual_id = int(flujo.get('vehiculo_id') or 0)
    vehiculos = list(
        Vehiculo.objects
        .order_by('placas')
        .prefetch_related(models.Prefetch(
            'operaciones_vehiculares',
            queryset=OperacionVehicular.objects.filter(estado='ABIERTA').order_by('-id'),
            to_attr='_operaciones_abiertas',
        ))
    )

    for vehiculo in vehiculos:
        vehiculo.es_actual = vehiculo.pk == vehiculo_actual_id
        vehiculo.disponible_para_cambio = (
            vehiculo.estado == 'DISPONIBLE' and not vehiculo._operaciones_abiertas
        )
        if vehiculo.es_actual:
            vehiculo.estado_cambio_label = 'Vehículo actual'
        elif vehiculo.disponible_para_cambio:
            vehiculo.estado_cambio_label = 'Disponible'
        elif vehiculo.estado == 'EN_USO' or vehiculo._operaciones_abiertas:
            vehiculo.estado_cambio_label = 'En uso'
        elif vehiculo.estado == 'EN_MANTENIMIENTO':
            vehiculo.estado_cambio_label = 'Mantenimiento'
        else:
            vehiculo.estado_cambio_label = 'No disponible'

    return render(request, 'tablet/cambiar_vehiculo.html', {
        'vehiculos': vehiculos,
        'vehiculo_actual_id': vehiculo_actual_id,
        'conductor': flujo['conductor'],
        'movimiento': flujo['movimiento'],
    })


@require_POST
def seleccionar_cambio_vehiculo(request, vehiculo_id):
    """Cambia únicamente la unidad conservando conductor, rostro y movimiento."""
    flujo = request.session.get('tablet_operacion') or {}
    if not flujo.get('conductor') or not flujo.get('movimiento'):
        messages.error(request, 'La operación ya no está activa. Inicia nuevamente.')
        return redirect('tablet:vehiculos')

    vehiculo = get_object_or_404(Vehiculo, pk=vehiculo_id)
    ocupada = (
        vehiculo.estado != 'DISPONIBLE'
        or vehiculo.operaciones_vehiculares.filter(estado='ABIERTA').exists()
    )
    if ocupada:
        messages.error(request, 'Ese vehículo ya no está disponible. Selecciona otro.')
        return redirect('tablet:cambiar_vehiculo')

    flujo['vehiculo_id'] = vehiculo.pk
    request.session['tablet_operacion'] = flujo
    request.session.modified = True
    messages.success(request, f'Vehículo cambiado a {vehiculo.placas}.')
    return redirect('tablet:resumen', vehiculo_id=vehiculo.pk)


def checklist_salida(request, vehiculo_id):
    """
    Equivalente a TabletOperacionController::checklist().
    Muestra el formulario de checklist de salida.
    """
    vehiculo = get_object_or_404(Vehiculo, pk=vehiculo_id)
    flujo = _flujo_valido(request, vehiculo)

    if not flujo or not flujo.get('movimiento'):
        return redirect('tablet:movimiento', vehiculo_id=vehiculo_id)

    if vehiculo.estado != 'DISPONIBLE' or vehiculo.operaciones_vehiculares.filter(estado='ABIERTA').exists():
        messages.error(request, 'La unidad ya no está disponible. Selecciona otro vehículo.')
        return redirect('tablet:vehiculos')

    checklist = (
        Checklist.objects
        .filter(tipo='SALIDA', activo=True)
        .order_by('-version')
        .first()
    )

    if not checklist:
        messages.error(request, 'No existe un checklist de salida activo.')
        return redirect('tablet:resumen', vehiculo_id=vehiculo_id)

    combustible_actual = max(0, min(100, int(vehiculo.combustible_actual or 0)))
    niveles_salida = sorted({0, 25, 50, 75, 100, combustible_actual})

    return render(request, 'tablet/checklist.html', {
        'vehiculo': vehiculo,
        'conductor': flujo['conductor'],
        'movimiento': flujo['movimiento'],
        'checklist': checklist,
        'niveles': niveles_salida,
        'combustible_preseleccionado': combustible_actual,
    })


# ---------------------------------------------------------------------------
# Vistas: Finalizar uso (sin checklist) y Registrar salida (con checklist)
# ---------------------------------------------------------------------------

@require_POST
def finalizar_uso(request, vehiculo_id):
    """
    Equivalente a TabletOperacionController::finalizarUso().
    Registra la salida sin checklist detallado (solo datos básicos).
    """
    vehiculo = get_object_or_404(Vehiculo, pk=vehiculo_id)
    flujo = _flujo_valido(request, vehiculo)

    if not flujo or not flujo.get('movimiento'):
        return redirect('tablet:movimiento', vehiculo_id=vehiculo_id)

    from django.db import transaction

    try:
        with transaction.atomic():
            unidad = Vehiculo.objects.select_for_update().get(pk=vehiculo.pk)

            ocupada = (
                unidad.estado != 'DISPONIBLE'
                or unidad.operaciones_vehiculares.filter(estado='ABIERTA').exists()
            )
            if ocupada:
                messages.error(
                    request,
                    'Otro conductor tomó esta unidad antes de confirmar. Selecciona otro vehículo.',
                )
                return redirect('tablet:vehiculos')

            tag = None
            tag_id = request.POST.get('tag_id', '').strip()
            if tag_id:
                if not tag_id.isdigit():
                    messages.error(request, 'Selecciona un TAG válido.')
                    return redirect('tablet:resumen', vehiculo_id=vehiculo_id)
                tag = TagVehicular.objects.select_for_update().filter(pk=int(tag_id)).first()
                if not tag or tag.estado != 'DISPONIBLE':
                    messages.error(request, 'Ese TAG ya está en uso. Selecciona otro o continúa sin TAG.')
                    return redirect('tablet:resumen', vehiculo_id=vehiculo_id)

            tarjeta_gasolina = None
            tarjeta_gasolina_id = request.POST.get('tarjeta_gasolina_id', '').strip()
            if tarjeta_gasolina_id:
                if not tarjeta_gasolina_id.isdigit():
                    messages.error(request, 'Selecciona una tarjeta de gasolina válida.')
                    return redirect('tablet:resumen', vehiculo_id=vehiculo_id)
                tarjeta_gasolina = TarjetaGasolina.objects.select_for_update().filter(pk=int(tarjeta_gasolina_id)).first()
                if not tarjeta_gasolina or tarjeta_gasolina.estado != 'DISPONIBLE':
                    messages.error(request, 'Esa tarjeta de gasolina ya está en uso. Selecciona otra o continúa sin tarjeta.')
                    return redirect('tablet:resumen', vehiculo_id=vehiculo_id)

            conductor = flujo['conductor']
            movimiento = flujo['movimiento']
            servicio = movimiento.get('servicio')
            acompanante_ids = request.POST.getlist('acompanantes')
            acompanantes = (
                Conductor.objects
                .filter(pk__in=acompanante_ids, activo=True)
                .exclude(pk__in=_ids_conductores_en_operacion())
            )
            if str(conductor.get('id') or '').isdigit():
                acompanantes = acompanantes.exclude(pk=int(conductor['id']))

            operacion = OperacionVehicular.objects.create(
                vehiculo=unidad,
                tag=tag,
                tarjeta_gasolina=tarjeta_gasolina,
                tipo_movimiento=movimiento['tipo'],
                estado='ABIERTA',
                conductor_externo_id=conductor['id'],
                conductor_numero=conductor.get('numero'),
                conductor_nombre=conductor['nombre'],
                empresa_externa_id=conductor.get('empresa_id'),
                empresa_nombre=conductor.get('empresa'),
                conductor_snapshot=conductor,
                servicio_externo_id=servicio['id'] if servicio else None,
                servicio_folio=servicio['folio'] if servicio else None,
                servicio_snapshot=servicio,
                motivo=movimiento['motivo'],
                destino=movimiento['destino'],
                descripcion=movimiento.get('descripcion'),
                hora_salida=timezone.now(),
                mobile_checklist_token=_generar_token_checklist(),
                mobile_checklist_code=_generar_codigo_checklist(),
                mobile_checklist_expires_at=None,
            )
            acompanantes_externos_ids = request.POST.getlist('acompanantes_externos')
            acompanantes_externos = (
                AcompananteExterno.objects
                .filter(pk__in=acompanantes_externos_ids, activo=True)
                .exclude(pk__in=_ids_acompanantes_externos_en_operacion())
            )
            operacion.acompanantes.set(acompanantes)
            operacion.acompanantes_externos.set(acompanantes_externos)

            unidad.estado = 'EN_USO'
            unidad.save(update_fields=['estado'])
            if tag:
                tag.estado = 'EN_USO'
                tag.save(update_fields=['estado'])
            if tarjeta_gasolina:
                tarjeta_gasolina.estado = 'EN_USO'
                tarjeta_gasolina.save(update_fields=['estado'])

    except Exception as e:
        messages.error(request, f'Error al registrar la salida: {e}')
        return redirect('tablet:vehiculos')

    request.session['tablet_salida_cancelable'] = operacion.pk
    del request.session['tablet_operacion']

    return redirect('tablet:confirmacion', operacion_id=operacion.pk)


@require_POST
def registrar_salida(request, vehiculo_id):
    """
    Equivalente a TabletOperacionController::registrarSalida().
    Valida y guarda la salida con checklist completo, kilometraje, combustible y fotos.
    """
    vehiculo = get_object_or_404(Vehiculo, pk=vehiculo_id)
    flujo = _flujo_valido(request, vehiculo)

    if not flujo or not flujo.get('movimiento'):
        return redirect('tablet:movimiento', vehiculo_id=vehiculo_id)

    checklist = (
        Checklist.objects
        .filter(tipo='SALIDA', activo=True)
        .order_by('-version')
        .first()
    )
    if not checklist:
        messages.error(request, 'No existe un checklist de salida activo.')
        return redirect('tablet:checklist', vehiculo_id=vehiculo_id)

    # --- Validaciones básicas ---
    errores = {}

    km_inicial_raw = request.POST.get('km_inicial', '').strip()
    combustible_inicial_raw = request.POST.get('combustible_inicial', '').strip()
    reporta_danio_raw = request.POST.get('reporta_danio', '0').strip()
    descripcion_danio = request.POST.get('descripcion_danio', '').strip()
    observaciones_salida = request.POST.get('observaciones_salida', '').strip()

    if not km_inicial_raw.isdigit():
        errores['km_inicial'] = 'El kilometraje inicial es requerido.'
    else:
        km_inicial = int(km_inicial_raw)
        if km_inicial < (vehiculo.kilometraje_actual or 0):
            errores['km_inicial'] = (
                f'El kilometraje no puede ser menor al último registrado '
                f'({vehiculo.kilometraje_actual:,} km).'
            )

    try:
        combustible_inicial = int(combustible_inicial_raw)
    except (TypeError, ValueError):
        combustible_inicial = None
    if combustible_inicial is None or not 0 <= combustible_inicial <= 100:
        errores['combustible_inicial'] = 'Selecciona un nivel de combustible válido.'

    reporta_danio = reporta_danio_raw in ('1', 'true', 'on', 'yes')

    if reporta_danio and not descripcion_danio:
        errores['descripcion_danio'] = 'Describe el daño encontrado.'

    fotos = request.FILES.getlist('fotos')
    if reporta_danio and not fotos:
        errores['fotos'] = 'Toma al menos una fotografía del daño reportado.'
    if len(fotos) > 8:
        errores['fotos'] = 'Puedes adjuntar un máximo de 8 fotografías.'

    # Validar items del checklist
    checklist_respuestas = {}
    for item in (checklist.items_json or []):
        key = str(item.get('key', '')).strip()
        if not key:
            continue
        val = request.POST.get(f'checklist[{key}]') or request.POST.get(f'checklist.{key}')
        if item.get('tipo', 'boolean') == 'text':
            checklist_respuestas[key] = val or ''
        else:
            if val is None:
                errores[f'checklist.{key}'] = 'Responde todos los puntos del checklist.'
            else:
                checklist_respuestas[key] = val in ('1', 'true', 'on', 'yes')

    if errores:
        for msg in errores.values():
            messages.error(request, msg)
        return redirect('tablet:checklist', vehiculo_id=vehiculo_id)

    from django.db import transaction

    stored_paths = []
    try:
        with transaction.atomic():
            unidad = Vehiculo.objects.select_for_update().get(pk=vehiculo.pk)

            ocupada = (
                unidad.estado != 'DISPONIBLE'
                or unidad.operaciones_vehiculares.filter(estado='ABIERTA').exists()
            )
            if ocupada:
                messages.error(
                    request,
                    'Otro conductor tomó esta unidad antes de confirmar. Selecciona otro vehículo.',
                )
                return redirect('tablet:vehiculos')

            if km_inicial < (unidad.kilometraje_actual or 0):
                messages.error(
                    request,
                    'El kilometraje cambió mientras realizabas el checklist. Actualiza el dato e intenta de nuevo.',
                )
                return redirect('tablet:checklist', vehiculo_id=vehiculo_id)

            tag = None
            tag_id = request.POST.get('tag_id', '').strip()
            if tag_id:
                if not tag_id.isdigit():
                    messages.error(request, 'Selecciona un TAG válido.')
                    return redirect('tablet:checklist', vehiculo_id=vehiculo_id)
                tag = TagVehicular.objects.select_for_update().filter(pk=int(tag_id)).first()
                if not tag or tag.estado != 'DISPONIBLE':
                    messages.error(request, 'Ese TAG ya está en uso. Selecciona otro o continúa sin TAG.')
                    return redirect('tablet:checklist', vehiculo_id=vehiculo_id)

            tarjeta_gasolina = None
            tarjeta_gasolina_id = request.POST.get('tarjeta_gasolina_id', '').strip()
            if tarjeta_gasolina_id:
                if not tarjeta_gasolina_id.isdigit():
                    messages.error(request, 'Selecciona una tarjeta de gasolina válida.')
                    return redirect('tablet:checklist', vehiculo_id=vehiculo_id)
                tarjeta_gasolina = TarjetaGasolina.objects.select_for_update().filter(pk=int(tarjeta_gasolina_id)).first()
                if not tarjeta_gasolina or tarjeta_gasolina.estado != 'DISPONIBLE':
                    messages.error(request, 'Esa tarjeta de gasolina ya está en uso. Selecciona otra o continúa sin tarjeta.')
                    return redirect('tablet:checklist', vehiculo_id=vehiculo_id)

            conductor = flujo['conductor']
            movimiento = flujo['movimiento']
            servicio = movimiento.get('servicio')
            acompanante_ids = request.POST.getlist('acompanantes')
            acompanantes = (
                Conductor.objects
                .filter(pk__in=acompanante_ids, activo=True)
                .exclude(pk__in=_ids_conductores_en_operacion())
            )
            if str(conductor.get('id') or '').isdigit():
                acompanantes = acompanantes.exclude(pk=int(conductor['id']))

            operacion = OperacionVehicular.objects.create(
                vehiculo=unidad,
                tag=tag,
                tarjeta_gasolina=tarjeta_gasolina,
                tag_llevado=bool(tag),
                tarjeta_gasolina_llevada=bool(tarjeta_gasolina),
                tipo_movimiento=movimiento['tipo'],
                estado='ABIERTA',
                conductor_externo_id=conductor['id'],
                conductor_numero=conductor.get('numero'),
                conductor_nombre=conductor['nombre'],
                empresa_externa_id=conductor.get('empresa_id'),
                empresa_nombre=conductor.get('empresa'),
                conductor_snapshot=conductor,
                servicio_externo_id=servicio['id'] if servicio else None,
                servicio_folio=servicio['folio'] if servicio else None,
                servicio_snapshot=servicio,
                motivo=movimiento['motivo'],
                destino=movimiento['destino'],
                descripcion=movimiento.get('descripcion'),
                hora_salida=timezone.now(),
                km_inicial=km_inicial,
                combustible_inicial=combustible_inicial,
                checklist_salida=checklist,
                checklist_salida_respuestas=checklist_respuestas,
                observaciones_salida=observaciones_salida or None,
            )
            acompanantes_externos_ids = request.POST.getlist('acompanantes_externos')
            acompanantes_externos = (
                AcompananteExterno.objects
                .filter(pk__in=acompanantes_externos_ids, activo=True)
                .exclude(pk__in=_ids_acompanantes_externos_en_operacion())
            )
            operacion.acompanantes.set(acompanantes)
            operacion.acompanantes_externos.set(acompanantes_externos)

            # Guardar fotos
            import os
            from django.conf import settings as django_settings
            for foto in fotos:
                ext = os.path.splitext(foto.name)[1].lower()
                filename = f"{secrets.token_hex(16)}{ext}"
                rel_path = f"operaciones/{operacion.pk}/salida/{filename}"
                abs_path = os.path.join(django_settings.MEDIA_ROOT, rel_path)
                os.makedirs(os.path.dirname(abs_path), exist_ok=True)
                with open(abs_path, 'wb+') as f:
                    for chunk in foto.chunks():
                        f.write(chunk)
                stored_paths.append(abs_path)

                OperacionEvidencia.objects.create(
                    operacion_vehicular=operacion,
                    etapa='SALIDA',
                    tipo='DANIO' if reporta_danio else 'GENERAL',
                    storage='PUBLIC',
                    path=rel_path,
                    mime=foto.content_type,
                    size_bytes=foto.size,
                    descripcion=descripcion_danio if reporta_danio else None,
                    capturada_en=timezone.now(),
                )

            unidad.estado = 'EN_USO'
            unidad.kilometraje_actual = max(unidad.kilometraje_actual or 0, km_inicial)
            unidad.combustible_actual = combustible_inicial
            unidad.save(update_fields=['estado', 'kilometraje_actual', 'combustible_actual'])
            if tag:
                tag.estado = 'EN_USO'
                tag.save(update_fields=['estado'])
            if tarjeta_gasolina:
                tarjeta_gasolina.estado = 'EN_USO'
                tarjeta_gasolina.save(update_fields=['estado'])
            transaction.on_commit(
                lambda operation_id=operacion.pk: queue_resource_checkout_alert(operation_id),
                robust=True,
            )

    except Exception as e:
        # Limpiar archivos guardados en caso de error
        import os
        for path in stored_paths:
            try:
                os.remove(path)
            except OSError:
                pass
        messages.error(request, f'Error al registrar la salida: {e}')
        return redirect('tablet:checklist', vehiculo_id=vehiculo_id)

    request.session['tablet_salida_cancelable'] = operacion.pk
    del request.session['tablet_operacion']

    return redirect('tablet:confirmacion', operacion_id=operacion.pk)


# ---------------------------------------------------------------------------
# Vistas: Confirmación de salida
# ---------------------------------------------------------------------------

def confirmacion(request, operacion_id):
    """
    Equivalente a TabletOperacionController::confirmacion().
    Muestra la pantalla de confirmación exitosa después de registrar la salida.
    """
    operacion = get_object_or_404(
        OperacionVehicular.objects.select_related('vehiculo').prefetch_related('evidencias'),
        pk=operacion_id,
    )
    if operacion.estado != 'ABIERTA':
        return redirect('tablet:vehiculos')
    mobile_checklist_url = request.build_absolute_uri(
        reverse('mobile:checklist', kwargs={'token': operacion.mobile_checklist_token})
    )
    return render(request, 'tablet/confirmacion.html', {
        'operacion': operacion,
        'mobile_checklist_url': mobile_checklist_url,
        'puede_cancelar_salida': (request.session.get('tablet_salida_cancelable') == operacion.pk
                                  and not operacion.mobile_checklist_completed_at
                                  and not operacion.checklist_salida_id),
    })


# ---------------------------------------------------------------------------
# Vistas: Regreso / Entrada
# ---------------------------------------------------------------------------

def regreso(request, operacion_id):
    """
    Equivalente a TabletOperacionController::regreso().
    Muestra el formulario de checklist de regreso para una operación abierta.
    """
    operacion = get_object_or_404(
        OperacionVehicular.objects.select_related('vehiculo').prefetch_related('evidencias'),
        pk=operacion_id,
    )

    if operacion.estado != 'ABIERTA' or not operacion.vehiculo_id:
        messages.error(request, 'Esta salida ya no está disponible para registrar entrada.')
        return redirect('tablet:vehiculos')

    messages.info(request, 'La entrada se registra desde Mobile con el mismo codigo usado por el conductor.')
    return redirect('tablet:vehiculos')


@require_POST
def registrar_entrada(request, operacion_id):
    """
    Equivalente a TabletOperacionController::registrarEntrada().
    Cierra la operación abierta registrando el regreso con checklist, km final, combustible y fotos.
    """
    if not request.user.is_authenticated:
        return redirect('login')
    operacion = get_object_or_404(
        request.user.viajes_como_conductor().select_related('vehiculo'),
        pk=operacion_id,
    )

    if operacion.estado != 'ABIERTA' or not operacion.vehiculo_id:
        messages.error(request, 'Esta salida ya fue cerrada o cancelada.')
        return redirect('tablet:vehiculos')

    checklist = (
        Checklist.objects
        .filter(tipo='REGRESO', activo=True)
        .order_by('-version')
        .first()
    )
    if not checklist:
        messages.error(request, 'No existe un checklist de regreso activo.')
        return redirect('tablet:regreso', operacion_id=operacion_id)

    km_inicial_minimo = max(0, operacion.km_inicial or 0)

    # --- Validaciones básicas ---
    errores = {}

    km_final_raw = request.POST.get('km_final', '').strip()
    combustible_final_raw = request.POST.get('combustible_final', '').strip()
    reporta_danio_regreso_raw = request.POST.get('reporta_danio_regreso', '0').strip()
    descripcion_danio_regreso = request.POST.get('descripcion_danio_regreso', '').strip()
    observaciones_regreso = request.POST.get('observaciones_regreso', '').strip()
    tag_devuelto_raw = request.POST.get('tag_devuelto', '').strip()
    tarjeta_gasolina_devuelta_raw = request.POST.get('tarjeta_gasolina_devuelta', '').strip()

    if operacion.tag_id and tag_devuelto_raw not in ('1', '0'):
        errores['tag_devuelto'] = 'Indica si el TAG fue devuelto.'
    if operacion.tarjeta_gasolina_id and operacion.tarjeta_gasolina_llevada is not False and tarjeta_gasolina_devuelta_raw not in ('1', '0'):
        errores['tarjeta_gasolina_devuelta'] = 'Indica si la tarjeta de gasolina fue devuelta.'

    if not km_final_raw.isdigit():
        errores['km_final'] = 'El kilometraje final es requerido.'
    else:
        km_final = int(km_final_raw)
        if km_final < km_inicial_minimo:
            errores['km_final'] = 'El kilometraje final no puede ser menor al kilometraje de salida.'

    if combustible_final_raw not in ('0', '25', '50', '75', '100'):
        errores['combustible_final'] = 'Selecciona un nivel de combustible válido.'
    else:
        combustible_final = int(combustible_final_raw)

    reporta_danio_regreso = reporta_danio_regreso_raw in ('1', 'true', 'on', 'yes')

    if reporta_danio_regreso and not descripcion_danio_regreso:
        errores['descripcion_danio_regreso'] = 'Describe el daño encontrado al regreso.'

    fotos = request.FILES.getlist('fotos')
    if reporta_danio_regreso and not fotos:
        errores['fotos'] = 'Toma al menos una fotografía del daño reportado.'
    if len(fotos) > 8:
        errores['fotos'] = 'Puedes adjuntar un máximo de 8 fotografías.'

    # Validar items del checklist
    checklist_respuestas = {}
    for item in (checklist.items_json or []):
        key = str(item.get('key', '')).strip()
        if not key:
            continue
        val = request.POST.get(f'checklist[{key}]') or request.POST.get(f'checklist.{key}')
        if item.get('tipo', 'boolean') == 'text':
            checklist_respuestas[key] = val or ''
        else:
            if val is None:
                errores[f'checklist.{key}'] = 'Responde todos los puntos del checklist de regreso.'
            else:
                checklist_respuestas[key] = val in ('1', 'true', 'on', 'yes')

    if errores:
        for msg in errores.values():
            messages.error(request, msg)
        return redirect('tablet:regreso', operacion_id=operacion_id)

    from django.db import transaction

    stored_paths = []
    try:
        with transaction.atomic():
            op_bloqueada = OperacionVehicular.objects.select_for_update().select_related('vehiculo').get(pk=operacion.pk)

            if op_bloqueada.estado != 'ABIERTA':
                messages.error(request, 'Esta salida ya fue cerrada por otro proceso.')
                return redirect('tablet:vehiculos')

            vehiculo = Vehiculo.objects.select_for_update().get(pk=op_bloqueada.vehiculo_id)

            if km_final < (op_bloqueada.km_inicial or 0):
                messages.error(request, 'El kilometraje final no puede ser menor al kilometraje de salida.')
                return redirect('tablet:regreso', operacion_id=operacion_id)

            op_bloqueada.estado = 'CERRADA'
            op_bloqueada.hora_entrada = timezone.now()
            op_bloqueada.km_final = km_final
            op_bloqueada.combustible_final = combustible_final
            op_bloqueada.checklist_regreso = checklist
            op_bloqueada.checklist_regreso_respuestas = checklist_respuestas
            op_bloqueada.observaciones_regreso = observaciones_regreso or None
            if op_bloqueada.tag_id:
                op_bloqueada.tag_devuelto = tag_devuelto_raw == '1'
                op_bloqueada.tag_devuelto_en = timezone.now() if op_bloqueada.tag_devuelto else None
            if op_bloqueada.tarjeta_gasolina_id and op_bloqueada.tarjeta_gasolina_llevada is not False:
                op_bloqueada.tarjeta_gasolina_devuelta = tarjeta_gasolina_devuelta_raw == '1'
                op_bloqueada.tarjeta_gasolina_devuelta_en = timezone.now() if op_bloqueada.tarjeta_gasolina_devuelta else None
            op_bloqueada.save()

            if op_bloqueada.tag_id and op_bloqueada.tag_devuelto:
                tag = TagVehicular.objects.select_for_update().get(pk=op_bloqueada.tag_id)
                tag.estado = 'DISPONIBLE'
                tag.save(update_fields=['estado'])
            if op_bloqueada.tarjeta_gasolina_id and op_bloqueada.tarjeta_gasolina_llevada is not False and op_bloqueada.tarjeta_gasolina_devuelta:
                tarjeta = TarjetaGasolina.objects.select_for_update().get(pk=op_bloqueada.tarjeta_gasolina_id)
                tarjeta.estado = 'DISPONIBLE'
                tarjeta.save(update_fields=['estado'])

            # Guardar fotos de regreso
            import os
            from django.conf import settings as django_settings
            for foto in fotos:
                ext = os.path.splitext(foto.name)[1].lower()
                filename = f"{secrets.token_hex(16)}{ext}"
                rel_path = f"operaciones/{op_bloqueada.pk}/regreso/{filename}"
                abs_path = os.path.join(django_settings.MEDIA_ROOT, rel_path)
                os.makedirs(os.path.dirname(abs_path), exist_ok=True)
                with open(abs_path, 'wb+') as f:
                    for chunk in foto.chunks():
                        f.write(chunk)
                stored_paths.append(abs_path)

                OperacionEvidencia.objects.create(
                    operacion_vehicular=op_bloqueada,
                    etapa='REGRESO',
                    tipo='DANIO' if reporta_danio_regreso else 'GENERAL',
                    storage='PUBLIC',
                    path=rel_path,
                    mime=foto.content_type,
                    size_bytes=foto.size,
                    descripcion=descripcion_danio_regreso if reporta_danio_regreso else None,
                    capturada_en=timezone.now(),
                )

            if vehiculo.estado != 'NO_DISPONIBLE':
                vehiculo.estado = 'DISPONIBLE'
            vehiculo.kilometraje_actual = max(vehiculo.kilometraje_actual or 0, km_final)
            vehiculo.combustible_actual = combustible_final
            vehiculo.save(update_fields=['estado', 'kilometraje_actual', 'combustible_actual'])

    except Exception as e:
        import os
        for path in stored_paths:
            try:
                os.remove(path)
            except OSError:
                pass
        messages.error(request, f'Error al registrar la entrada: {e}')
        return redirect('tablet:regreso', operacion_id=operacion_id)

    return redirect('tablet:entrada_confirmacion', operacion_id=operacion.pk)


def entrada_confirmacion(request, operacion_id):
    """
    Equivalente a TabletOperacionController::entradaConfirmacion().
    Muestra la confirmación exitosa de la entrada/regreso.
    """
    operacion = get_object_or_404(
        OperacionVehicular.objects.select_related('vehiculo').prefetch_related('evidencias'),
        pk=operacion_id,
    )
    return render(request, 'tablet/entrada_confirmacion.html', {'operacion': operacion})


# ---------------------------------------------------------------------------
# Vista: Cancelar flujo
# ---------------------------------------------------------------------------

def cancelar(request):
    """
    Equivalente a TabletOperacionController::cancelar().
    Limpia la sesión del flujo de tablet y redirige a la lista de vehículos.
    """
    if 'tablet_operacion' in request.session:
        del request.session['tablet_operacion']
    return redirect('tablet:vehiculos')



@require_POST
def cancelar_salida(request, operacion_id):
    """Cancela la reserva pendiente desde la misma tablet que la creó."""
    if request.session.get('tablet_salida_cancelable') != operacion_id:
        from django.http import HttpResponseForbidden
        return HttpResponseForbidden('Esta salida no pertenece a esta sesión de tablet.')
    if not cancelar_salida_pendiente(operacion_id):
        messages.error(request, 'La salida ya no tiene un checklist pendiente.')
        return redirect('tablet:vehiculos')
    request.session.pop('tablet_salida_cancelable', None)
    messages.success(request, 'Salida cancelada. El vehículo y sus recursos quedaron disponibles.')
    return redirect('tablet:vehiculos')


def _liberar_recursos_operacion(unidad, operacion):
    if unidad.estado == 'EN_USO' and not unidad.operaciones_vehiculares.filter(estado='ABIERTA').exists():
        unidad.estado = 'DISPONIBLE'
        unidad.save(update_fields=['estado'])
    for model, resource_id in ((TagVehicular, operacion.tag_id),
                               (TarjetaGasolina, operacion.tarjeta_gasolina_id)):
        if resource_id:
            resource = model.objects.select_for_update().get(pk=resource_id)
            if resource.estado == 'EN_USO' and not resource.operaciones.filter(estado='ABIERTA').exists():
                resource.estado = 'DISPONIBLE'
                resource.save(update_fields=['estado'])


def cancelar_salida_pendiente(operacion_id):
    from django.db import transaction

    with transaction.atomic():
        referencia = get_object_or_404(OperacionVehicular, pk=operacion_id)
        unidad = Vehiculo.objects.select_for_update().get(pk=referencia.vehiculo_id)
        operacion = OperacionVehicular.objects.select_for_update().get(pk=operacion_id)
        if (operacion.estado != 'ABIERTA' or operacion.mobile_checklist_completed_at
                or operacion.checklist_salida_id or not operacion.mobile_checklist_token):
            return False
        operacion.estado = 'CANCELADA'
        operacion.mobile_checklist_token = None
        operacion.mobile_checklist_code = None
        operacion.mobile_regreso_token = None
        operacion.mobile_regreso_code = None
        operacion.save(update_fields=['estado', 'mobile_checklist_token', 'mobile_checklist_code',
                                     'mobile_regreso_token', 'mobile_regreso_code', 'updated_at'])
        _liberar_recursos_operacion(unidad, operacion)
    return True


def liberar_operacion_abierta(operacion_id):
    """Permite a un administrador liberar un vehículo atorado en una operación abierta."""
    from django.db import transaction

    with transaction.atomic():
        referencia = get_object_or_404(OperacionVehicular, pk=operacion_id)
        unidad = Vehiculo.objects.select_for_update().get(pk=referencia.vehiculo_id)
        operacion = OperacionVehicular.objects.select_for_update().get(pk=operacion_id)
        if operacion.estado != 'ABIERTA':
            return False
        pendiente = (not operacion.mobile_checklist_completed_at and not operacion.checklist_salida_id)
        campos = ['estado', 'mobile_checklist_token', 'mobile_checklist_code',
                  'mobile_regreso_token', 'mobile_regreso_code', 'updated_at']
        operacion.estado = 'CANCELADA' if pendiente else 'CERRADA'
        if not pendiente and not operacion.hora_entrada:
            operacion.hora_entrada = timezone.now()
            campos.append('hora_entrada')
        operacion.mobile_checklist_token = None
        operacion.mobile_checklist_code = None
        operacion.mobile_regreso_token = None
        operacion.mobile_regreso_code = None
        operacion.save(update_fields=campos)
        _liberar_recursos_operacion(unidad, operacion)
    return True
