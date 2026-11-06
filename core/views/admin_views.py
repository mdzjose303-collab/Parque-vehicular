from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.http import JsonResponse, HttpResponse, Http404, FileResponse, HttpResponseForbidden
from django.utils import timezone
from django.core.paginator import Paginator
from django.db.models import Q, Count, Prefetch, Sum
from django.db.models.deletion import ProtectedError
from django.db import transaction
from django.utils.dateparse import parse_date
from urllib.parse import urlencode, urlsplit
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.urls import reverse
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
import os
import secrets
import requests
import hashlib
import datetime
from decimal import Decimal, InvalidOperation

from ..models import OperacionVehicular, Empresa, Conductor, ConductorRegistroLink, Vehiculo, VehiculoFoto, Checklist, ServicioVehicular, RutaCaseta, CasetaRuta, VerificacionVehicular, OperacionEvidencia, PolizaSeguro, PolizaSeguroHistorial, TagVehicular, TarjetaGasolina
from ..constants import FUNCIONES_VEHICULARES
from ..services.service_pdf import service_pdf_response
from ..services.driver_pdf import driver_pdf_response
from ..services.vehicle_pdf import vehicle_pdf_response
from ..services.verification_pdf import verification_history_pdf_response, verification_pdf_response
from ..services.route_toll_pdf import route_toll_pdf_response
from ..services.alerts import latest_services_by_vehicle, license_alerts, primary_verification_alerts, service_alerts, verification_alerts, verification_period_items
from ..services.verification_calendar import ensure_annual_verifications, ensure_vehicle_annual_verification, verification_schedule
from ..services.facial_recognition import FacialRecognitionError, embedding_from_bytes
from ..services.model_3d import save_vehicle_model
from ..services.service_analysis_export import service_analysis_pdf_response, service_analysis_xlsx_response

ALLOWED_3D_MODEL_EXTENSIONS = {'.glb', '.gltf'}
VEHICULO_INT_MAX = 2147483647
VEHICLE_PHOTO_LIMIT = 4
VEHICLE_PHOTO_MAX_BYTES = 5 * 1024 * 1024
VEHICLE_PHOTO_TYPES = {'image/jpeg', 'image/png'}
DRIVER_PHOTO_MAX_BYTES = 5 * 1024 * 1024
DRIVER_PHOTO_TYPES = {'image/jpeg', 'image/png', 'image/webp'}


def validate_vehicle_photos(files, existing_count=0):
    if existing_count + len(files) > VEHICLE_PHOTO_LIMIT:
        return f'Puedes guardar un máximo de {VEHICLE_PHOTO_LIMIT} fotografías por vehículo.'
    for photo in files:
        if photo.content_type not in VEHICLE_PHOTO_TYPES:
            return 'Las fotografías deben estar en formato JPG o PNG.'
        if photo.size > VEHICLE_PHOTO_MAX_BYTES:
            return 'Cada fotografía debe pesar como máximo 5 MB.'
    return None


def save_vehicle_photos(vehicle, files):
    for photo in files:
        VehiculoFoto.objects.create(vehiculo=vehicle, archivo=photo)


def parse_limited_non_negative_int(raw_value, field_name, default=0, max_value=VEHICULO_INT_MAX):
    value = str(raw_value if raw_value not in (None, '') else default).strip()
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default, f'{field_name} debe ser un numero entero.'

    if number < 0:
        return default, f'{field_name} no puede ser negativo.'
    if number > max_value:
        return default, f'{field_name} no puede ser mayor a {max_value}.'
    return number, None


def modal_saved_or_redirect(request, route_name):
    """Cierra la ventana emergente cuando un formulario se guarda desde modal."""
    if request.GET.get('modal') == '1':
        return HttpResponse(
            "<!doctype html><html><body>"
            "<script>window.parent.postMessage({type:'admin-modal-saved'}, window.location.origin);</script>"
            "</body></html>"
        )
    return redirect(route_name)


def guardar_modelo_3d(modelo_file, vehiculo=None):
    return save_vehicle_model(modelo_file, vehicle=vehiculo)

# ---------------------------------------------------------
# Utilidad de Reconocimiento Facial
# ---------------------------------------------------------
def obtener_embedding_facial(foto_file):
    """
    Envía la foto de rostro a la API facial en Python para extraer el embedding de floats.
    Retorna el embedding (lista de floats) y el hash MD5 de la imagen.
    """
    if not getattr(settings, 'FACIAL_RECOGNITION_ENABLED', True):
        return None, None

    try:
        foto_file.seek(0)
        contenido = foto_file.read()
        return embedding_from_bytes(contenido)
        import base64
        imagen_b64 = "data:image/jpeg;base64," + base64.b64encode(contenido).decode('utf-8')

        resp = requests.post(
            f"{settings.FACIAL_RECOGNITION_URL.rstrip('/')}/embed",
            json={'image_base64': imagen_b64},
            timeout=settings.FACIAL_RECOGNITION_TIMEOUT
        )
        if resp.status_code == 200:
            data = resp.json()
            if data.get('face_detected') and isinstance(data.get('embedding'), list):
                md5_hash = hashlib.md5(contenido).hexdigest()
                return data['embedding'], md5_hash
    except Exception:
        pass
    return None, None


def limpiar_rostro_conductor(conductor):
    if conductor.foto_rostro:
        old_path = os.path.join(settings.MEDIA_ROOT, conductor.foto_rostro)
        if os.path.exists(old_path):
            try:
                os.remove(old_path)
            except OSError:
                pass
    conductor.foto_rostro = None
    conductor.rostro_embedding = None
    conductor.rostro_hash = None
    conductor.rostro_modelo = None
    conductor.rostro_registrado_en = None
    conductor.rostro_activo = False


def _public_registration_url(request, token):
    path = reverse('conductor_public_register', kwargs={'token': token})
    public_base_url = getattr(settings, 'PUBLIC_BASE_URL', '')
    return f'{public_base_url}{path}' if public_base_url else request.build_absolute_uri(path)


def _validate_driver_photo(photo):
    if not photo:
        return 'La fotografía frontal es obligatoria.'
    if photo.content_type not in DRIVER_PHOTO_TYPES:
        return 'La fotografía debe estar en formato JPG, PNG o WEBP.'
    if photo.size > DRIVER_PHOTO_MAX_BYTES:
        return 'La fotografía debe pesar como máximo 5 MB.'
    return None


def _save_driver_photo(photo):
    embedding, face_hash = obtener_embedding_facial(photo)
    if settings.FACIAL_RECOGNITION_ENABLED and not embedding:
        return None, None, None, 'No se pudo detectar correctamente el rostro. Toma una fotografía frontal con buena iluminación.'

    photo.seek(0)
    extension = os.path.splitext(photo.name)[1].lower() or '.jpg'
    filename = f'{secrets.token_hex(16)}{extension}'
    relative_path = f'rostros/conductores/{filename}'
    absolute_path = os.path.join(settings.MEDIA_ROOT, relative_path)
    os.makedirs(os.path.dirname(absolute_path), exist_ok=True)
    with open(absolute_path, 'wb+') as destination:
        for chunk in photo.chunks():
            destination.write(chunk)
    return relative_path, embedding, face_hash, None


def _validate_license_photo(photo):
    if not photo:
        return None
    if photo.content_type not in DRIVER_PHOTO_TYPES:
        return 'La imagen de la licencia debe estar en formato JPG, PNG o WEBP.'
    if photo.size > DRIVER_PHOTO_MAX_BYTES:
        return 'La imagen de la licencia debe pesar como máximo 5 MB.'
    return None


def _save_license_photo(photo):
    if not photo:
        return None
    photo.seek(0)
    extension = os.path.splitext(photo.name)[1].lower() or '.jpg'
    filename = f'{secrets.token_hex(16)}{extension}'
    relative_path = f'licencias/conductores/{filename}'
    absolute_path = os.path.join(settings.MEDIA_ROOT, relative_path)
    os.makedirs(os.path.dirname(absolute_path), exist_ok=True)
    with open(absolute_path, 'wb+') as destination:
        for chunk in photo.chunks():
            destination.write(chunk)
    return relative_path


def _delete_media_path(relative_path):
    if not relative_path:
        return
    absolute_path = os.path.join(settings.MEDIA_ROOT, relative_path)
    if os.path.exists(absolute_path):
        try:
            os.remove(absolute_path)
        except OSError:
            pass


# =========================================================
# CRUD Empresas
# =========================================================
@login_required
def empresa_list(request):
    q = request.GET.get('q', '').strip()
    
    empresas_qs = Empresa.objects.annotate(
        vehiculos_count=Count('vehiculos', distinct=True),
        conductores_count=Count('conductores', distinct=True)
    )
    
    if q:
        empresas_qs = empresas_qs.filter(nombre__icontains=q)
        
    empresas_qs = empresas_qs.order_by('-id')
    
    paginator = Paginator(empresas_qs, 9)
    page_number = request.GET.get('page')
    empresas = paginator.get_page(page_number)
    
    metricas = Empresa.objects.aggregate(
        total=Count('id', distinct=True),
        activas=Count('id', filter=Q(activo=True), distinct=True),
        inactivas=Count('id', filter=Q(activo=False), distinct=True),
        con_vehiculos=Count('id', filter=Q(vehiculos__isnull=False), distinct=True),
    )
    
    return render(request, 'admin/empresas/list.html', {
        'empresas': empresas,
        'q': q,
        'metricas': metricas
    })

@login_required
def empresa_create(request):
    if request.method == 'POST':
        activo = request.POST.get('activo') in ('on', '1', 'true')
        nombre = request.POST.get('nombre', '').strip()        
        if not nombre:
            messages.error(request, 'El nombre de la empresa es obligatorio.')
            return render(request, 'admin/empresas/create.html')
            
        Empresa.objects.create(nombre=nombre, activo=activo)
        messages.success(request, 'Empresa creada correctamente.')
        return modal_saved_or_redirect(request, 'app_admin:empresas_list')
        
    return render(request, 'admin/empresas/create.html')

@login_required
def empresa_edit(request, id):
    empresa = get_object_or_404(Empresa, pk=id)
    
    if request.method == 'POST':
        activo = request.POST.get('activo') in ('on', '1', 'true')
        nombre = request.POST.get('nombre', '').strip()        
        if not nombre:
            messages.error(request, 'El nombre de la empresa es obligatorio.')
            return render(request, 'admin/empresas/edit.html', {'empresa': empresa})
            
        empresa.nombre = nombre
        empresa.activo = activo
        empresa.save()
        
        messages.success(request, 'Empresa actualizada correctamente.')
        return modal_saved_or_redirect(request, 'app_admin:empresas_list')
        
    return render(request, 'admin/empresas/edit.html', {'empresa': empresa})

@login_required
def empresa_detail(request, id):
    empresa = get_object_or_404(
        Empresa.objects.annotate(
            vehiculos_count=Count('vehiculos', distinct=True),
            conductores_count=Count('conductores', distinct=True)
        ),
        pk=id
    )
    vehiculos = empresa.vehiculos.order_by('placas')[:8]
    conductores = empresa.conductores.order_by('nombre')[:8]
    return render(request, 'admin/empresas/show.html', {
        'empresa': empresa,
        'vehiculos': vehiculos,
        'conductores': conductores,
    })

@login_required
def empresa_delete(request, id):
    empresa = get_object_or_404(Empresa, pk=id)
    empresa.activo = not empresa.activo
    empresa.save()
    if empresa.activo:
        messages.success(request, 'Empresa activada correctamente.')
    else:
        messages.success(request, 'Empresa dada de baja correctamente.')
    return redirect('app_admin:empresas_list')


# =========================================================
# CRUD Conductores
# =========================================================
@login_required
def conductor_list(request):
    q = request.GET.get('q', '').strip()
    empresa_id = request.GET.get('empresa_id')
    
    conductores_qs = Conductor.objects.select_related('empresa')
    
    if q:
        conductores_qs = conductores_qs.filter(
            Q(nombre__icontains=q) |            Q(tipo_licencia__icontains=q) |
            Q(licencia_numero__icontains=q)
        )
        
    if empresa_id:
        conductores_qs = conductores_qs.filter(empresa_id=empresa_id)
        
    conductores_qs = conductores_qs.order_by('-id')
    
    paginator = Paginator(conductores_qs, 9)
    page_number = request.GET.get('page')
    conductores = paginator.get_page(page_number)
    
    empresas = Empresa.objects.filter(activo=True).order_by('nombre')
    
    alertas_licencia = license_alerts()
    
    metricas = Conductor.objects.aggregate(
        total=Count('id'),
        activos=Count('id', filter=Q(activo=True)),
        inactivos=Count('id', filter=Q(activo=False)),
    )
    metricas['alertas_licencia'] = alertas_licencia.count()
    
    return render(request, 'admin/conductores/list.html', {
        'conductores': conductores,
        'empresas': empresas,
        'alertasLicencia': alertas_licencia,
        'metricas': metricas,
        'q': q,
        'empresaId': empresa_id
    })

@login_required
def conductor_create(request):
    empresas = Empresa.objects.filter(activo=True).order_by('nombre')
    
    if request.method == 'POST':
        nombre = request.POST.get('nombre', '').strip()
        empresa_id = request.POST.get('empresa_id')
        tipo_licencia = request.POST.get('tipo_licencia', '').strip()
        licencia_numero = request.POST.get('licencia_numero', '').strip()
        licencia_emision = request.POST.get('licencia_emision') or None
        licencia_vencimiento = request.POST.get('licencia_vencimiento') or None
        tipo_sangre = request.POST.get('tipo_sangre', '').strip()
        restricciones = request.POST.get('restricciones', '').strip()
        
        if not nombre or not empresa_id:
            messages.error(request, 'Los campos Nombre y Empresa son obligatorios.')
            return render(request, 'admin/conductores/create.html', {'conductor': Conductor(activo=True), 'empresas': empresas, 'is_edit': False})
        
        foto_rostro_file = request.FILES.get('foto_rostro')
        licencia_imagen_file = request.FILES.get('licencia_imagen')
        licencia_error = _validate_license_photo(licencia_imagen_file)
        if licencia_error:
            messages.error(request, licencia_error)
            return render(request, 'admin/conductores/create.html', {'conductor': Conductor(activo=True), 'empresas': empresas, 'is_edit': False})
        foto_path = None
        embedding = None
        rostro_hash = None
        rostro_activo = False
        
        if foto_rostro_file:
            embedding, rostro_hash = obtener_embedding_facial(foto_rostro_file)
            if settings.FACIAL_RECOGNITION_ENABLED and not embedding:
                messages.error(request, 'No se pudo generar la huella facial de la foto. Asegure un rostro claro y frontal.')
                return render(request, 'admin/conductores/create.html', {'conductor': Conductor(activo=True), 'empresas': empresas, 'is_edit': False})
            foto_rostro_file.seek(0)
                
            # Guardar foto
            ext = os.path.splitext(foto_rostro_file.name)[1].lower()
            filename = f"{secrets.token_hex(16)}{ext}"
            foto_path = f"rostros/conductores/{filename}"
            abs_path = os.path.join(settings.MEDIA_ROOT, foto_path)
            os.makedirs(os.path.dirname(abs_path), exist_ok=True)
            with open(abs_path, 'wb+') as f:
                for chunk in foto_rostro_file.chunks():
                    f.write(chunk)
            rostro_activo = True
            
        licencia_imagen_path = _save_license_photo(licencia_imagen_file)
        Conductor.objects.create(
            empresa_id=empresa_id,
            nombre=nombre,
            numero_identificacion=f"FACIAL-{secrets.token_hex(4).upper()}",
            tipo_licencia=tipo_licencia or None,
            licencia_numero=licencia_numero or None,
            licencia_emision=licencia_emision,
            licencia_vencimiento=licencia_vencimiento,
            licencia_imagen=licencia_imagen_path,
            tipo_sangre=tipo_sangre or None,
            restricciones=restricciones or None,
            activo=True,
            pin_hash=make_password(secrets.token_urlsafe(16)),
            pin_plain=None,
            foto_rostro=foto_path,
            rostro_embedding=embedding,
            rostro_hash=rostro_hash,
            rostro_modelo='opencv_yunet_sface' if embedding else None,
            rostro_registrado_en=timezone.now() if foto_path else None,
            rostro_activo=rostro_activo
        )
        
        messages.success(request, 'Conductor creado correctamente.')
        return modal_saved_or_redirect(request, 'app_admin:conductores_list')
        
    return render(request, 'admin/conductores/create.html', {'conductor': Conductor(activo=True), 'empresas': empresas, 'is_edit': False})


@login_required
@require_POST
def conductor_registration_link_create(request):
    empresa = get_object_or_404(
        Empresa,
        pk=request.POST.get('empresa_id'),
        activo=True,
    )
    token = secrets.token_urlsafe(32)
    expires_at = timezone.now() + datetime.timedelta(
        hours=getattr(settings, 'DRIVER_REGISTRATION_LINK_HOURS', 48)
    )
    registration = ConductorRegistroLink.objects.create(
        token=token,
        empresa=empresa,
        creado_por=request.user,
        vence_en=expires_at,
    )
    return JsonResponse({
        'id': registration.pk,
        'url': _public_registration_url(request, token),
        'empresa': empresa.nombre,
        'vence_en': timezone.localtime(expires_at).strftime('%d/%m/%Y %H:%M'),
        'status_url': reverse('app_admin:conductor_registration_link_status', kwargs={'id': registration.pk}),
    }, status=201)


@login_required
def conductor_registration_link_status(request, id):
    registration = get_object_or_404(ConductorRegistroLink, pk=id)
    return JsonResponse({
        'utilizado': bool(registration.utilizado_en and registration.conductor_id),
        'vencido': registration.vence_en <= timezone.now(),
        'conductor_id': registration.conductor_id,
        'detail_url': (
            reverse('app_admin:conductor_detail', kwargs={'id': registration.conductor_id})
            if registration.conductor_id else ''
        ),
    })


def conductor_public_register(request, token):
    registration = get_object_or_404(
        ConductorRegistroLink.objects.select_related('empresa', 'conductor'),
        token=token,
    )

    if registration.utilizado_en or registration.conductor_id:
        return render(request, 'public/conductor_registration_complete.html', {
            'already_used': True,
        })
    if registration.vence_en <= timezone.now():
        return render(request, 'public/conductor_registration_expired.html', status=410)

    error = None
    if request.method == 'POST':
        nombre = request.POST.get('nombre', '').strip()
        tipo_licencia = request.POST.get('tipo_licencia', '').strip()
        licencia_numero = request.POST.get('licencia_numero', '').strip()
        licencia_emision = request.POST.get('licencia_emision') or None
        licencia_vencimiento = request.POST.get('licencia_vencimiento') or None
        tipo_sangre = request.POST.get('tipo_sangre', '').strip()
        restricciones = request.POST.get('restricciones', '').strip()
        photo = request.FILES.get('foto_rostro')
        license_photo = request.FILES.get('licencia_imagen')

        if not nombre:
            error = 'Escribe tu nombre completo.'
        elif licencia_numero and Conductor.objects.filter(licencia_numero__iexact=licencia_numero).exists():
            error = 'El número de licencia ya está registrado. Comunícate con el administrador.'
        elif licencia_emision and not parse_date(licencia_emision):
            error = 'La fecha de emisión no es válida.'
        elif licencia_vencimiento and not parse_date(licencia_vencimiento):
            error = 'La fecha de vencimiento no es válida.'
        elif licencia_emision and licencia_vencimiento and parse_date(licencia_emision) > parse_date(licencia_vencimiento):
            error = 'La fecha de vencimiento debe ser posterior a la fecha de emisión.'
        elif photo:
            error = _validate_driver_photo(photo)

        if not error:
            error = _validate_license_photo(license_photo)

        photo_path = None
        embedding = None
        face_hash = None
        if not error and photo:
            photo_path, embedding, face_hash, error = _save_driver_photo(photo)

        license_photo_path = None
        if not error:
            license_photo_path = _save_license_photo(license_photo)

        if not error:
            with transaction.atomic():
                locked_registration = ConductorRegistroLink.objects.select_for_update().get(pk=registration.pk)
                if not locked_registration.vigente:
                    return render(request, 'public/conductor_registration_expired.html', status=410)
                conductor = Conductor.objects.create(
                    empresa=locked_registration.empresa,
                    nombre=nombre,
                    numero_identificacion=f'FACIAL-{secrets.token_hex(4).upper()}',
                    tipo_licencia=tipo_licencia or None,
                    licencia_numero=licencia_numero or None,
                    licencia_emision=licencia_emision,
                    licencia_vencimiento=licencia_vencimiento,
                    licencia_imagen=license_photo_path,
                    tipo_sangre=tipo_sangre or None,
                    restricciones=restricciones or None,
                    activo=True,
                    pin_hash=make_password(secrets.token_urlsafe(16)),
                    pin_plain=None,
                    foto_rostro=photo_path,
                    rostro_embedding=embedding,
                    rostro_hash=face_hash,
                    rostro_modelo='opencv_yunet_sface' if embedding else None,
                    rostro_registrado_en=timezone.now() if photo_path else None,
                    rostro_activo=bool(photo_path),
                )
                locked_registration.conductor = conductor
                locked_registration.utilizado_en = timezone.now()
                locked_registration.save(update_fields=['conductor', 'utilizado_en'])
            return render(request, 'public/conductor_registration_complete.html', {
                'conductor': conductor,
            })

    return render(request, 'public/conductor_registration.html', {
        'registration': registration,
        'conductor': Conductor(activo=True, empresa=registration.empresa),
        'empresas': [registration.empresa],
        'is_edit': False,
        'public_registration': True,
        'error': error,
    })

@login_required
def conductor_detail(request, id):
    conductor = get_object_or_404(Conductor.objects.select_related('empresa'), pk=id)
    return render(request, 'admin/conductores/show.html', {'conductor': conductor})

@login_required
def conductor_edit(request, id):
    conductor = get_object_or_404(Conductor, pk=id)
    empresas = Empresa.objects.filter(activo=True).order_by('nombre')
    
    if request.method == 'POST':
        nombre = request.POST.get('nombre', '').strip()
        empresa_id = request.POST.get('empresa_id')
        tipo_licencia = request.POST.get('tipo_licencia', '').strip()
        licencia_numero = request.POST.get('licencia_numero', '').strip()
        licencia_emision = request.POST.get('licencia_emision') or None
        licencia_vencimiento = request.POST.get('licencia_vencimiento') or None
        tipo_sangre = request.POST.get('tipo_sangre', '').strip()
        restricciones = request.POST.get('restricciones', '').strip()
        
        if not nombre or not empresa_id:
            messages.error(request, 'Nombre y Empresa son obligatorios.')
            return render(request, 'admin/conductores/edit.html', {'conductor': conductor, 'empresas': empresas, 'is_edit': True})
        
        foto_rostro_file = request.FILES.get('foto_rostro')
        licencia_imagen_file = request.FILES.get('licencia_imagen')
        quitar_licencia_imagen = request.POST.get('quitar_licencia_imagen') in ('1', 'on', 'true')
        licencia_error = _validate_license_photo(licencia_imagen_file)
        if licencia_error:
            messages.error(request, licencia_error)
            return render(request, 'admin/conductores/edit.html', {'conductor': conductor, 'empresas': empresas, 'is_edit': True})
        quitar_foto_rostro = request.POST.get('quitar_foto_rostro') in ('1', 'on', 'true')

        if quitar_foto_rostro and not foto_rostro_file:
            limpiar_rostro_conductor(conductor)

        if foto_rostro_file:
            embedding, rostro_hash = obtener_embedding_facial(foto_rostro_file)
            if settings.FACIAL_RECOGNITION_ENABLED and not embedding:
                messages.error(request, 'No se pudo generar la huella facial de la foto.')
                return render(request, 'admin/conductores/edit.html', {'conductor': conductor, 'empresas': empresas, 'is_edit': True})
            foto_rostro_file.seek(0)
                
            # Eliminar foto anterior
            limpiar_rostro_conductor(conductor)
                         
            ext = os.path.splitext(foto_rostro_file.name)[1].lower()
            filename = f"{secrets.token_hex(16)}{ext}"
            foto_path = f"rostros/conductores/{filename}"
            abs_path = os.path.join(settings.MEDIA_ROOT, foto_path)
            os.makedirs(os.path.dirname(abs_path), exist_ok=True)
            with open(abs_path, 'wb+') as f:
                for chunk in foto_rostro_file.chunks():
                    f.write(chunk)
                    
            conductor.foto_rostro = foto_path
            conductor.rostro_embedding = embedding
            conductor.rostro_hash = rostro_hash
            conductor.rostro_modelo = 'opencv_yunet_sface' if embedding else None
            conductor.rostro_registrado_en = timezone.now()
            conductor.rostro_activo = True

        if quitar_licencia_imagen and not licencia_imagen_file:
            _delete_media_path(conductor.licencia_imagen)
            conductor.licencia_imagen = None
        if licencia_imagen_file:
            _delete_media_path(conductor.licencia_imagen)
            conductor.licencia_imagen = _save_license_photo(licencia_imagen_file)
            
        conductor.empresa_id = empresa_id
        conductor.nombre = nombre
        conductor.tipo_licencia = tipo_licencia or None
        conductor.licencia_numero = licencia_numero or None
        conductor.licencia_emision = licencia_emision
        conductor.licencia_vencimiento = licencia_vencimiento
        conductor.tipo_sangre = tipo_sangre or None
        conductor.restricciones = restricciones or None
        conductor.save()
        
        messages.success(request, 'Conductor actualizado correctamente.')
        return modal_saved_or_redirect(request, 'app_admin:conductores_list')
        
    return render(request, 'admin/conductores/edit.html', {'conductor': conductor, 'empresas': empresas, 'is_edit': True})

@login_required
def conductor_delete(request, id):
    conductor = get_object_or_404(Conductor, pk=id)
    conductor.activo = not conductor.activo
    conductor.save()
    messages.success(request, 'Estado del conductor actualizado correctamente.')
    return redirect('app_admin:conductores_list')


@login_required
@require_POST
def conductor_destroy(request, id):
    conductor = get_object_or_404(Conductor, pk=id)
    archivos = {ruta for ruta in (conductor.foto_rostro, conductor.licencia_imagen) if ruta}
    conductor.delete()
    for ruta in archivos:
        _delete_media_path(ruta)
    messages.success(request, 'Conductor eliminado definitivamente.')
    return redirect('app_admin:conductores_list')

@login_required
def unlock(request, id):
    conductor = get_object_or_404(Conductor, pk=id)
    conductor.intentos_fallidos = 0
    conductor.bloqueado_hasta = None
    conductor.save()
    messages.success(request, 'El conductor ha sido desbloqueado manualmente.')
    return redirect('app_admin:conductor_detail', id=conductor.pk)

@login_required
def foto_rostro(request, id):
    conductor = get_object_or_404(Conductor, pk=id)
    if not conductor.foto_rostro:
        raise Http404("El conductor no tiene foto de rostro.")
    abs_path = os.path.join(settings.MEDIA_ROOT, conductor.foto_rostro)
    if not os.path.exists(abs_path):
        raise Http404("El archivo de la foto no existe.")
        
    with open(abs_path, 'rb') as f:
        response = HttpResponse(f.read(), content_type='image/jpeg')
        response['Cache-Control'] = 'private, max-age=300'
        return response


# =========================================================
# CRUD Vehículos
# =========================================================
@login_required
def vehiculo_list(request):
    q = request.GET.get('q', '').strip()
    empresa_id = request.GET.get('empresa_id')
    estado = request.GET.get('estado')
    marca = request.GET.get('marca', '').strip()
    
    vehiculos_qs = Vehiculo.objects.select_related('empresa_propietaria').prefetch_related(
        Prefetch('operaciones_vehiculares', queryset=OperacionVehicular.objects.filter(estado='ABIERTA').order_by('-id'), to_attr='_operaciones_abiertas')
    )
    
    if q:
        vehiculos_qs = vehiculos_qs.filter(
            Q(placas__icontains=q) |
            Q(marca__icontains=q) |
            Q(nombre_vehiculo__icontains=q) |
            Q(tipo_vehiculo__icontains=q) |
            Q(color__icontains=q) |
            Q(numero_serie__icontains=q) |
            Q(descripcion__icontains=q)
        )
        
    if empresa_id:
        vehiculos_qs = vehiculos_qs.filter(empresa_propietaria_id=empresa_id)
        
    if estado:
        vehiculos_qs = vehiculos_qs.filter(estado=estado)
        
    if marca:
        vehiculos_qs = vehiculos_qs.filter(marca__iexact=marca)
        
    vehiculos_qs = vehiculos_qs.order_by('-id')
    
    paginator = Paginator(vehiculos_qs, 9)
    page_number = request.GET.get('page')
    vehiculos = paginator.get_page(page_number)
    
    empresas = Empresa.objects.filter(activo=True).order_by('nombre')
    estados = ['DISPONIBLE', 'EN_USO', 'EN_MANTENIMIENTO', 'BAJA']
    
    alertas_verificacion = verification_alerts()
    
    metricas = Vehiculo.objects.aggregate(
        total=Count('id'),
        en_ruta=Count('id', filter=Q(estado='EN_USO')),
        disponibles=Count('id', filter=Q(estado='DISPONIBLE')),
        mantenimiento=Count('id', filter=Q(estado='EN_MANTENIMIENTO')),
    )
    metricas['alertas_verificacion'] = len(alertas_verificacion)
    
    return render(request, 'admin/vehiculos/list.html', {
        'vehiculos': vehiculos,
        'empresas': empresas,
        'estados': estados,
        'metricas': metricas,
        'alertasVerificacion': alertas_verificacion,
        'q': q,
        'empresaId': empresa_id,
        'estado': estado,
        'marca': marca,
        'puede_administrar_tarjetas_gasolina': request.user.is_superuser or getattr(request.user, 'rol', None) == 'ADMIN',
    })


@login_required
def recursos_viaje(request):
    """Inventario unificado de TAGs y tarjetas de gasolina; solo administradores."""
    if not request.user.tiene_modulo('RECURSOS_VIAJE'):
        return HttpResponseForbidden('Solo un administrador puede gestionar TAGs y tarjetas de gasolina.')

    return render(request, 'admin/recursos_viaje/index.html', {
        'tags': TagVehicular.objects.order_by('id'),
        'tarjetas': TarjetaGasolina.objects.order_by('id'),
    })


@login_required
def tarjetas_gasolina(request):
    """Lista y registra tarjetas de gasolina; solo para administradores."""
    if not request.user.tiene_modulo('RECURSOS_VIAJE'):
        return HttpResponseForbidden('Solo un administrador puede gestionar las tarjetas de gasolina.')

    if request.method == 'POST':
        nombre = ' '.join(request.POST.get('nombre', '').strip().upper().split())
        if not nombre:
            messages.error(request, 'Escribe el nombre o número de la tarjeta.')
        elif len(nombre) > 80:
            messages.error(request, 'El nombre de la tarjeta no puede superar 80 caracteres.')
        elif TarjetaGasolina.objects.filter(nombre__iexact=nombre).exists():
            messages.error(request, f'Ya existe una tarjeta con el nombre {nombre}.')
        else:
            TarjetaGasolina.objects.create(nombre=nombre)
            messages.success(request, f'{nombre} fue agregada correctamente.')
            return modal_saved_or_redirect(request, 'app_admin:recursos_viaje')

    return render(request, 'admin/vehiculos/tarjetas_gasolina.html', {
        'tarjetas': TarjetaGasolina.objects.order_by('id'),
    })


def _funciones_vehiculo_desde_post(request):
    funciones = request.POST.getlist('funciones_vehiculares') or request.POST.getlist('funcion_vehicular')
    permitidas = set(FUNCIONES_VEHICULARES.keys())
    limpias = []
    for funcion in funciones:
        clave = (funcion or '').strip()
        if clave and clave in permitidas and clave not in limpias:
            limpias.append(clave)
    return limpias


def _funciones_vehiculo_seleccionadas(request, vehiculo=None):
    if request.method == 'POST':
        return _funciones_vehiculo_desde_post(request)
    if vehiculo and getattr(vehiculo, 'pk', None):
        return vehiculo.funciones_asignadas()
    return []


def _datos_caja_desde_post(request, tipo_vehiculo):
    tipo = tipo_vehiculo.strip().upper().replace('Á', 'A')
    if tipo in ('SEDAN', 'HATCHBACK'):
        return False, None, None, None
    return (
        request.POST.get('tiene_caja') in ('1', 'on', 'true'),
        request.POST.get('caja_largo') or None,
        request.POST.get('caja_ancho') or None,
        request.POST.get('caja_alto') or None,
    )


def _creditos_modelo_3d_desde_post(request):
    """Normaliza los datos opcionales de atribución del modelo tridimensional."""
    campos = (
        'credito_modelo_3d_url',
        'credito_autor_3d_url',
        'credito_plataforma_3d_url',
        'credito_licencia_3d',
        'credito_modificaciones_3d',
    )
    return {campo: request.POST.get(campo, '').strip() or None for campo in campos}


@login_required
def vehiculo_create(request):
    empresas = Empresa.objects.filter(activo=True).order_by('nombre')
    estados = ['DISPONIBLE', 'EN_USO', 'EN_MANTENIMIENTO', 'BAJA']
    
    funciones_vehiculares = FUNCIONES_VEHICULARES
    
    if request.method == 'POST':
        vehicle_photos = request.FILES.getlist('fotos_vehiculo')
        placas = request.POST.get('placas', '').strip()
        empresa_id = request.POST.get('empresa_propietaria_id')
        marca = request.POST.get('marca', '').strip()
        nombre_vehiculo = request.POST.get('nombre_vehiculo', '').strip()
        tipo_vehiculo = request.POST.get('tipo_vehiculo', '').strip()
        funciones_vehiculo = _funciones_vehiculo_desde_post(request)
        color = request.POST.get('color', '').strip()
        numero_serie = request.POST.get('numero_serie', '').strip()
        kilometraje_actual, kilometraje_error = parse_limited_non_negative_int(request.POST.get('kilometraje_actual'), 'El kilometraje actual')
        combustible_actual, combustible_error = parse_limited_non_negative_int(request.POST.get('combustible_actual'), 'El combustible actual', default=100, max_value=100)
        tipo_combustible = request.POST.get('tipo_combustible', '').strip()
        if tipo_combustible not in dict(Vehiculo.TIPOS_COMBUSTIBLE):
            combustible_error = 'Selecciona un tipo de combustible: Magna, Premium o Diésel.'
        try:
            anio_vehiculo = int(request.POST.get('anio', ''))
            numero_cilindros = int(request.POST.get('numero_cilindros', ''))
            if not 1886 <= anio_vehiculo <= timezone.localdate().year + 1:
                raise ValueError
            if not 1 <= numero_cilindros <= 32:
                raise ValueError
        except (ValueError, TypeError):
            combustible_error = f'Captura un año entre 1886 y {timezone.localdate().year + 1}, y un número de cilindros entre 1 y 32.'
        photos_error = validate_vehicle_photos(vehicle_photos)
        if kilometraje_error or combustible_error or photos_error:
            for error in (kilometraje_error, combustible_error, photos_error):
                if error:
                    messages.error(request, error)
            return render(request, 'admin/vehiculos/create.html', {
                'vehiculo': Vehiculo(), 'empresas': empresas, 'estados': estados, 'funcionesVehiculares': funciones_vehiculares, 'selectedFunciones': funciones_vehiculo
            })
        derecho_vehicular_anual = request.POST.get('derecho_vehicular_anual') or None
        descripcion = request.POST.get('descripcion', '').strip()
        
        tiene_caja, caja_largo, caja_ancho, caja_alto = _datos_caja_desde_post(request, tipo_vehiculo)
        estado = request.POST.get('estado', 'DISPONIBLE')

        
        if not placas or not empresa_id or not funciones_vehiculo:
            messages.error(request, 'Las placas, la empresa propietaria y al menos una funcion vehicular son obligatorias.')
            return render(request, 'admin/vehiculos/create.html', {
                'vehiculo': Vehiculo(), 'empresas': empresas, 'estados': estados, 'funcionesVehiculares': funciones_vehiculares, 'selectedFunciones': funciones_vehiculo
            })
        modelo_3d_file = request.FILES.get('modelo_3d')
        modelo_3d_path = None
        modelo_3d_tablet_path = None
        modelo_3d_warning = ''
        if modelo_3d_file:
            try:
                modelo_3d_path, modelo_3d_tablet_path, modelo_3d_warning = guardar_modelo_3d(modelo_3d_file)
            except ValueError as exc:
                messages.error(request, str(exc))
                return render(request, 'admin/vehiculos/create.html', {
                    'vehiculo': Vehiculo(), 'empresas': empresas, 'estados': estados, 'funcionesVehiculares': funciones_vehiculares, 'selectedFunciones': funciones_vehiculo
                })
                    
        vehiculo = Vehiculo.objects.create(
            empresa_propietaria_id=empresa_id,
            placas=placas,
            marca=marca or None,
            nombre_vehiculo=nombre_vehiculo or None,
            tipo_vehiculo=tipo_vehiculo or None,
            funcion_vehicular=funciones_vehiculo[0] if funciones_vehiculo else None,
            funciones_vehiculares=funciones_vehiculo,
            color=color or None,
            numero_serie=numero_serie or None,
            kilometraje_actual=kilometraje_actual,
            combustible_actual=combustible_actual,
            tipo_combustible=tipo_combustible,
            anio=anio_vehiculo,
            numero_cilindros=numero_cilindros,
            derecho_vehicular_anual=derecho_vehicular_anual,
            descripcion=descripcion or None,
            tiene_caja=tiene_caja,
            caja_largo=caja_largo,
            caja_ancho=caja_ancho,
            caja_alto=caja_alto,
            estado=estado,


            modelo_3d=modelo_3d_path,
            modelo_3d_tablet=modelo_3d_tablet_path,
            **_creditos_modelo_3d_desde_post(request),
        )
        save_vehicle_photos(vehiculo, vehicle_photos)
        try:
            ensure_vehicle_annual_verification(vehiculo)
        except ValueError:
            messages.warning(
                request,
                'El vehículo se guardó, pero no se creó su verificación porque la placa no contiene una terminación numérica.',
            )
        if modelo_3d_warning:
            messages.warning(request, f'Vehículo guardado. {modelo_3d_warning} Tablet utilizará el archivo original.')
        
        messages.success(request, 'Vehículo creado correctamente.')
        return modal_saved_or_redirect(request, 'app_admin:vehiculos_list')
        
    return render(request, 'admin/vehiculos/create.html', {
        'vehiculo': Vehiculo(),
        'empresas': empresas,
        'estados': estados,
        'funcionesVehiculares': funciones_vehiculares,
        'selectedFunciones': _funciones_vehiculo_seleccionadas(request)
    })

@login_required
def vehiculo_detail(request, id):
    vehiculo = get_object_or_404(Vehiculo.objects.select_related('empresa_propietaria').prefetch_related('fotos'), pk=id)
    incidencias_atendidas = (
        OperacionEvidencia.objects
        .select_related('operacion_vehicular', 'operacion_vehicular__vehiculo')
        .filter(
            operacion_vehicular__vehiculo_id=vehiculo.id,
            estado=OperacionEvidencia.ESTADO_ATENDIDA,
        )
        .order_by('-atendida_en', '-capturada_en', '-created_at')[:30]
    )
    return render(request, 'admin/vehiculos/show.html', {
        'vehiculo': vehiculo,
        'incidenciasAtendidas': incidencias_atendidas,
        'mediaUrl': settings.MEDIA_URL,
    })

@login_required
def vehiculo_edit(request, id):
    vehiculo = get_object_or_404(Vehiculo.objects.prefetch_related('fotos'), pk=id)
    empresas = Empresa.objects.filter(activo=True).order_by('nombre')
    estados = ['DISPONIBLE', 'EN_USO', 'EN_MANTENIMIENTO', 'BAJA']
    
    funciones_vehiculares = FUNCIONES_VEHICULARES
    
    if request.method == 'POST':
        vehicle_photos = request.FILES.getlist('fotos_vehiculo')
        remove_photo_ids = request.POST.getlist('eliminar_fotos')
        placas = request.POST.get('placas', '').strip()
        empresa_id = request.POST.get('empresa_propietaria_id')
        marca = request.POST.get('marca', '').strip()
        nombre_vehiculo = request.POST.get('nombre_vehiculo', '').strip()
        tipo_vehiculo = request.POST.get('tipo_vehiculo', '').strip()
        funciones_vehiculo = _funciones_vehiculo_desde_post(request)
        color = request.POST.get('color', '').strip()
        numero_serie = request.POST.get('numero_serie', '').strip()
        kilometraje_actual, kilometraje_error = parse_limited_non_negative_int(request.POST.get('kilometraje_actual'), 'El kilometraje actual')
        combustible_actual, combustible_error = parse_limited_non_negative_int(request.POST.get('combustible_actual'), 'El combustible actual', default=100, max_value=100)
        tipo_combustible = request.POST.get('tipo_combustible', '').strip()
        if tipo_combustible not in dict(Vehiculo.TIPOS_COMBUSTIBLE):
            combustible_error = 'Selecciona un tipo de combustible: Magna, Premium o Diésel.'
        try:
            anio_vehiculo = int(request.POST.get('anio', ''))
            numero_cilindros = int(request.POST.get('numero_cilindros', ''))
            if not 1886 <= anio_vehiculo <= timezone.localdate().year + 1:
                raise ValueError
            if not 1 <= numero_cilindros <= 32:
                raise ValueError
        except (ValueError, TypeError):
            combustible_error = f'Captura un año entre 1886 y {timezone.localdate().year + 1}, y un número de cilindros entre 1 y 32.'
        remaining_photo_count = vehiculo.fotos.exclude(id__in=remove_photo_ids).count()
        photos_error = validate_vehicle_photos(vehicle_photos, remaining_photo_count)
        if kilometraje_error or combustible_error or photos_error:
            for error in (kilometraje_error, combustible_error, photos_error):
                if error:
                    messages.error(request, error)
            return render(request, 'admin/vehiculos/edit.html', {
                'vehiculo': vehiculo, 'empresas': empresas, 'estados': estados, 'funcionesVehiculares': funciones_vehiculares, 'selectedFunciones': funciones_vehiculo
            })
        derecho_vehicular_anual = request.POST.get('derecho_vehicular_anual') or None
        descripcion = request.POST.get('descripcion', '').strip()
        
        tiene_caja, caja_largo, caja_ancho, caja_alto = _datos_caja_desde_post(request, tipo_vehiculo)
        estado = request.POST.get('estado', 'DISPONIBLE')

        
        if not placas or not empresa_id or not funciones_vehiculo:
            messages.error(request, 'Las placas, la empresa propietaria y al menos una funcion vehicular son obligatorias.')
            return render(request, 'admin/vehiculos/edit.html', {
                'vehiculo': vehiculo, 'empresas': empresas, 'estados': estados, 'funcionesVehiculares': funciones_vehiculares, 'selectedFunciones': funciones_vehiculo
            })
        modelo_3d_file = request.FILES.get('modelo_3d')
        if modelo_3d_file:
            try:
                modelo_original, modelo_tablet, modelo_3d_warning = guardar_modelo_3d(modelo_3d_file, vehiculo=vehiculo)
                vehiculo.modelo_3d = modelo_original
                vehiculo.modelo_3d_tablet = modelo_tablet
            except ValueError as exc:
                messages.error(request, str(exc))
                return render(request, 'admin/vehiculos/edit.html', {
                    'vehiculo': vehiculo, 'empresas': empresas, 'estados': estados, 'funcionesVehiculares': funciones_vehiculares, 'selectedFunciones': funciones_vehiculo
                })
            if modelo_3d_warning:
                messages.warning(request, f'Modelo original guardado. {modelo_3d_warning} Tablet utilizará el archivo original.')
            
        vehiculo.empresa_propietaria_id = empresa_id
        vehiculo.placas = placas
        vehiculo.marca = marca or None
        vehiculo.nombre_vehiculo = nombre_vehiculo or None
        vehiculo.tipo_vehiculo = tipo_vehiculo or None
        vehiculo.funcion_vehicular = funciones_vehiculo[0] if funciones_vehiculo else None
        vehiculo.funciones_vehiculares = funciones_vehiculo
        vehiculo.color = color or None
        vehiculo.numero_serie = numero_serie or None
        vehiculo.kilometraje_actual = kilometraje_actual
        vehiculo.combustible_actual = combustible_actual
        vehiculo.tipo_combustible = tipo_combustible
        vehiculo.anio = anio_vehiculo
        vehiculo.numero_cilindros = numero_cilindros
        vehiculo.derecho_vehicular_anual = derecho_vehicular_anual
        vehiculo.descripcion = descripcion or None
        vehiculo.tiene_caja = tiene_caja
        vehiculo.caja_largo = caja_largo
        vehiculo.caja_ancho = caja_ancho
        vehiculo.caja_alto = caja_alto
        vehiculo.estado = estado

        for campo, valor in _creditos_modelo_3d_desde_post(request).items():
            setattr(vehiculo, campo, valor)

        vehiculo.save()
        for photo in vehiculo.fotos.filter(id__in=remove_photo_ids):
            photo.archivo.delete(save=False)
            photo.delete()
        save_vehicle_photos(vehiculo, vehicle_photos)
        
        messages.success(request, 'Vehículo actualizado correctamente.')
        return modal_saved_or_redirect(request, 'app_admin:vehiculos_list')
        
    return render(request, 'admin/vehiculos/edit.html', {
        'vehiculo': vehiculo,
        'empresas': empresas,
        'estados': estados,
        'funcionesVehiculares': funciones_vehiculares,
        'selectedFunciones': _funciones_vehiculo_seleccionadas(request, vehiculo)
    })

@login_required
def vehiculo_delete(request, id):
    vehiculo = get_object_or_404(Vehiculo, pk=id)
    vehiculo.estado = 'BAJA' if vehiculo.estado != 'BAJA' else 'DISPONIBLE'
    vehiculo.save()
    messages.success(request, 'Estado del vehículo actualizado correctamente.')
    return redirect('app_admin:vehiculos_list')


@login_required
@require_POST
def vehiculo_destroy(request, id):
    vehiculo = get_object_or_404(Vehiculo.objects.prefetch_related('fotos'), pk=id)
    archivos = {
        ruta for ruta in (
            vehiculo.modelo_3d,
            vehiculo.modelo_3d_tablet,
            *(foto.archivo.name for foto in vehiculo.fotos.all()),
        ) if ruta
    }
    try:
        vehiculo.delete()
    except ProtectedError:
        messages.error(
            request,
            'No se puede eliminar el vehículo porque tiene movimientos registrados. Puedes dejarlo en Baja para conservar su historial.',
        )
    else:
        for ruta in archivos:
            _delete_media_path(ruta)
        messages.success(request, 'Vehículo eliminado definitivamente.')
    return redirect('app_admin:vehiculos_list')

# =========================================================
# CRUD Servicios Vehiculares
# =========================================================
def _es_capturista_servicios(request):
    return getattr(request.user, 'rol', None) == 'CAPTURA_SERVICIOS'


def _servicio_form_context(request, servicio, vehiculos):
    restricted = _es_capturista_servicios(request)
    categories = tuple(
        item for item in ServicioVehicular.CATEGORIAS
        if not restricted or item[0] != ServicioVehicular.CATEGORIA_MOTOR_AFINACION
    )
    return {
        'servicio': servicio,
        'vehiculos': vehiculos,
        'categoriasServicio': categories,
        'capturaServiciosRestringida': restricted,
    }


@login_required
def servicio_list(request):
    servicios_qs = ServicioVehicular.objects.select_related('vehiculo').order_by('-fecha_servicio_realizado', '-id')

    ultimos_por_vehiculo = latest_services_by_vehicle()
    alertas_servicio = service_alerts()

    # El color de la tarjeta por unidad depende exclusivamente de su registro
    # mas reciente de Motor/Afinacion. Las demas categorias solo forman parte
    # del historial y de los totales.
    afinacion_por_vehiculo = {}
    afinaciones = servicios_qs.filter(categoria=ServicioVehicular.CATEGORIA_MOTOR_AFINACION)
    for afinacion in afinaciones:
        if afinacion.vehiculo_id in afinacion_por_vehiculo:
            continue
        if afinacion.vencidoPorKilometraje() or afinacion.vencidoPorTiempo():
            estado = 'vencido'
        elif afinacion.requiereAtencion():
            estado = 'atencion'
        else:
            estado = 'al_dia'
        afinacion_por_vehiculo[afinacion.vehiculo_id] = estado

    resumen_por_vehiculo = {
        item['vehiculo_id']: item
        for item in servicios_qs.values('vehiculo_id').annotate(
            total_servicios=Count('id'),
            total_gasto=Sum('costo_con_iva'),
        )
    }
    for servicio in ultimos_por_vehiculo.values():
        resumen = resumen_por_vehiculo.get(servicio.vehiculo_id, {})
        servicio.resumen_total_servicios = resumen.get('total_servicios', 0)
        servicio.resumen_total_gasto = resumen.get('total_gasto') or Decimal('0')
        servicio.estado_motor_afinacion = afinacion_por_vehiculo.get(servicio.vehiculo_id, 'sin_afinacion')
    
    vigentes = list(ultimos_por_vehiculo.values())
    paginator = Paginator(vigentes, 15)
    servicios = paginator.get_page(request.GET.get('page'))
    for servicio in servicios:
        servicio.es_referencia_vigente = True
    servicios_vigentes = list(servicios)
    servicios_vigentes_total = len(ultimos_por_vehiculo)
    servicios_historial_total = servicios_qs.count()
    
    return render(request, 'admin/servicios/list.html', {
        'servicios': servicios,
        'serviciosVigentes': servicios_vigentes,
        'alertasServicio': alertas_servicio,
        'metricas': {
            'alertas_servicio': len(alertas_servicio),
            'total': servicios_qs.count(),
            'vigentes': servicios_vigentes_total,
            'historial': servicios_historial_total,
        },
        'capturaServiciosRestringida': _es_capturista_servicios(request),
    })

@login_required
def servicio_historial(request, vehiculo_id):
    vehiculo_base = get_object_or_404(Vehiculo, pk=vehiculo_id)
    vehiculos = Vehiculo.objects.order_by('nombre_vehiculo', 'placas')
    try:
        vehiculo_seleccionado = int(request.GET.get('vehiculo', vehiculo_id))
    except (TypeError, ValueError):
        vehiculo_seleccionado = vehiculo_id
    vehiculo = vehiculos.filter(pk=vehiculo_seleccionado).first() or vehiculo_base
    vehiculo_seleccionado = vehiculo.pk
    registros = ServicioVehicular.objects.filter(vehiculo=vehiculo).order_by('-fecha_servicio_realizado', '-id')
    ultimo = registros.first()
    anteriores = registros

    anios = list(
        anteriores.exclude(fecha_servicio_realizado__isnull=True)
        .dates('fecha_servicio_realizado', 'year', order='DESC')
    )
    anios = [fecha.year for fecha in anios]
    anio = request.GET.get('anio', '').strip()
    mes = request.GET.get('mes', '').strip()
    try:
        anio_seleccionado = int(anio) if anio else None
    except (TypeError, ValueError):
        anio_seleccionado = None
    try:
        mes_seleccionado = int(mes) if mes else None
    except (TypeError, ValueError):
        mes_seleccionado = None

    if anio_seleccionado not in anios:
        anio_seleccionado = None
    if mes_seleccionado not in range(1, 13):
        mes_seleccionado = None

    filtrados = anteriores
    if anio_seleccionado:
        filtrados = filtrados.filter(fecha_servicio_realizado__year=anio_seleccionado)
    if mes_seleccionado:
        filtrados = filtrados.filter(fecha_servicio_realizado__month=mes_seleccionado)

    resumen = filtrados.aggregate(total_servicios=Count('id'), total_gasto=Sum('costo_con_iva'))
    filtros_query = urlencode({
        key: value for key, value in (
            ('anio', anio_seleccionado), ('mes', mes_seleccionado),
            ('vehiculo', vehiculo_seleccionado),
        ) if value
    })
    return render(request, 'admin/servicios/historial.html', {
        'vehiculo': vehiculo, 'ultimo': ultimo,
        'historial': Paginator(filtrados, 15).get_page(request.GET.get('page')),
        'anios': anios,
        'meses': list(enumerate((
            'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
            'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
        ), 1)),
        'anio_seleccionado': anio_seleccionado,
        'mes_seleccionado': mes_seleccionado,
        'vehiculos': vehiculos,
        'vehiculo_seleccionado': vehiculo_seleccionado,
        'resumen_periodo': resumen,
        'filtros_query': filtros_query,
    })


@login_required
def servicio_pdf(request, id):
    servicio = get_object_or_404(ServicioVehicular.objects.select_related('vehiculo'), pk=id)
    return service_pdf_response(servicio)


def _servicio_analisis_context(request, ignore_filters=False):
    hoy = timezone.localdate()
    anio_param = '' if ignore_filters else request.GET.get('anio', str(hoy.year)).strip()
    mes_param = '' if ignore_filters else request.GET.get('mes', str(hoy.month)).strip()
    try:
        anio = int(anio_param) if anio_param else None
    except (TypeError, ValueError):
        anio = hoy.year
    try:
        mes = int(mes_param) if mes_param else None
    except (TypeError, ValueError):
        mes = hoy.month
    if mes is not None and mes not in range(1, 13):
        mes = hoy.month
    categoria = '' if ignore_filters else request.GET.get('categoria', '').strip().upper()
    categorias_validas = dict(ServicioVehicular.CATEGORIAS)
    if categoria not in categorias_validas:
        categoria = ''
    base = ServicioVehicular.objects.all()
    if anio is not None:
        base = base.filter(fecha_servicio_realizado__year=anio)
    if mes is not None:
        base = base.filter(fecha_servicio_realizado__month=mes)
    if categoria:
        base = base.filter(categoria=categoria)

    por_categoria = list(base.values('categoria').annotate(total=Sum('costo_con_iva'), servicios=Count('id')).order_by('-total'))
    por_vehiculo = list(base.values('vehiculo_id', 'vehiculo__placas', 'vehiculo__nombre_vehiculo').annotate(total=Sum('costo_con_iva'), servicios=Count('id')).order_by('-total'))
    nombres_meses = ('Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre')
    max_categoria = max((item['total'] or 0 for item in por_categoria), default=0)
    max_vehiculo = max((item['total'] or 0 for item in por_vehiculo), default=0)
    for item in por_categoria:
        item['nombre'] = categorias_validas.get(item['categoria'], 'Accesorios')
        item['porcentaje'] = round(float((item['total'] or 0) / max_categoria * 100), 2) if max_categoria else 0
    for item in por_vehiculo:
        item['nombre'] = item['vehiculo__nombre_vehiculo'] or item['vehiculo__placas']
        item['porcentaje'] = round(float((item['total'] or 0) / max_vehiculo * 100), 2) if max_vehiculo else 0

    gasto_por_vehiculo = {item['vehiculo_id']: item['total'] or 0 for item in por_vehiculo}
    vehiculos = list(Vehiculo.objects.order_by('placas'))
    max_gasto_vehiculo = max(gasto_por_vehiculo.values(), default=0)
    grafica_vehiculos = []
    for vehiculo in vehiculos:
        total_vehiculo = gasto_por_vehiculo.get(vehiculo.id, 0)
        grafica_vehiculos.append({
            'id': vehiculo.id,
            'nombre': vehiculo.nombre_vehiculo or vehiculo.placas,
            'placas': vehiculo.placas,
            'total': total_vehiculo,
            'porcentaje': round(float(total_vehiculo / max_gasto_vehiculo * 100), 2) if max_gasto_vehiculo else 0,
        })

    lideres = []
    comparacion = ServicioVehicular.objects.all()
    if anio is not None:
        comparacion = comparacion.filter(fecha_servicio_realizado__year=anio)
    if mes is not None:
        comparacion = comparacion.filter(fecha_servicio_realizado__month=mes)
    for codigo, nombre in ServicioVehicular.CATEGORIAS:
        lider = comparacion.filter(categoria=codigo).values('vehiculo__placas', 'vehiculo__nombre_vehiculo').annotate(total=Sum('costo_con_iva')).order_by('-total').first()
        if lider:
            lideres.append({'categoria': nombre, 'vehiculo': lider['vehiculo__nombre_vehiculo'] or lider['vehiculo__placas'], 'placas': lider['vehiculo__placas'], 'total': lider['total'] or 0})

    total = sum((item['total'] or 0 for item in por_categoria), 0)
    anios_registrados = ServicioVehicular.objects.exclude(fecha_servicio_realizado=None).dates('fecha_servicio_realizado', 'year', order='DESC')
    anios = sorted({fecha.year for fecha in anios_registrados} | {hoy.year} | ({anio} if anio else set()), reverse=True)
    periodo_partes = []
    if mes is not None:
        periodo_partes.append(nombres_meses[mes - 1])
    if anio is not None:
        periodo_partes.append(str(anio))
    periodo_nombre = ' '.join(periodo_partes) if periodo_partes else 'Todos los periodos'
    return {
        'anio': anio, 'mes': mes, 'periodo_nombre': periodo_nombre, 'categoria': categoria,
        'categorias': ServicioVehicular.CATEGORIAS,
        'anios': anios, 'meses': list(enumerate(nombres_meses, 1)),
        'por_categoria': por_categoria, 'por_vehiculo': por_vehiculo,
        'grafica_vehiculos': grafica_vehiculos,
        'lideres': lideres, 'total_gasto': total, 'total_servicios': base.count(),
        'max_gasto_vehiculo': max_gasto_vehiculo,
        'servicios_exportacion': base.select_related('vehiculo', 'vehiculo__empresa_propietaria').order_by('-fecha_servicio_realizado', '-id'),
    }


@login_required
def servicio_analisis(request):
    return render(request, 'admin/servicios/analisis.html', _servicio_analisis_context(request))


@login_required
def servicio_analisis_pdf(request):
    return service_analysis_pdf_response(_servicio_analisis_context(request, ignore_filters=True))


@login_required
def servicio_analisis_excel(request):
    return service_analysis_xlsx_response(_servicio_analisis_context(request, ignore_filters=True))


@login_required
def servicio_create(request):
    vehiculos = Vehiculo.objects.filter(estado__in=['DISPONIBLE', 'EN_USO', 'EN_MANTENIMIENTO']).order_by('nombre_vehiculo')
    captura_restringida = _es_capturista_servicios(request)
    
    if request.method == 'POST':
        vehiculo_id = request.POST.get('vehiculo_id')
        categoria = request.POST.get('categoria', '').strip().upper()
        fecha_inspeccion = request.POST.get('fecha_inspeccion') or None
        dia = request.POST.get('dia', '').strip()
        personal_reporta_falla = request.POST.get('personal_reporta_falla', '').strip()
        kilometraje = request.POST.get('kilometraje') or None
        servicio_mecanico = request.POST.get('servicio_mecanico', '').strip()
        folio = request.POST.get('folio', '').strip()
        folio_fiscal = request.POST.get('folio_fiscal', '').strip()
        servicio_realizado_reportado = request.POST.get('servicio_realizado_reportado', '').strip()
        servicio_realizado_reportado = servicio_realizado_reportado or servicio_mecanico or 'Servicio vehicular registrado'
        observaciones_pendientes = request.POST.get('observaciones_pendientes', '').strip()
        costo_con_iva = request.POST.get('costo_con_iva') or None
        fecha_servicio_realizado = request.POST.get('fecha_servicio_realizado') or None
        proximo_servicio_km = request.POST.get('proximo_servicio_km') or None
        proximo_servicio_fecha = request.POST.get('proximo_servicio_fecha') or None
        proximo_servicio_tiempo_notas = request.POST.get('proximo_servicio_tiempo_notas', '').strip()
        atiende_kilometraje = request.POST.get('atiende_kilometraje') in ('1', 'on', 'true')
        atiende_tiempo = request.POST.get('atiende_tiempo') in ('1', 'on', 'true')
        proveedor = request.POST.get('proveedor', '').strip()
        
        categoria_valida = categoria in dict(ServicioVehicular.CATEGORIAS)
        categoria_permitida = not (
            captura_restringida and categoria == ServicioVehicular.CATEGORIA_MOTOR_AFINACION
        )
        if not vehiculo_id or not fecha_servicio_realizado or not categoria_valida or not categoria_permitida:
            if not categoria_permitida:
                messages.error(request, 'Este perfil no puede registrar servicios de Motor/Afinación.')
            else:
                messages.error(request, 'El vehículo, la categoría y la fecha de realización son obligatorios.')
            return render(request, 'admin/servicios/create.html', _servicio_form_context(request, ServicioVehicular(), vehiculos))
            
        vehiculo = Vehiculo.objects.filter(pk=vehiculo_id).first()
        if not vehiculo:
            messages.error(request, 'Selecciona un vehiculo valido.')
            return render(request, 'admin/servicios/create.html', _servicio_form_context(request, ServicioVehicular(), vehiculos))

        es_afinacion = categoria == ServicioVehicular.CATEGORIA_MOTOR_AFINACION
        if captura_restringida:
            kilometraje = None
            folio = ''
            folio_fiscal = ''
        if not es_afinacion:
            proximo_servicio_km = None
            proximo_servicio_fecha = None
            proximo_servicio_tiempo_notas = ''
            atiende_kilometraje = False
            atiende_tiempo = False

        fecha_inspeccion = fecha_inspeccion or fecha_servicio_realizado
        personal_reporta_falla = personal_reporta_falla or 'No especificado'
        servicio_mecanico = servicio_mecanico or servicio_realizado_reportado or 'Servicio vehicular'
        servicio_realizado_reportado = servicio_realizado_reportado or servicio_mecanico
        if not captura_restringida:
            kilometraje = kilometraje or getattr(vehiculo, 'kilometraje_actual', 0) or 0
        costo_con_iva = costo_con_iva or '0'
        proveedor = proveedor or 'No especificado'
        if proximo_servicio_tiempo_notas:
            observaciones_pendientes = (
                f"{observaciones_pendientes}\n{proximo_servicio_tiempo_notas}"
                if observaciones_pendientes else proximo_servicio_tiempo_notas
            )

        ServicioVehicular.objects.create(
            vehiculo_id=vehiculo_id,
            categoria=categoria,
            fecha_inspeccion=fecha_inspeccion,
            dia=dia or None,
            personal_reporta_falla=personal_reporta_falla,
            kilometraje=int(kilometraje) if kilometraje is not None else None,
            servicio_mecanico=servicio_mecanico,
            folio=folio or None,
            folio_fiscal=folio_fiscal or None,
            servicio_realizado_reportado=servicio_realizado_reportado,
            observaciones_pendientes=observaciones_pendientes or None,
            costo_con_iva=costo_con_iva,
            fecha_servicio_realizado=fecha_servicio_realizado,
            proximo_servicio_km=int(proximo_servicio_km) if proximo_servicio_km else None,
            proximo_servicio_fecha=proximo_servicio_fecha,
            proximo_servicio_tiempo_notas=proximo_servicio_tiempo_notas or None,
            atiende_kilometraje=atiende_kilometraje,
            atiende_tiempo=atiende_tiempo,
            proveedor=proveedor
        )
        kilometraje_registrado = int(kilometraje) if kilometraje is not None else None
        if kilometraje_registrado is not None and kilometraje_registrado > int(vehiculo.kilometraje_actual or 0):
            vehiculo.kilometraje_actual = kilometraje_registrado
            vehiculo.save(update_fields=['kilometraje_actual', 'updated_at'])
        
        messages.success(request, 'Servicio vehicular registrado correctamente.')
        return modal_saved_or_redirect(request, 'app_admin:servicios_list')
        
    servicio_inicial = ServicioVehicular()
    from_service_id = request.GET.get('from_service')
    if from_service_id:
        ultimo_servicio = ServicioVehicular.objects.filter(pk=from_service_id).select_related('vehiculo').first()
        if ultimo_servicio:
            servicio_inicial.vehiculo = ultimo_servicio.vehiculo
            servicio_inicial.fecha_inspeccion = timezone.localdate()
            servicio_inicial.kilometraje = ultimo_servicio.vehiculo.kilometraje_actual
            servicio_inicial.proveedor = ultimo_servicio.proveedor
            servicio_inicial.categoria = ultimo_servicio.categoria
            messages.info(request, 'Se creara un nuevo servicio para atender esta alerta. El registro anterior quedara como historial.')

    return render(request, 'admin/servicios/create.html', _servicio_form_context(request, servicio_inicial, vehiculos))

@login_required
def servicio_edit(request, id):
    servicio = get_object_or_404(ServicioVehicular, pk=id)
    vehiculos = Vehiculo.objects.filter(estado__in=['DISPONIBLE', 'EN_USO', 'EN_MANTENIMIENTO']).order_by('nombre_vehiculo')
    
    if request.method == 'POST':
        vehiculo_id = request.POST.get('vehiculo_id')
        categoria = request.POST.get('categoria', '').strip().upper()
        fecha_inspeccion = request.POST.get('fecha_inspeccion') or None
        dia = request.POST.get('dia', '').strip()
        personal_reporta_falla = request.POST.get('personal_reporta_falla', '').strip()
        kilometraje = request.POST.get('kilometraje') or None
        servicio_mecanico = request.POST.get('servicio_mecanico', '').strip()
        folio = request.POST.get('folio', '').strip()
        folio_fiscal = request.POST.get('folio_fiscal', '').strip()
        servicio_realizado_reportado = request.POST.get('servicio_realizado_reportado', '').strip()
        servicio_realizado_reportado = servicio_realizado_reportado or servicio_mecanico or 'Servicio vehicular registrado'
        observaciones_pendientes = request.POST.get('observaciones_pendientes', '').strip()
        costo_con_iva = request.POST.get('costo_con_iva') or None
        fecha_servicio_realizado = request.POST.get('fecha_servicio_realizado') or None
        proximo_servicio_km = request.POST.get('proximo_servicio_km') or None
        proximo_servicio_fecha = request.POST.get('proximo_servicio_fecha') or None
        proximo_servicio_tiempo_notas = request.POST.get('proximo_servicio_tiempo_notas', '').strip()
        atiende_kilometraje = request.POST.get('atiende_kilometraje') in ('1', 'on', 'true')
        atiende_tiempo = request.POST.get('atiende_tiempo') in ('1', 'on', 'true')
        proveedor = request.POST.get('proveedor', '').strip()
        
        if not vehiculo_id or not fecha_servicio_realizado or categoria not in dict(ServicioVehicular.CATEGORIAS):
            messages.error(request, 'El vehículo, la categoría y la fecha de realización son obligatorios.')
            return render(request, 'admin/servicios/edit.html', _servicio_form_context(request, servicio, vehiculos))
            
        vehiculo = Vehiculo.objects.filter(pk=vehiculo_id).first()
        if not vehiculo:
            messages.error(request, 'Selecciona un vehiculo valido.')
            return render(request, 'admin/servicios/edit.html', _servicio_form_context(request, servicio, vehiculos))

        if categoria != ServicioVehicular.CATEGORIA_MOTOR_AFINACION:
            proximo_servicio_km = None
            proximo_servicio_fecha = None
            proximo_servicio_tiempo_notas = ''
            atiende_kilometraje = False
            atiende_tiempo = False

        fecha_inspeccion = fecha_inspeccion or fecha_servicio_realizado
        personal_reporta_falla = personal_reporta_falla or 'No especificado'
        servicio_mecanico = servicio_mecanico or servicio_realizado_reportado or 'Servicio vehicular'
        servicio_realizado_reportado = servicio_realizado_reportado or servicio_mecanico
        kilometraje = kilometraje or getattr(vehiculo, 'kilometraje_actual', 0) or 0
        costo_con_iva = costo_con_iva or '0'
        proveedor = proveedor or 'No especificado'
        if proximo_servicio_tiempo_notas:
            observaciones_pendientes = (
                f"{observaciones_pendientes}\n{proximo_servicio_tiempo_notas}"
                if observaciones_pendientes else proximo_servicio_tiempo_notas
            )

        servicio.vehiculo_id = vehiculo_id
        servicio.categoria = categoria
        servicio.fecha_inspeccion = fecha_inspeccion
        servicio.dia = dia or None
        servicio.personal_reporta_falla = personal_reporta_falla
        servicio.kilometraje = int(kilometraje)
        servicio.servicio_mecanico = servicio_mecanico
        servicio.folio = folio or None
        servicio.folio_fiscal = folio_fiscal or None
        servicio.servicio_realizado_reportado = servicio_realizado_reportado
        servicio.observaciones_pendientes = observaciones_pendientes or None
        servicio.costo_con_iva = costo_con_iva
        servicio.fecha_servicio_realizado = fecha_servicio_realizado
        servicio.proximo_servicio_km = int(proximo_servicio_km) if proximo_servicio_km else None
        servicio.proximo_servicio_fecha = proximo_servicio_fecha
        servicio.proximo_servicio_tiempo_notas = proximo_servicio_tiempo_notas or None
        servicio.atiende_kilometraje = atiende_kilometraje
        servicio.atiende_tiempo = atiende_tiempo
        servicio.proveedor = proveedor
        servicio.save()
        kilometraje_registrado = int(kilometraje)
        if kilometraje_registrado > int(vehiculo.kilometraje_actual or 0):
            vehiculo.kilometraje_actual = kilometraje_registrado
            vehiculo.save(update_fields=['kilometraje_actual', 'updated_at'])
        
        messages.success(request, 'Servicio vehicular actualizado correctamente.')
        return modal_saved_or_redirect(request, 'app_admin:servicios_list')
        
    return render(request, 'admin/servicios/edit.html', _servicio_form_context(request, servicio, vehiculos))

@login_required
def servicio_detail(request, id):
    servicio = get_object_or_404(ServicioVehicular.objects.select_related('vehiculo'), pk=id)
    ultimo = ServicioVehicular.objects.filter(
        vehiculo_id=servicio.vehiculo_id
    ).order_by('-fecha_servicio_realizado', '-id').first()
    servicio.es_referencia_vigente = bool(ultimo and ultimo.id == servicio.id)
    servicio.siguiente_servicio = ServicioVehicular.objects.filter(
        vehiculo_id=servicio.vehiculo_id
    ).filter(
        Q(fecha_servicio_realizado__gt=servicio.fecha_servicio_realizado) |
        Q(fecha_servicio_realizado=servicio.fecha_servicio_realizado, id__gt=servicio.id)
    ).order_by('fecha_servicio_realizado', 'id').first()
    return render(request, 'admin/servicios/show.html', {'servicio': servicio})

@login_required
def servicio_delete(request, id):
    servicio = get_object_or_404(ServicioVehicular, pk=id)
    servicio.delete()
    messages.success(request, 'Servicio vehicular eliminado correctamente.')
    return redirect('app_admin:servicios_list')

@login_required
def servicio_siguiente_historial(request, id):
    servicio = get_object_or_404(ServicioVehicular, pk=id)
    siguiente = ServicioVehicular.objects.filter(
        vehiculo_id=servicio.vehiculo_id
    ).filter(
        Q(fecha_servicio_realizado__gt=servicio.fecha_servicio_realizado) |
        Q(fecha_servicio_realizado=servicio.fecha_servicio_realizado, id__gt=servicio.id)
    ).order_by('fecha_servicio_realizado', 'id').first()

    if not siguiente:
        return redirect('app_admin:servicios_list')

    url = reverse('app_admin:servicio_detail', args=[siguiente.id])
    if request.GET.get('modal') == '1':
        url += '?modal=1'
    return redirect(url)

@login_required
def create_desde_servicio(request, servicio_id):
    get_object_or_404(ServicioVehicular, pk=servicio_id)
    url = f"{reverse('app_admin:servicio_create')}?from_service={servicio_id}"
    if request.GET.get('modal') == '1':
        url = f"{url}&modal=1"
    return redirect(url)



def _verification_period_snapshot(verificacion, periodo_numero):
    if periodo_numero == 1:
        return {
            'anio': verificacion.anio,
            'periodo_numero': 1,
            'periodo_nombre': 'Primer periodo',
            'rango_fechas': verificacion.fechas_1er_periodo,
            'importe': verificacion.importe_1er_periodo,
            'fecha_verificacion': verificacion.fecha_verificacion,
            'estado': verificacion.estado,
            'observaciones': verificacion.observaciones,
        }
    return {
        'anio': verificacion.anio,
        'periodo_numero': 2,
        'periodo_nombre': 'Segundo periodo',
        'rango_fechas': verificacion.fechas_2do_periodo,
        'importe': verificacion.importe_2do_periodo,
        'fecha_verificacion': verificacion.fecha_verificacion_2do_periodo,
        'estado': verificacion.estado,
        'observaciones': verificacion.observaciones,
    }


def _pdf_escape(value):
    return str(value).replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')


def _simple_pdf_response(lines, filename):
    content_lines = ['BT', '/F1 12 Tf', '50 760 Td']
    for index, line in enumerate(lines[:38]):
        if index:
            content_lines.append('0 -18 Td')
        content_lines.append(f'({_pdf_escape(line)}) Tj')
    content_lines.append('ET')
    stream = '\n'.join(content_lines).encode('latin-1', errors='replace')

    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        b'<< /Length ' + str(len(stream)).encode('ascii') + b' >>\nstream\n' + stream + b'\nendstream',
    ]

    pdf = bytearray(b'%PDF-1.4\n')
    offsets = []
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f'{index} 0 obj\n'.encode('ascii'))
        pdf.extend(obj)
        pdf.extend(b'\nendobj\n')
    xref_offset = len(pdf)
    pdf.extend(f'xref\n0 {len(objects) + 1}\n'.encode('ascii'))
    pdf.extend(b'0000000000 65535 f \n')
    for offset in offsets:
        pdf.extend(f'{offset:010d} 00000 n \n'.encode('ascii'))
    pdf.extend(f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF'.encode('ascii'))

    response = HttpResponse(bytes(pdf), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response

# =========================================================
# CRUD Verificaciones Vehiculares
# =========================================================
def _route_toll_rows(request):
    names = request.POST.getlist('caseta_nombre')
    outbound = request.POST.getlist('caseta_costo_ida')
    returns = request.POST.getlist('caseta_costo_regreso')
    billing_urls = request.POST.getlist('caseta_url_facturacion')
    validate_url = URLValidator(schemes=['http', 'https'])
    rows = []
    for index, raw_name in enumerate(names):
        name = raw_name.strip()
        if not name and not (outbound[index] if index < len(outbound) else '').strip():
            continue
        try:
            outbound_cost = Decimal(outbound[index])
            return_raw = returns[index] if index < len(returns) else ''
            return_cost = Decimal(return_raw) if return_raw.strip() else outbound_cost
            if outbound_cost < 0 or return_cost < 0:
                raise InvalidOperation
        except (InvalidOperation, ValueError, IndexError):
            raise ValueError(f'Captura costos válidos para la caseta {index + 1}.')
        if not name:
            raise ValueError(f'Captura el nombre de la caseta {index + 1}.')
        billing_url = billing_urls[index].strip() if index < len(billing_urls) else ''
        if billing_url:
            try:
                validate_url(billing_url)
            except ValidationError:
                raise ValueError(f'Captura un enlace de facturación válido para la caseta {index + 1}.')
        rows.append({
            'nombre': name,
            'costo_ida': outbound_cost,
            'costo_regreso': return_cost,
            'url_facturacion': billing_url or None,
        })
    if not rows:
        raise ValueError('Agrega por lo menos una caseta a la ruta.')
    return rows


def _save_route_toll(request, route=None):
    name = request.POST.get('nombre', '').strip()
    origin = request.POST.get('origen', '').strip()
    destination = request.POST.get('destino', '').strip()
    vehicle_type = request.POST.get('tipo_vehiculo', '').strip()
    if vehicle_type == 'OTRO':
        vehicle_type = request.POST.get('tipo_vehiculo_personalizado', '').strip()
    updated = parse_date(request.POST.get('fecha_actualizacion', ''))
    if not all((name, origin, destination, vehicle_type, updated)):
        raise ValueError('Nombre, origen, destino, tipo de vehículo y fecha son obligatorios.')
    gastos = {}
    for campo, etiqueta in (('viaticos', 'viáticos'),):
        raw_value = request.POST.get(campo, '').strip()
        try:
            value = Decimal(raw_value) if raw_value else Decimal('0.00')
            if value < 0:
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            raise ValueError(f'Captura un importe válido para {etiqueta}.')
        gastos[campo] = value
    rows = _route_toll_rows(request)
    route = route or RutaCaseta()
    route.nombre = name
    route.origen = origin
    route.destino = destination
    route.tipo_vehiculo = vehicle_type
    route.fecha_actualizacion = updated
    route.viaticos = gastos['viaticos']
    route.observaciones = request.POST.get('observaciones', '').strip() or None
    route.save()
    route.casetas.all().delete()
    CasetaRuta.objects.bulk_create([
        CasetaRuta(ruta=route, orden=index, **row)
        for index, row in enumerate(rows, start=1)
    ])
    return route


@login_required
def ruta_caseta_list(request):
    search = request.GET.get('q', '').strip()
    routes = RutaCaseta.objects.prefetch_related('casetas')
    if search:
        routes = routes.filter(
            Q(nombre__icontains=search) | Q(origen__icontains=search) | Q(destino__icontains=search)
        )
    puede_administrar_tags = request.user.is_superuser or getattr(request.user, 'rol', None) == 'ADMIN'
    return render(request, 'admin/rutas_casetas/list.html', {
        'rutas': routes,
        'busqueda': search,
        'puede_administrar_tags': puede_administrar_tags,
    })


@login_required
def tags_vehiculares(request):
    """Lista y registra TAG; disponible exclusivamente para administradores."""
    if not request.user.tiene_modulo('RECURSOS_VIAJE'):
        return HttpResponseForbidden('Solo un administrador puede gestionar los TAG.')

    if request.method == 'POST':
        nombre = ' '.join(request.POST.get('nombre', '').strip().upper().split())
        if not nombre:
            messages.error(request, 'Escribe el nombre o número del TAG.')
        elif len(nombre) > 50:
            messages.error(request, 'El nombre del TAG no puede superar 50 caracteres.')
        elif TagVehicular.objects.filter(nombre__iexact=nombre).exists():
            messages.error(request, f'Ya existe un TAG con el nombre {nombre}.')
        else:
            TagVehicular.objects.create(nombre=nombre)
            messages.success(request, f'{nombre} fue agregado correctamente.')
            return modal_saved_or_redirect(request, 'app_admin:recursos_viaje')

    return render(request, 'admin/rutas_casetas/tags.html', {
        'tags': TagVehicular.objects.order_by('id'),
    })


@login_required
@require_POST
def tag_delete(request, id):
    if not request.user.tiene_modulo('RECURSOS_VIAJE'):
        return HttpResponseForbidden('No tienes permiso para eliminar TAGs.')
    try:
        with transaction.atomic():
            tag = get_object_or_404(TagVehicular.objects.select_for_update(), pk=id)
            if tag.estado != 'DISPONIBLE':
                messages.error(request, 'No se puede eliminar un TAG en uso.')
            elif tag.operaciones.exists():
                messages.error(request, 'No se puede eliminar un TAG con operaciones registradas.')
            else:
                nombre = tag.nombre
                tag.delete()
                messages.success(request, f'{nombre} fue eliminado correctamente.')
    except ProtectedError:
        messages.error(request, 'El TAG tiene operaciones registradas y no puede eliminarse.')
    return redirect('app_admin:recursos_viaje')


@login_required
@require_POST
def tarjeta_gasolina_delete(request, id):
    if not request.user.tiene_modulo('RECURSOS_VIAJE'):
        return HttpResponseForbidden('No tienes permiso para eliminar tarjetas de gasolina.')
    try:
        with transaction.atomic():
            tarjeta = get_object_or_404(TarjetaGasolina.objects.select_for_update(), pk=id)
            if tarjeta.estado != 'DISPONIBLE':
                messages.error(request, 'No se puede eliminar una tarjeta de gasolina en uso.')
            elif tarjeta.operaciones.exists():
                messages.error(request, 'No se puede eliminar una tarjeta con operaciones registradas.')
            else:
                nombre = tarjeta.nombre
                tarjeta.delete()
                messages.success(request, f'{nombre} fue eliminada correctamente.')
    except ProtectedError:
        messages.error(request, 'La tarjeta tiene operaciones registradas y no puede eliminarse.')
    return redirect('app_admin:recursos_viaje')


@login_required
@require_POST
def tarjeta_gasolina_devolver(request, id):
    if not request.user.tiene_modulo('RECURSOS_VIAJE'):
        return HttpResponseForbidden('No tienes permiso para liberar tarjetas de gasolina.')
    with transaction.atomic():
        tarjeta = get_object_or_404(TarjetaGasolina.objects.select_for_update(), pk=id)
        if tarjeta.estado == 'DISPONIBLE':
            messages.info(request, f'{tarjeta.nombre} ya se encuentra disponible.')
            return redirect('app_admin:recursos_viaje')

        operacion = (
            tarjeta.operaciones.select_for_update()
            .filter(tarjeta_gasolina_devuelta=False)
            .order_by('-id')
            .first()
        )
        if operacion:
            operacion.tarjeta_gasolina_devuelta = True
            operacion.tarjeta_gasolina_devuelta_en = timezone.now()
            operacion.save(update_fields=[
                'tarjeta_gasolina_devuelta', 'tarjeta_gasolina_devuelta_en',
            ])

        tarjeta.estado = 'DISPONIBLE'
        tarjeta.save(update_fields=['estado', 'updated_at'])
        messages.success(request, f'{tarjeta.nombre} fue marcada como devuelta y ya está disponible.')
    return redirect('app_admin:recursos_viaje')


@login_required
@transaction.atomic
def ruta_caseta_create(request):
    if request.method == 'POST':
        try:
            route = _save_route_toll(request)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, 'Ruta y costos de casetas guardados correctamente.')
            if request.GET.get('modal') == '1':
                return modal_saved_or_redirect(request, 'app_admin:rutas_casetas_list')
            return redirect('app_admin:ruta_caseta_detail', id=route.id)
    return render(request, 'admin/rutas_casetas/form.html', {
        'ruta': None, 'fecha_hoy': timezone.localdate(), 'casetas_form': [],
    })


@login_required
def ruta_caseta_detail(request, id):
    route = get_object_or_404(RutaCaseta.objects.prefetch_related('casetas'), pk=id)
    return render(request, 'admin/rutas_casetas/show.html', {'ruta': route})


@login_required
def ruta_caseta_facturacion(request, id):
    route = get_object_or_404(RutaCaseta.objects.prefetch_related('casetas'), pk=id)
    return render(request, 'admin/rutas_casetas/facturacion.html', {'ruta': route})


@login_required
@transaction.atomic
def ruta_caseta_edit(request, id):
    route = get_object_or_404(RutaCaseta.objects.prefetch_related('casetas'), pk=id)
    if request.method == 'POST':
        try:
            route = _save_route_toll(request, route)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, 'Ruta actualizada correctamente.')
            if request.GET.get('modal') == '1':
                return modal_saved_or_redirect(request, 'app_admin:rutas_casetas_list')
            return redirect('app_admin:ruta_caseta_detail', id=route.id)
    return render(request, 'admin/rutas_casetas/form.html', {
        'ruta': route, 'fecha_hoy': timezone.localdate(), 'casetas_form': route.casetas.all(),
    })


@login_required
@require_POST
def ruta_caseta_delete(request, id):
    route = get_object_or_404(RutaCaseta, pk=id)
    route.delete()
    messages.success(request, 'Ruta eliminada correctamente.')
    return modal_saved_or_redirect(request, 'app_admin:rutas_casetas_list')


@login_required
def ruta_caseta_pdf(request, id):
    route = get_object_or_404(RutaCaseta.objects.prefetch_related('casetas'), pk=id)
    return route_toll_pdf_response(route)


@login_required
def verificacion_list(request):
    current_year = timezone.localdate().year
    ensure_annual_verifications(current_year)
    verificaciones_qs = VerificacionVehicular.objects.select_related('vehiculo').filter(anio=current_year, eliminada=False).order_by('vehiculo__nombre_vehiculo', 'id')
    periodos_verificacion = verification_period_items(verificaciones_qs)
    alertas_verificacion = primary_verification_alerts(periodos_verificacion)
    grupos_verificacion = []

    for verificacion in verificaciones_qs:
        periodos = [periodo for periodo in periodos_verificacion if periodo['verificacion'].id == verificacion.id]
        if any(periodo['estado_visual'] == 'vencida' for periodo in periodos):
            estado_visual = 'vencida'
            etiqueta = 'Vencida'
        elif any(periodo['estado_visual'] == 'atencion' for periodo in periodos):
            estado_visual = 'atencion'
            etiqueta = 'Atención'
        elif periodos and all(periodo['estado_visual'] == 'vigente' for periodo in periodos):
            estado_visual = 'vigente'
            etiqueta = 'Realizada'
        else:
            estado_visual = 'programada'
            etiqueta = 'Programada'

        grupos_verificacion.append({
            'verificacion': verificacion,
            'vehiculo': verificacion.vehiculo,
            'anio': verificacion.anio,
            'periodos': periodos,
            'estado_visual': estado_visual,
            'etiqueta': etiqueta,
            'terminacion': periodos[0]['terminacion'] if periodos else '',
            'color_nombre': periodos[0]['color_nombre'] if periodos else '',
        })
    
    paginator = Paginator(grupos_verificacion, 15)
    page_number = request.GET.get('page')
    verificaciones = paginator.get_page(page_number)
    
    return render(request, 'admin/verificaciones/list.html', {
        'verificaciones': verificaciones,
        'alertasVerificacion': alertas_verificacion,
        'metricas': {
            'alertas_verificacion': len(alertas_verificacion),
            'total': len(periodos_verificacion),
            'verificadas': len([periodo for periodo in periodos_verificacion if periodo['estado_visual'] == 'vigente']),
            'pendientes': len([periodo for periodo in periodos_verificacion if periodo['estado_visual'] == 'atencion']),
            'vencidas': len([periodo for periodo in periodos_verificacion if periodo['estado_visual'] == 'vencida']),
        }
    })

@login_required
def verificacion_create(request):
    vehiculos = Vehiculo.objects.filter(estado__in=['DISPONIBLE', 'EN_USO', 'EN_MANTENIMIENTO']).order_by('nombre_vehiculo')
    
    if request.method == 'POST':
        vehiculo_id = request.POST.get('vehiculo_id')
        anio = request.POST.get('anio')
        importe_1er_periodo = request.POST.get('importe_1er_periodo') or None
        importe_2do_periodo = request.POST.get('importe_2do_periodo') or None
        observaciones = request.POST.get('observaciones', '').strip()
        
        if not vehiculo_id or not anio:
            messages.error(request, 'El vehículo y el año son obligatorios.')
            return render(request, 'admin/verificaciones/create.html', {'verificacion': VerificacionVehicular(), 'vehiculos': vehiculos})
            
        vehiculo = get_object_or_404(Vehiculo, pk=vehiculo_id)
        try:
            calendario = verification_schedule(vehiculo.placas, int(anio))
        except (ValueError, TypeError) as exc:
            messages.error(request, str(exc))
            return render(request, 'admin/verificaciones/create.html', {'verificacion': VerificacionVehicular(), 'vehiculos': vehiculos})
        if VerificacionVehicular.objects.filter(vehiculo=vehiculo, anio=int(anio)).exists():
            messages.error(request, 'Este vehículo ya tiene un registro de verificación para el año seleccionado.')
            return render(request, 'admin/verificaciones/create.html', {'verificacion': VerificacionVehicular(), 'vehiculos': vehiculos})

        VerificacionVehicular.objects.create(
            vehiculo=vehiculo,
            anio=int(anio),
            fechas_1er_periodo=calendario['periodos'][0]['rango_fechas'],
            importe_1er_periodo=importe_1er_periodo,
            fechas_2do_periodo=calendario['periodos'][1]['rango_fechas'],
            importe_2do_periodo=importe_2do_periodo,
            estado='PENDIENTE',
            observaciones=observaciones or None
        )
        
        messages.success(request, 'Verificación vehicular registrada correctamente.')
        return modal_saved_or_redirect(request, 'app_admin:verificaciones_list')
        
    return render(request, 'admin/verificaciones/create.html', {'verificacion': VerificacionVehicular(), 'vehiculos': vehiculos})

@login_required
@transaction.atomic
def verificacion_edit(request, id):
    verificacion = get_object_or_404(VerificacionVehicular.objects.select_for_update(), pk=id, eliminada=False)
    vehiculos = Vehiculo.objects.filter(estado__in=['DISPONIBLE', 'EN_USO', 'EN_MANTENIMIENTO']).order_by('nombre_vehiculo')
    
    if request.method == 'POST':
        vehiculo_id = request.POST.get('vehiculo_id')
        anio = request.POST.get('anio')
        importe_1er_periodo = request.POST.get('importe_1er_periodo') or None
        importe_2do_periodo = request.POST.get('importe_2do_periodo') or None
        observaciones = request.POST.get('observaciones', '').strip()
        
        if not vehiculo_id or not anio:
            messages.error(request, 'El vehículo y el año son obligatorios.')
            return render(request, 'admin/verificaciones/edit.html', {'verificacion': verificacion, 'vehiculos': vehiculos})
            
        vehiculo = get_object_or_404(Vehiculo, pk=vehiculo_id)
        try:
            anio_nuevo = int(anio)
            calendario = verification_schedule(vehiculo.placas, anio_nuevo)
        except (ValueError, TypeError) as exc:
            return render(request, 'admin/verificaciones/edit.html', {
                'verificacion': verificacion, 'vehiculos': vehiculos, 'errores_vigencia': [str(exc)],
            })

        duplicate = VerificacionVehicular.objects.filter(vehiculo=vehiculo, anio=anio_nuevo).exclude(pk=verificacion.pk).exists()
        if duplicate:
            return render(request, 'admin/verificaciones/edit.html', {
                'verificacion': verificacion, 'vehiculos': vehiculos,
                'errores_vigencia': ['Este vehículo ya tiene un registro de verificación para el año seleccionado.'],
            })

        cambia_calendario = verificacion.vehiculo_id != vehiculo.id or verificacion.anio != anio_nuevo

        verificacion.vehiculo = vehiculo
        verificacion.anio = anio_nuevo
        verificacion.fechas_1er_periodo = calendario['periodos'][0]['rango_fechas']
        verificacion.importe_1er_periodo = importe_1er_periodo
        verificacion.fechas_2do_periodo = calendario['periodos'][1]['rango_fechas']
        verificacion.importe_2do_periodo = importe_2do_periodo
        verificacion.observaciones = observaciones or None
        if cambia_calendario:
            verificacion.estado = 'PENDIENTE'
            verificacion.fecha_verificacion = None
            verificacion.fecha_verificacion_2do_periodo = None
            verificacion.realizado_1er_periodo_at = None
            verificacion.realizado_2do_periodo_at = None
        verificacion.save()
        
        messages.success(request, 'Verificacion vehicular actualizada correctamente.')
        return modal_saved_or_redirect(request, 'app_admin:verificaciones_list')
        
    return render(request, 'admin/verificaciones/edit.html', {'verificacion': verificacion, 'vehiculos': vehiculos})

@login_required
def verificacion_detail(request, id):
    verificacion = get_object_or_404(VerificacionVehicular.objects.select_related('vehiculo'), pk=id, eliminada=False)
    periodos = verification_period_items([verificacion])
    return render(request, 'admin/verificaciones/show.html', {
        'verificacion': verificacion,
        'periodos': periodos,
        'otros_anios': VerificacionVehicular.objects.filter(vehiculo=verificacion.vehiculo, eliminada=False).exclude(pk=verificacion.pk).order_by('-anio'),
    })


@login_required
def verificacion_historial(request, id):
    verificacion = get_object_or_404(
        VerificacionVehicular.objects.select_related('vehiculo'),
        pk=id,
        eliminada=False,
    )
    registros = list(
        VerificacionVehicular.objects.select_related('vehiculo')
        .filter(vehiculo=verificacion.vehiculo, eliminada=False)
        .order_by('-anio', '-id')
    )
    periodos_por_registro = {}
    for periodo in verification_period_items(registros):
        periodos_por_registro.setdefault(periodo['verificacion'].id, []).append(periodo)

    historial = [
        {
            'verificacion': registro,
            'periodos': sorted(
                periodos_por_registro.get(registro.id, []),
                key=lambda item: item['periodo_numero'],
            ),
        }
        for registro in registros
    ]
    return render(request, 'admin/verificaciones/historial.html', {
        'verificacion_actual': verificacion,
        'vehiculo': verificacion.vehiculo,
        'historial': historial,
    })


@login_required
def verificacion_historial_completo_pdf(request, id):
    verificacion = get_object_or_404(
        VerificacionVehicular.objects.select_related('vehiculo'),
        pk=id,
        eliminada=False,
    )
    registros = (
        VerificacionVehicular.objects.select_related('vehiculo')
        .filter(vehiculo=verificacion.vehiculo, eliminada=False)
        .order_by('-anio', '-id')
    )
    return verification_history_pdf_response(verificacion.vehiculo, registros)


@login_required
def verificacion_historial_pdf(request, id):
    verificacion = get_object_or_404(VerificacionVehicular.objects.select_related('vehiculo'), pk=id, eliminada=False)
    return verification_pdf_response(verificacion)


@login_required
@require_POST
@transaction.atomic
def verificacion_periodo_realizado(request, id, periodo):
    verificacion = get_object_or_404(VerificacionVehicular.objects.select_for_update(), pk=id, eliminada=False)
    try:
        periodo_numero = int(periodo)
    except (TypeError, ValueError):
        raise Http404

    if periodo_numero not in (1, 2):
        raise Http404

    before = _verification_period_snapshot(verificacion, periodo_numero)
    periodo_actual = next(
        item for item in verification_period_items([verificacion])
        if item['periodo_numero'] == periodo_numero
    )
    lista_url = reverse('app_admin:verificaciones_list')
    detalle_url = reverse('app_admin:verificacion_detail', args=[id])
    destino = detalle_url + '?modal=1' if request.GET.get('modal') == '1' else lista_url
    # Return to the submitting screen, retaining pagination and modal context.
    retorno = request.POST.get('volver', '')
    try:
        origen = urlsplit(retorno)
        if not origen.scheme and not origen.netloc and origen.path in (lista_url, detalle_url):
            destino = origen.path + (('?' + origen.query) if origen.query else '')
    except ValueError:
        pass
    error = None
    try:
        fecha_realizada = parse_date(request.POST.get('fecha_realizada', ''))
    except (ValueError, TypeError):
        fecha_realizada = None
    try:
        importe_realizado = Decimal(request.POST.get('importe_realizado', ''))
    except (InvalidOperation, TypeError, ValueError):
        importe_realizado = None

    if periodo_actual['realizado_at']:
        error = 'Este periodo ya fue confirmado como realizado.'
    elif timezone.localdate() < periodo_actual['fecha_inicio']:
        error = f"Este periodo inicia el {periodo_actual['fecha_inicio']:%d/%m/%Y}."
    elif not fecha_realizada or fecha_realizada > timezone.localdate():
        error = 'Captura una fecha real de realización válida; no puede ser futura.'
    elif fecha_realizada < periodo_actual['fecha_inicio']:
        error = f"La fecha de realización no puede ser anterior al {periodo_actual['fecha_inicio']:%d/%m/%Y}."
    elif importe_realizado is None or importe_realizado <= 0:
        error = 'Captura un importe mayor a cero para confirmar la verificación.'
    if error:
        messages.error(request, error)
        return redirect(destino)

    now = timezone.now()
    update_fields = ['estado', 'updated_at']

    if periodo_numero == 1:
        verificacion.realizado_1er_periodo_at = now
        verificacion.fecha_verificacion = fecha_realizada
        verificacion.importe_1er_periodo = importe_realizado
        update_fields.extend(['realizado_1er_periodo_at', 'fecha_verificacion', 'importe_1er_periodo'])
    else:
        verificacion.realizado_2do_periodo_at = now
        verificacion.fecha_verificacion_2do_periodo = fecha_realizada
        verificacion.importe_2do_periodo = importe_realizado
        update_fields.extend(['realizado_2do_periodo_at', 'fecha_verificacion_2do_periodo', 'importe_2do_periodo'])

    primero_realizado = periodo_numero == 1 or bool(verificacion.realizado_1er_periodo_at)
    segundo_realizado = periodo_numero == 2 or bool(verificacion.realizado_2do_periodo_at)
    verificacion.estado = 'VERIFICADO' if primero_realizado and segundo_realizado else 'PENDIENTE'
    verificacion.save(update_fields=update_fields)

    messages.success(request, f'{before["periodo_nombre"]} registrado correctamente.')
    return redirect(destino)
@login_required
@require_POST
def verificacion_delete(request, id):
    verificacion = get_object_or_404(VerificacionVehicular, pk=id, eliminada=False)
    verificacion.eliminada = True
    verificacion.save(update_fields=['eliminada', 'updated_at'])
    messages.success(request, 'Verificación vehicular eliminada correctamente.')
    return redirect('app_admin:verificaciones_list')


def _poliza_pdf_error(archivo):
    if not archivo:
        return 'Selecciona el archivo PDF de la póliza.'
    if not archivo.name.lower().endswith('.pdf'):
        return 'El archivo debe tener extensión PDF.'
    if archivo.size > 20 * 1024 * 1024:
        return 'El PDF debe pesar como máximo 20 MB.'
    posicion = archivo.tell()
    encabezado = archivo.read(5)
    archivo.seek(posicion)
    if encabezado != b'%PDF-':
        return 'El archivo seleccionado no es un PDF válido.'
    return None


@login_required
def poliza_seguro_list(request):
    hoy = timezone.localdate()
    polizas = PolizaSeguro.objects.select_related('empresa')
    q = request.GET.get('q', '').strip()
    if q:
        polizas = polizas.filter(
            Q(empresa__nombre__icontains=q)
            | Q(aseguradora__icontains=q)
            | Q(numero_poliza__icontains=q)
        )
    registros = list(polizas)
    metricas = {
        'total': len(registros),
        'vigentes': sum(item.fecha_fin > hoy + datetime.timedelta(days=60) for item in registros),
        'proximas': sum(hoy <= item.fecha_fin <= hoy + datetime.timedelta(days=60) for item in registros),
        'vencidas': sum(item.fecha_fin < hoy for item in registros),
    }
    alertas = [item for item in registros if item.estado_vigencia in ('proxima', 'vencida')]
    return render(request, 'admin/polizas_seguro/list.html', {
        'polizas': registros,
        'alertas': alertas,
        'metricas': metricas,
        'q': q,
    })


def _guardar_poliza(request, poliza=None):
    empresa_id = request.POST.get('empresa_id')
    empresa = Empresa.objects.filter(pk=empresa_id).first() if empresa_id else None
    aseguradora = request.POST.get('aseguradora', '').strip()
    numero_poliza = request.POST.get('numero_poliza', '').strip()
    fecha_inicio = parse_date(request.POST.get('fecha_inicio', ''))
    fecha_fin = parse_date(request.POST.get('fecha_fin', ''))
    archivo = request.FILES.get('archivo')
    archivo_endoso = request.FILES.get('archivo_endoso')
    quitar_endoso = request.POST.get('quitar_endoso') in ('1', 'on', 'true')
    if not empresa or not aseguradora or not numero_poliza or not fecha_inicio or not fecha_fin:
        return None, 'Completa todos los campos obligatorios.'
    if fecha_fin < fecha_inicio:
        return None, 'La fecha final debe ser posterior a la fecha inicial.'
    if archivo:
        error = _poliza_pdf_error(archivo)
        if error:
            return None, error
    elif poliza is None:
        return None, 'Selecciona el archivo PDF de la póliza.'
    if archivo_endoso:
        error = _poliza_pdf_error(archivo_endoso)
        if error:
            return None, 'El archivo seleccionado para el endoso no es un PDF válido.'

    es_nueva = poliza is None
    if es_nueva:
        poliza = PolizaSeguro()
    else:
        PolizaSeguroHistorial.objects.create(
            poliza=poliza,
            aseguradora=poliza.aseguradora,
            numero_poliza=poliza.numero_poliza,
            fecha_inicio=poliza.fecha_inicio,
            fecha_fin=poliza.fecha_fin,
            archivo=poliza.archivo.name,
            archivo_endoso=poliza.archivo_endoso.name if poliza.archivo_endoso else None,
            observaciones=poliza.observaciones,
        )
    poliza.empresa = empresa
    poliza.aseguradora = aseguradora
    poliza.numero_poliza = numero_poliza
    poliza.fecha_inicio = fecha_inicio
    poliza.fecha_fin = fecha_fin
    poliza.observaciones = request.POST.get('observaciones', '').strip()
    if archivo:
        poliza.archivo = archivo
    if quitar_endoso and not archivo_endoso and poliza.pk and poliza.archivo_endoso:
        poliza.archivo_endoso = None
    if archivo_endoso:
        poliza.archivo_endoso = archivo_endoso
    poliza.full_clean()
    poliza.save()
    return poliza, None


@login_required
def poliza_seguro_create(request):
    if request.method == 'POST':
        poliza, error = _guardar_poliza(request)
        if not error:
            messages.success(request, 'Póliza de seguro guardada correctamente.')
            return modal_saved_or_redirect(request, 'app_admin:polizas_seguro_list')
        messages.error(request, error)
    return render(request, 'admin/polizas_seguro/form.html', {'empresas': Empresa.objects.filter(activo=True).order_by('nombre')})


@login_required
def poliza_seguro_edit(request, id):
    poliza = get_object_or_404(PolizaSeguro, pk=id)
    if request.method == 'POST':
        poliza, error = _guardar_poliza(request, poliza)
        if not error:
            messages.success(request, 'Póliza de seguro actualizada correctamente.')
            return modal_saved_or_redirect(request, 'app_admin:polizas_seguro_list')
        messages.error(request, error)
    return render(request, 'admin/polizas_seguro/form.html', {'poliza': poliza, 'empresas': Empresa.objects.filter(activo=True).order_by('nombre')})


@login_required
def poliza_seguro_detail(request, id):
    poliza = get_object_or_404(PolizaSeguro.objects.select_related('empresa'), pk=id)
    return render(request, 'admin/polizas_seguro/show.html', {
        'poliza': poliza,
        'historial_reemplazos': poliza.historial_documentos.all(),
    })


@login_required
def poliza_seguro_pdf(request, id):
    poliza = get_object_or_404(PolizaSeguro, pk=id)
    if not poliza.archivo:
        raise Http404('La póliza no tiene un PDF.')
    return FileResponse(poliza.archivo.open('rb'), content_type='application/pdf', filename=os.path.basename(poliza.archivo.name))


@login_required
def poliza_seguro_endoso_pdf(request, id):
    poliza = get_object_or_404(PolizaSeguro, pk=id)
    if not poliza.archivo_endoso:
        raise Http404('La póliza no tiene un endoso registrado.')
    return FileResponse(
        poliza.archivo_endoso.open('rb'),
        content_type='application/pdf',
        filename=os.path.basename(poliza.archivo_endoso.name),
    )


@login_required
def poliza_seguro_historial_pdf(request, id, tipo):
    historial = get_object_or_404(PolizaSeguroHistorial, pk=id)
    archivo = historial.archivo_endoso if tipo == 'endoso' else historial.archivo
    if tipo not in ('poliza', 'endoso') or not archivo:
        raise Http404('El documento histórico no está disponible.')
    return FileResponse(archivo.open('rb'), content_type='application/pdf', filename=os.path.basename(archivo.name))


@login_required
@require_POST
def poliza_seguro_delete(request, id):
    poliza = get_object_or_404(PolizaSeguro, pk=id)
    historical_names = {
        name
        for item in poliza.historial_documentos.all()
        for name in (item.archivo.name if item.archivo else '', item.archivo_endoso.name if item.archivo_endoso else '')
        if name
    }
    if poliza.archivo:
        poliza.archivo.delete(save=False)
    if poliza.archivo_endoso:
        poliza.archivo_endoso.delete(save=False)
    storage = poliza.archivo.storage
    for name in historical_names:
        if storage.exists(name):
            storage.delete(name)
    poliza.delete()
    messages.success(request, 'Póliza eliminada correctamente.')
    return redirect('app_admin:polizas_seguro_list')



















@login_required
def vehiculo_pdf(request, id):
    vehiculo = get_object_or_404(Vehiculo.objects.select_related('empresa_propietaria'), pk=id)
    return vehicle_pdf_response(vehiculo)


@login_required
def conductor_pdf(request, id):
    conductor = get_object_or_404(Conductor.objects.select_related('empresa'), pk=id)
    return driver_pdf_response(conductor)
