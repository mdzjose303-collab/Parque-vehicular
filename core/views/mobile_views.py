from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Max, Sum
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from uuid import uuid4
import secrets, datetime
import unicodedata
from ..models import (
    ActividadChofer, IncidenciaVehicular, IncidenciaVehicularFoto,
    OperacionVehicular, Vehiculo, TagVehicular, TarjetaGasolina,
)
from ..services.webpush import queue_resource_checkout_alert
from ..services.fuel_capture import CargaCombustibleForm, MENSAJE_DUPLICADA

from ..constants import NIVELES_COMBUSTIBLE
VALORES_COMBUSTIBLE = tuple(str(nivel['valor']) for nivel in NIVELES_COMBUSTIBLE)
EXTENSIONES_FOTO_INCIDENCIA = {'.jpg', '.jpeg', '.png', '.webp'}


def _registrar_incidencia_vehicular(operacion, usuario, etapa, descripcion, rutas_fotos, stored_paths):
    """Registra la incidencia reportada desde Mobile en el módulo administrativo de Incidencias."""
    import os
    from django.core.files.base import ContentFile

    if not operacion.vehiculo_id:
        return None
    etiqueta_etapa = 'Salida' if etapa == 'SALIDA' else 'Regreso'
    incidencia = IncidenciaVehicular.objects.create(
        vehiculo=operacion.vehiculo,
        descripcion=f'[{etiqueta_etapa}] {descripcion}',
        registrado_por=usuario,
    )
    for abs_path, filename in rutas_fotos:
        if os.path.splitext(filename)[1].lower() not in EXTENSIONES_FOTO_INCIDENCIA:
            continue
        with open(abs_path, 'rb') as source:
            foto = IncidenciaVehicularFoto.objects.create(
                incidencia=incidencia,
                archivo=ContentFile(source.read(), name=filename),
            )
        if foto.archivo:
            stored_paths.append(foto.archivo.path)
    return incidencia


# ---------------------------------------------------------------------------
# Helpers privados
# ---------------------------------------------------------------------------

def _operacion_por_token(usuario, token):
    """
    Equivalente a MobileChecklistController::operacionPorToken().
    Devuelve una OperacionVehicular valida por token mientras la operacion esta abierta.
    """
    return (
        usuario.viajes_como_conductor()
        .select_related('vehiculo', 'tag', 'tarjeta_gasolina')
        .prefetch_related('evidencias')
        .filter(
            mobile_checklist_token=token,
            estado='ABIERTA',
        )
        .first()
    )


def _operacion_por_token_simple(usuario, token):
    """
    Version simplificada de _operacion_por_token que usa Q objects (mas limpia).
    """
    return (
        usuario.viajes_como_conductor()
        .select_related('vehiculo', 'tag', 'tarjeta_gasolina')
        .prefetch_related('evidencias')
        .filter(
            mobile_checklist_token=token,
            estado='ABIERTA',
        )
        .first()
    )


def _operacion_regreso_por_token(usuario, token):
    return (
        usuario.viajes_como_conductor()
        .select_related('vehiculo', 'tag', 'tarjeta_gasolina')
        .prefetch_related('evidencias')
        .filter(
            mobile_regreso_token=token,
            estado='ABIERTA',
        )
        .first()
    )


def _generar_token_regreso():
    while True:
        token = secrets.token_urlsafe(36)[:48]
        if not OperacionVehicular.objects.filter(mobile_regreso_token=token).exists():
            return token


def _generar_codigo_regreso():
    from ..services.mobile_codes import generate_mobile_code
    return generate_mobile_code()


def _asegurar_regreso_mobile(operacion):
    if not operacion.mobile_regreso_token:
        operacion.mobile_regreso_token = _generar_token_regreso()
    if not operacion.mobile_regreso_code:
        operacion.mobile_regreso_code = _generar_codigo_regreso()
    operacion.save(update_fields=[
        'mobile_regreso_token',
        'mobile_regreso_code',
    ])
    return operacion


def _texto_normalizado(valor):
    texto = str(valor or '').lower()
    texto = unicodedata.normalize('NFKD', texto)
    return ''.join(c for c in texto if not unicodedata.combining(c))


def _items_checklist_mobile(checklist):
    items = []
    for item in (checklist.items_json or []):
        label = _texto_normalizado(item.get('label', ''))
        key = _texto_normalizado(item.get('key', ''))
        texto = f'{key} {label}'
        if 'combustible' in texto:
            continue
        if 'observacion general' in texto or 'observaciones generales' in texto:
            continue
        items.append(item)
    return items


# ---------------------------------------------------------------------------
# Mobile Checklist: Pantalla de codigo
# ---------------------------------------------------------------------------

def codigo(request):
    """
    Equivalente a MobileChecklistController::codigo().
    Muestra la pantalla donde el conductor ingresa el codigo de 4 digitos.
    """
    if not request.user.is_authenticated:
        return render(request, 'mobile/codigo.html')
    pendientes = request.user.viajes_como_conductor().filter(estado='ABIERTA').exclude(
        mobile_checklist_token__isnull=True,
    ).exclude(mobile_checklist_token='').select_related('vehiculo').order_by('-hora_salida', '-pk')
    salidas_pendientes = pendientes.filter(mobile_checklist_completed_at__isnull=True)
    viajes_abiertos = pendientes.filter(mobile_checklist_completed_at__isnull=False)
    return render(request, 'mobile/codigo.html', {
        'viajes_abiertos': viajes_abiertos,
        'salidas_pendientes': salidas_pendientes,
    })


@login_required
def actividades_chofer(request):
    actividades = list(ActividadChofer.objects.filter(activa=True))
    return render(request, 'mobile/actividades.html', {
        'actividades': actividades,
        'opciones_eliminar': [(actividad.pk, actividad.descripcion) for actividad in actividades],
    })


@login_required
@require_http_methods(['POST'])
def actividad_chofer_eliminar(request):
    if not request.user.puede_agregar_puntos_mobile:
        raise PermissionDenied
    pk = request.POST.get('elemento', '')
    if pk.isascii() and pk.isdecimal() and len(pk) <= 19:
        actualizadas = ActividadChofer.objects.filter(pk=pk, activa=True).update(activa=False)
        if actualizadas:
            messages.success(request, 'Actividad eliminada de la lista.')
            return redirect('mobile:actividades')
    messages.error(request, 'Selecciona una actividad disponible.')
    return redirect('mobile:actividades')


@login_required
def actividad_chofer_create(request):
    if request.method != 'POST':
        return redirect('mobile:actividades')
    if not request.user.puede_agregar_puntos_mobile:
        raise PermissionDenied
    description = request.POST.get('descripcion', '').strip()
    if not description:
        messages.error(request, 'Escribe la actividad que debe realizar el chofer.')
        return redirect('mobile:actividades')
    last_order = ActividadChofer.objects.aggregate(value=Max('orden'))['value'] or 0
    ActividadChofer.objects.create(orden=last_order + 1, descripcion=description)
    messages.success(request, 'Actividad agregada correctamente.')
    return redirect('mobile:actividades')


@login_required
def abrir_por_codigo(request):
    """
    Equivalente a MobileChecklistController::abrirPorCodigo().
    Busca la operacion por codigo numerico y redirige al checklist por token.
    """
    if request.method != 'POST':
        return redirect('mobile:codigo')

    codigo_raw = request.POST.get('codigo', '').strip()
    # Eliminar caracteres no numericos (equivalente a preg_replace('/\D+/', '', $data['codigo']))
    codigo_limpio = ''.join(c for c in codigo_raw if c.isdigit())

    if not codigo_limpio:
        messages.error(request, 'El codigo no existe o ya no esta disponible.')
        return redirect('mobile:codigo')

    operacion = (
        request.user.viajes_como_conductor()
        .filter(mobile_checklist_code=codigo_limpio, estado='ABIERTA')
        .first()
    )

    if operacion:
        if operacion.mobile_checklist_completed_at:
            return redirect('mobile:completado', token=operacion.mobile_checklist_token)
        return redirect('mobile:checklist', token=operacion.mobile_checklist_token)

    operacion = (
        request.user.viajes_como_conductor()
        .filter(mobile_regreso_code=codigo_limpio, estado='ABIERTA')
        .first()
    )

    if operacion:
        return redirect('mobile:regreso', token=operacion.mobile_regreso_token)

    if not operacion:
        messages.error(request, 'El codigo no existe o ya no esta disponible.')
        return redirect('mobile:codigo')


# ---------------------------------------------------------------------------
# Mobile Checklist: Formulario del checklist
# ---------------------------------------------------------------------------

@login_required
def checklist_token(request, token):
    """
    Equivalente a MobileChecklistController::checklist().
    Muestra el formulario de checklist de salida para la operacion del token.
    """
    from ..models import Checklist

    operacion = _operacion_por_token_simple(request.user, token)

    if not operacion:
        messages.error(request, 'El enlace de checklist no existe o la operacion ya fue cerrada.')
        return redirect('mobile:codigo')

    if operacion.mobile_checklist_completed_at:
        return redirect('mobile:codigo')

    checklist = (
        Checklist.objects
        .filter(tipo='SALIDA', activo=True)
        .order_by('-version')
        .first()
    )

    if not checklist:
        messages.error(request, 'No existe checklist de salida activo.')
        return redirect('mobile:codigo')

    checklist.items_json = _items_checklist_mobile(checklist)
    vehiculo_operacion = getattr(operacion, 'vehiculo', None)
    combustible_actual = max(0, min(100, int(getattr(vehiculo_operacion, 'combustible_actual', 0) or 0)))
    niveles_salida = list(NIVELES_COMBUSTIBLE)
    if combustible_actual not in {nivel['valor'] for nivel in niveles_salida}:
        niveles_salida.append({'valor': combustible_actual, 'etiqueta': f'{combustible_actual}%'})
        niveles_salida.sort(key=lambda nivel: nivel['valor'], reverse=True)

    return render(request, 'mobile/checklist.html', {
        'operacion': operacion,
        'checklist': checklist,
        'niveles': niveles_salida,
        'combustible_preseleccionado': combustible_actual,
    })


@login_required
def guardar_checklist(request, token):
    """
    Equivalente a MobileChecklistController::guardar().
    Procesa y guarda el checklist de salida completado desde el mobile del conductor.
    """
    from ..models import Checklist, OperacionEvidencia
    from django.db import transaction

    if request.method != 'POST':
        return redirect('mobile:checklist', token=token)

    operacion = _operacion_por_token_simple(request.user, token)

    if not operacion:
        messages.error(request, 'El enlace de checklist no existe o la operacion ya fue cerrada.')
        return redirect('mobile:codigo')

    # Una captura consumida no debe abrir otro formulario desde el historial.
    if operacion.mobile_checklist_completed_at:
        return redirect('mobile:codigo')

    checklist = (
        Checklist.objects
        .filter(tipo='SALIDA', activo=True)
        .order_by('-version')
        .first()
    )

    if not checklist:
        messages.error(request, 'No existe checklist de salida activo.')
        return redirect('mobile:codigo')

    checklist_items = _items_checklist_mobile(checklist)

    # --- Validaciones ---
    errores = {}

    km_inicial_raw = request.POST.get('km_inicial', '').strip()
    combustible_inicial_raw = request.POST.get('combustible_inicial', '').strip()
    reporta_danio_raw = request.POST.get('reporta_danio', '0').strip()
    descripcion_danio = request.POST.get('descripcion_danio', '').strip()
    observaciones_salida = ''
    tag_llevado_raw = request.POST.get('tag_llevado', '').strip()
    tarjeta_gasolina_llevada_raw = request.POST.get('tarjeta_gasolina_llevada', '').strip()

    if operacion.tag_id and tag_llevado_raw not in ('1', '0'):
        errores['tag_llevado'] = 'Indica si llevas el TAG asignado.'
    if operacion.tarjeta_gasolina_id and tarjeta_gasolina_llevada_raw not in ('1', '0'):
        errores['tarjeta_gasolina_llevada'] = 'Indica si llevas la tarjeta de gasolina asignada.'

    if not km_inicial_raw.isdigit():
        errores['km_inicial'] = 'El kilometraje inicial es requerido y debe ser un numero entero.'
    else:
        km_inicial = int(km_inicial_raw)
        km_actual_vehiculo = operacion.vehiculo.kilometraje_actual if operacion.vehiculo else 0
        if km_inicial < (km_actual_vehiculo or 0):
            errores['km_inicial'] = (
                f'El kilometraje no puede ser menor al ultimo registrado '
                f'({km_actual_vehiculo:,} km).'
            )

    try:
        combustible_inicial = int(combustible_inicial_raw)
    except (TypeError, ValueError):
        combustible_inicial = None
    if combustible_inicial is None or not 0 <= combustible_inicial <= 100:
        errores['combustible_inicial'] = 'Selecciona un nivel de combustible valido.'

    reporta_danio = reporta_danio_raw in ('1', 'true', 'on', 'yes')

    if reporta_danio and not descripcion_danio:
        errores['descripcion_danio'] = 'Describe el dano encontrado.'

    fotos = request.FILES.getlist('fotos')
    if len(fotos) > 8:
        errores['fotos'] = 'Puedes adjuntar un maximo de 8 fotografias.'

    # Validar items del checklist
    checklist_respuestas = {}
    for item in checklist_items:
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
        return redirect('mobile:checklist', token=token)

    stored_paths = []
    try:
        with transaction.atomic():
            op_bloqueada = (
                OperacionVehicular.objects
                .select_for_update()
                .select_related('vehiculo')
                .get(pk=operacion.pk)
            )

            # Si ya fue completado durante la transaccion, salir silenciosamente
            if op_bloqueada.mobile_checklist_completed_at or op_bloqueada.estado != 'ABIERTA':
                return redirect('mobile:codigo')

            op_bloqueada.km_inicial = km_inicial
            op_bloqueada.combustible_inicial = combustible_inicial
            op_bloqueada.checklist_salida = checklist
            op_bloqueada.checklist_salida_respuestas = checklist_respuestas
            op_bloqueada.observaciones_salida = observaciones_salida or None
            if op_bloqueada.tag_id:
                op_bloqueada.tag_llevado = tag_llevado_raw == '1'
            if op_bloqueada.tarjeta_gasolina_id:
                op_bloqueada.tarjeta_gasolina_llevada = tarjeta_gasolina_llevada_raw == '1'
            op_bloqueada.mobile_checklist_completed_at = timezone.now()
            if not op_bloqueada.mobile_regreso_token:
                op_bloqueada.mobile_regreso_token = _generar_token_regreso()
            if not op_bloqueada.mobile_regreso_code:
                op_bloqueada.mobile_regreso_code = _generar_codigo_regreso()
            op_bloqueada.save()

            # Si el conductor confirma que no tomó el TAG, se libera de inmediato.
            if op_bloqueada.tag_id and tag_llevado_raw == '0':
                tag = TagVehicular.objects.select_for_update().get(pk=op_bloqueada.tag_id)
                tag.estado = 'DISPONIBLE'
                tag.save(update_fields=['estado'])
            if op_bloqueada.tarjeta_gasolina_id and tarjeta_gasolina_llevada_raw == '0':
                tarjeta = TarjetaGasolina.objects.select_for_update().get(pk=op_bloqueada.tarjeta_gasolina_id)
                tarjeta.estado = 'DISPONIBLE'
                tarjeta.save(update_fields=['estado'])

            transaction.on_commit(
                lambda operation_id=op_bloqueada.pk,
                       took_tag=op_bloqueada.tag_llevado is True,
                       took_card=op_bloqueada.tarjeta_gasolina_llevada is True:
                    queue_resource_checkout_alert(
                        operation_id, tag_taken=took_tag, card_taken=took_card,
                    ),
                robust=True,
            )

            # Guardar fotos
            import os
            from django.conf import settings as django_settings
            rutas_fotos = []
            for foto in fotos:
                ext = os.path.splitext(foto.name)[1].lower()
                filename = f"{secrets.token_hex(16)}{ext}"
                rel_path = f"operaciones/{op_bloqueada.pk}/salida/{filename}"
                abs_path = os.path.join(django_settings.MEDIA_ROOT, rel_path)
                os.makedirs(os.path.dirname(abs_path), exist_ok=True)
                with open(abs_path, 'wb+') as f:
                    for chunk in foto.chunks():
                        f.write(chunk)
                stored_paths.append(abs_path)
                rutas_fotos.append((abs_path, filename))

                OperacionEvidencia.objects.create(
                    operacion_vehicular=op_bloqueada,
                    etapa='SALIDA',
                    tipo='DANIO' if reporta_danio else 'GENERAL',
                    storage='PUBLIC',
                    path=rel_path,
                    mime=foto.content_type,
                    size_bytes=foto.size,
                    descripcion=descripcion_danio if reporta_danio else None,
                    capturada_en=timezone.now(),
                )
            if reporta_danio and not fotos:
                OperacionEvidencia.objects.create(
                    operacion_vehicular=op_bloqueada,
                    etapa='SALIDA',
                    tipo='DANIO',
                    storage='PUBLIC',
                    path='',
                    descripcion=descripcion_danio,
                    capturada_en=timezone.now(),
                )
            if reporta_danio:
                _registrar_incidencia_vehicular(
                    op_bloqueada, request.user, 'SALIDA', descripcion_danio, rutas_fotos, stored_paths,
                )

            # Actualizar kilometraje y combustible del vehiculo
            if op_bloqueada.vehiculo:
                vehiculo = Vehiculo.objects.select_for_update().get(pk=op_bloqueada.vehiculo_id)
                vehiculo.kilometraje_actual = max(vehiculo.kilometraje_actual or 0, km_inicial)
                vehiculo.combustible_actual = combustible_inicial
                vehiculo.save(update_fields=['kilometraje_actual', 'combustible_actual'])

    except Exception as e:
        import os
        for path in stored_paths:
            try:
                os.remove(path)
            except OSError:
                pass
        messages.error(request, f'Error al guardar el checklist: {e}')
        return redirect('mobile:checklist', token=token)

    return redirect('mobile:completado', token=operacion.mobile_checklist_token)


@login_required
def completado(request, token):
    """
    Equivalente a MobileChecklistController::completado().
    Pantalla de confirmacion: el checklist fue completado exitosamente.
    """
    operacion = (
        request.user.viajes_como_conductor()
        .select_related('vehiculo')
        .prefetch_related('evidencias')
        .filter(mobile_checklist_token=token)
        .first()
    )

    if not operacion:
        return redirect('mobile:codigo')

    if operacion.estado == 'ABIERTA':
        operacion = _asegurar_regreso_mobile(operacion)

    evidencias_salida_count = operacion.evidencias.filter(etapa='SALIDA').count()

    return render(request, 'mobile/completado.html', {
        'operacion': operacion,
        'evidencias_salida_count': evidencias_salida_count,
    })


@login_required
@require_http_methods(['GET', 'POST'])
def cargas_combustible(request, token):
    operaciones = request.user.viajes_como_conductor().filter(
        mobile_checklist_token=token, estado='ABIERTA', mobile_checklist_completed_at__isnull=False,
    )
    operacion = get_object_or_404(operaciones.select_related('vehiculo'))
    form = CargaCombustibleForm(request.POST if request.method == 'POST' else None,
                              initial={'referencia': uuid4()})
    resultado = form.registrar(operaciones) if request.method == 'POST' and form.is_valid() else None
    if resultado in ('registrada', 'repetida'):
        if resultado == 'registrada':
            messages.success(request, 'Carga de combustible registrada.')
        else:
            messages.warning(request, MENSAJE_DUPLICADA)
        destino = reverse('mobile:completado', kwargs={'token': token})
        if request.headers.get('Accept') == 'application/json':
            return JsonResponse({'destino': destino})
        return redirect(destino)
    if request.method == 'POST' and request.headers.get('Accept') == 'application/json':
        return JsonResponse({
            'errores': [str(error) for errores in form.errors.values() for error in errores],
            'confirmar_coincidencia': resultado == 'coincidencia',
        }, status=422)
    cargas = operacion.cargas_combustible.order_by('-registrada_en', '-id')
    return render(request, 'mobile/combustible.html', {
        'operacion': operacion, 'form': form, 'cargas': cargas,
        'confirmar_coincidencia': resultado == 'coincidencia',
        'total': cargas.aggregate(total=Sum('monto', default=0))['total'],
    })


@login_required
def regreso(request, token):
    """
    Muestra el formulario mobile para registrar el regreso de una operacion abierta.
    """
    from ..models import Checklist

    operacion = _operacion_regreso_por_token(request.user, token)

    if not operacion:
        messages.error(request, 'El enlace de regreso no existe o la operacion ya fue cerrada.')
        return redirect('mobile:codigo')

    if operacion.mobile_regreso_completed_at or operacion.estado != 'ABIERTA':
        return redirect('mobile:codigo')

    checklist = (
        Checklist.objects
        .filter(tipo='REGRESO', activo=True)
        .order_by('-version')
        .first()
    )

    if not checklist:
        messages.error(request, 'No existe checklist de regreso activo.')
        return redirect('mobile:codigo')

    checklist.items_json = _items_checklist_mobile(checklist)

    return render(request, 'mobile/regreso.html', {
        'operacion': operacion,
        'checklist': checklist,
        'niveles': NIVELES_COMBUSTIBLE,
        'resumen_combustible': operacion.cargas_combustible.aggregate(total=Sum('monto', default=0)),
    })


@login_required
def guardar_regreso(request, token):
    """
    Cierra la operacion desde mobile registrando checklist, km final, combustible y fotos.
    """
    from ..models import Checklist, OperacionEvidencia
    from django.db import transaction

    if request.method != 'POST':
        return redirect('mobile:regreso', token=token)

    operacion = _operacion_regreso_por_token(request.user, token)

    if not operacion:
        messages.error(request, 'El enlace de regreso no existe o la operacion ya fue cerrada.')
        return redirect('mobile:codigo')

    if operacion.mobile_regreso_completed_at or operacion.estado != 'ABIERTA':
        return redirect('mobile:codigo')

    checklist = (
        Checklist.objects
        .filter(tipo='REGRESO', activo=True)
        .order_by('-version')
        .first()
    )

    if not checklist:
        messages.error(request, 'No existe checklist de regreso activo.')
        return redirect('mobile:codigo')

    checklist_items = _items_checklist_mobile(checklist)

    errores = {}
    km_final_raw = request.POST.get('km_final', '').strip()
    combustible_final_raw = request.POST.get('combustible_final', '').strip()
    reporta_danio_raw = request.POST.get('reporta_danio_regreso', '0').strip()
    descripcion_danio = request.POST.get('descripcion_danio_regreso', '').strip()
    observaciones_regreso = ''
    tag_devuelto_raw = request.POST.get('tag_devuelto', '').strip()
    tarjeta_gasolina_devuelta_raw = request.POST.get('tarjeta_gasolina_devuelta', '').strip()

    if operacion.tag_id and operacion.tag_llevado is not False and tag_devuelto_raw not in ('1', '0'):
        errores['tag_devuelto'] = 'Indica si regresaste el TAG.'
    if operacion.tarjeta_gasolina_id and operacion.tarjeta_gasolina_llevada is not False and tarjeta_gasolina_devuelta_raw not in ('1', '0'):
        errores['tarjeta_gasolina_devuelta'] = 'Indica si regresaste la tarjeta de gasolina.'

    if not km_final_raw.isdigit():
        errores['km_final'] = 'El kilometraje final es requerido y debe ser un numero entero.'
    else:
        km_final = int(km_final_raw)
        if km_final < (operacion.km_inicial or 0):
            errores['km_final'] = 'El kilometraje final no puede ser menor al kilometraje de salida.'

    if combustible_final_raw not in VALORES_COMBUSTIBLE:
        errores['combustible_final'] = 'Selecciona un nivel de combustible valido.'
    else:
        combustible_final = int(combustible_final_raw)

    reporta_danio = reporta_danio_raw in ('1', 'true', 'on', 'yes')
    if reporta_danio and not descripcion_danio:
        errores['descripcion_danio_regreso'] = 'Describe el dano encontrado al regreso.'

    fotos = request.FILES.getlist('fotos')
    if len(fotos) > 8:
        errores['fotos'] = 'Puedes adjuntar un maximo de 8 fotografias.'

    checklist_respuestas = {}
    for item in checklist_items:
        key = str(item.get('key', '')).strip()
        if not key:
            continue
        if item.get('tipo', 'boolean') == 'text':
            checklist_respuestas[key] = ''
        else:
            checklist_respuestas[key] = True

    if errores:
        for msg in errores.values():
            messages.error(request, msg)
        return redirect('mobile:regreso', token=token)

    stored_paths = []
    try:
        with transaction.atomic():
            op_bloqueada = (
                OperacionVehicular.objects
                .select_for_update()
                .select_related('vehiculo')
                .get(pk=operacion.pk)
            )

            if op_bloqueada.mobile_regreso_completed_at or op_bloqueada.estado != 'ABIERTA':
                return redirect('mobile:codigo')

            if op_bloqueada.vehiculo.estado == 'BAJA':
                messages.error(request, 'No se puede registrar la entrada de un vehículo dado de baja.')
                return redirect('mobile:codigo')

            if km_final < (op_bloqueada.km_inicial or 0):
                messages.error(request, 'El kilometraje final no puede ser menor al kilometraje de salida.')
                return redirect('mobile:regreso', token=token)

            op_bloqueada.estado = 'CERRADA'
            op_bloqueada.hora_entrada = timezone.now()
            op_bloqueada.km_final = km_final
            op_bloqueada.combustible_final = combustible_final
            op_bloqueada.checklist_regreso = checklist
            op_bloqueada.checklist_regreso_respuestas = checklist_respuestas
            op_bloqueada.observaciones_regreso = observaciones_regreso or None
            if op_bloqueada.tag_id and op_bloqueada.tag_llevado is not False:
                op_bloqueada.tag_devuelto = tag_devuelto_raw == '1'
                op_bloqueada.tag_devuelto_en = timezone.now() if op_bloqueada.tag_devuelto else None
            if op_bloqueada.tarjeta_gasolina_id and op_bloqueada.tarjeta_gasolina_llevada is not False:
                op_bloqueada.tarjeta_gasolina_devuelta = tarjeta_gasolina_devuelta_raw == '1'
                op_bloqueada.tarjeta_gasolina_devuelta_en = timezone.now() if op_bloqueada.tarjeta_gasolina_devuelta else None
            op_bloqueada.mobile_regreso_completed_at = timezone.now()
            op_bloqueada.save()

            if op_bloqueada.tag_id and op_bloqueada.tag_llevado is not False and op_bloqueada.tag_devuelto:
                tag = TagVehicular.objects.select_for_update().get(pk=op_bloqueada.tag_id)
                tag.estado = 'DISPONIBLE'
                tag.save(update_fields=['estado'])
            if op_bloqueada.tarjeta_gasolina_id and op_bloqueada.tarjeta_gasolina_llevada is not False and op_bloqueada.tarjeta_gasolina_devuelta:
                tarjeta = TarjetaGasolina.objects.select_for_update().get(pk=op_bloqueada.tarjeta_gasolina_id)
                tarjeta.estado = 'DISPONIBLE'
                tarjeta.save(update_fields=['estado'])

            import os
            from django.conf import settings as django_settings
            rutas_fotos = []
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
                rutas_fotos.append((abs_path, filename))

                OperacionEvidencia.objects.create(
                    operacion_vehicular=op_bloqueada,
                    etapa='REGRESO',
                    tipo='DANIO' if reporta_danio else 'GENERAL',
                    storage='PUBLIC',
                    path=rel_path,
                    mime=foto.content_type,
                    size_bytes=foto.size,
                    descripcion=descripcion_danio if reporta_danio else None,
                    capturada_en=timezone.now(),
                )
            if reporta_danio and not fotos:
                OperacionEvidencia.objects.create(
                    operacion_vehicular=op_bloqueada,
                    etapa='REGRESO',
                    tipo='DANIO',
                    storage='PUBLIC',
                    path='',
                    descripcion=descripcion_danio,
                    capturada_en=timezone.now(),
                )
            if reporta_danio:
                _registrar_incidencia_vehicular(
                    op_bloqueada, request.user, 'REGRESO', descripcion_danio, rutas_fotos, stored_paths,
                )

            if op_bloqueada.vehiculo:
                vehiculo = Vehiculo.objects.select_for_update().get(pk=op_bloqueada.vehiculo_id)
                if vehiculo.estado not in ('EN_MANTENIMIENTO', 'NO_DISPONIBLE'):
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
        messages.error(request, f'Error al guardar el regreso: {e}')
        return redirect('mobile:regreso', token=token)

    return redirect('mobile:regreso_completado', token=token)


@login_required
def regreso_completado(request, token):
    operacion = (
        request.user.viajes_como_conductor()
        .select_related('vehiculo')
        .prefetch_related('evidencias')
        .filter(mobile_regreso_token=token)
        .first()
    )

    if not operacion:
        return redirect('mobile:codigo')

    evidencias_regreso_count = operacion.evidencias.filter(etapa='REGRESO').count()

    return render(request, 'mobile/regreso_completado.html', {
        'operacion': operacion,
        'evidencias_regreso_count': evidencias_regreso_count,
    })

