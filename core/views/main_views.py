from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.utils import timezone
from django.db.models import Count, Q, Sum
from django.db.models.deletion import ProtectedError
from django.http import HttpResponseNotAllowed
from django.views.decorators.http import require_POST
from ..models import CargaCombustible, Vehiculo, Conductor, Empresa, OperacionVehicular, TagVehicular, TarjetaGasolina, User
from ..services.alerts import service_alerts
from ..services.fuel_analysis_export import export_fuel_analysis
from ..services.pdf_layout import seleccionar_membrete
from ..services.fuel_capture import CargaCombustiblePanelForm, MENSAJE_DUPLICADA

def welcome(request):
    if request.user.is_authenticated:
        return redirect(request.user.pagina_inicial())
    return redirect('login')


@login_required
def panel_operativo(request):
    destinos = request.user.destinos_autorizados()
    modulos = [
        (nombre, destinos[codigo])
        for codigo, nombre in User.MODULOS
        if codigo in destinos
    ]
    return render(request, 'panel_operativo.html', {'modulos': modulos})


class FiltrosCombustible(forms.Form):
    desde = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    hasta = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    vehiculo = forms.ModelChoiceField(queryset=Vehiculo.objects.order_by('placas'), required=False, empty_label='Todos')
    conductor = forms.ChoiceField(required=False, choices=())


@login_required
def analisis_combustible(request, formato=None):
    if not request.user.tiene_modulo('ANALISIS_COMBUSTIBLE'):
        raise PermissionDenied
    if request.method not in (('GET', 'HEAD') if formato else ('GET', 'HEAD', 'POST')):
        return HttpResponseNotAllowed(['GET', 'HEAD'] if formato else ['GET', 'HEAD', 'POST'])
    parametros = request.GET.copy()
    parametros.pop('pagina', None)
    parametros = parametros.urlencode()
    captura = None
    resultado = None
    if not formato:
        captura = CargaCombustiblePanelForm(
            request.POST if request.method == 'POST' else None, initial={'referencia': uuid4()},
        )
        if request.method == 'POST' and captura.is_valid():
            viajes = captura.fields['viaje'].queryset.select_related(None)
            resultado = captura.registrar(viajes.filter(pk=captura.cleaned_data['viaje'].pk))
            if resultado in ('registrada', 'repetida'):
                if resultado == 'registrada':
                    messages.success(request, 'Carga de combustible registrada.')
                else:
                    messages.warning(request, MENSAJE_DUPLICADA)
                destino = request.path + ('?' + parametros if parametros else '')
                return redirect(destino)
    cargas = CargaCombustible.objects.exclude(operacion__estado='CANCELADA')
    conductores = cargas.order_by('operacion__conductor_nombre', 'operacion__conductor_externo_id').values_list(
        'operacion__conductor_externo_id', 'operacion__conductor_nombre',
    ).distinct()
    filtros = FiltrosCombustible(request.GET)
    filtros.fields['conductor'].choices = [('', 'Todos'), *conductores]
    if filtros.is_valid():
        datos = filtros.cleaned_data
        if datos['desde'] and datos['hasta'] and datos['desde'] > datos['hasta']:
            filtros.add_error('hasta', 'La fecha final debe ser igual o posterior a la inicial.')
        if datos['desde']:
            inicio = timezone.make_aware(datetime.combine(datos['desde'], time.min))
            cargas = cargas.filter(registrada_en__gte=inicio)
        if datos['hasta'] and datos['hasta'] < datetime.max.date():
            fin = timezone.make_aware(datetime.combine(datos['hasta'] + timedelta(days=1), time.min))
            cargas = cargas.filter(registrada_en__lt=fin)
        if datos['vehiculo']:
            cargas = cargas.filter(operacion__vehiculo=datos['vehiculo'])
        if datos['conductor']:
            cargas = cargas.filter(operacion__conductor_externo_id=datos['conductor'])
    if filtros.errors:
        cargas = cargas.none()
    totales_mensuales = defaultdict(Decimal)
    for fecha, monto in cargas.values_list('registrada_en', 'monto').iterator():
        totales_mensuales[timezone.localdate(fecha).replace(day=1)] += monto
    detalle = cargas.select_related('operacion__vehiculo').order_by('-registrada_en', '-id')
    vehiculo_filtrado = filtros.cleaned_data.get('vehiculo')
    empresa_membrete = vehiculo_filtrado.empresa_propietaria if vehiculo_filtrado else None
    contexto = {
        'filtros': filtros,
        'resumen': cargas.aggregate(total=Sum('monto', default=0), cantidad=Count('pk')),
        'por_vehiculo': cargas.values('operacion__vehiculo_id', 'operacion__vehiculo__placas',
                                     'operacion__vehiculo__nombre_vehiculo').annotate(total=Sum('monto')).order_by('-total'),
        'por_mes': [{'mes': mes, 'total': total} for mes, total in sorted(totales_mensuales.items())],
        'parametros': parametros,
        'empresa_membrete': empresa_membrete.nombre if empresa_membrete else '',
        'captura': captura,
        'confirmar_coincidencia': resultado == 'coincidencia',
    }
    if formato and not filtros.errors:
        return export_fuel_analysis(
            formato, contexto, detalle,
            membrete=seleccionar_membrete(request, empresa_membrete),
        )
    contexto['detalle'] = Paginator(detalle, 25).get_page(request.GET.get('pagina'))
    return render(request, 'admin/analisis_combustible.html', contexto, status=400 if formato else 200)


def _puede_liberar_vehiculo(user):
    return user.is_superuser or user.rol in (User.ROL_ADMIN, User.ROL_ADMIN_RUTAS)


@login_required
@require_POST
def operacion_liberar(request, id):
    if not _puede_liberar_vehiculo(request.user):
        raise PermissionDenied

    from .tablet_views import cancelar_salida_pendiente

    if cancelar_salida_pendiente(id):
        messages.success(request, 'Salida pendiente cancelada. Se liberaron los recursos que ya no están asignados.')
    else:
        messages.error(request, 'Esta salida ya no tiene un checklist pendiente.')
    return redirect('dashboard')


@login_required
def dashboard(request):
    # Estadísticas básicas
    conteos = Vehiculo.objects.aggregate(
        total=Count('id'), disponibles=Count('id', filter=Q(estado='DISPONIBLE')),
        en_uso=Count('id', filter=Q(estado='EN_USO')),
        mantenimiento=Count('id', filter=Q(estado='EN_MANTENIMIENTO')),
        baja=Count('id', filter=Q(estado='BAJA')),
    )
    total_vehiculos = conteos['total']
    vehiculos_disponibles = conteos['disponibles']
    vehiculos_en_uso = conteos['en_uso']
    vehiculos_mantenimiento = conteos['mantenimiento']
    vehiculos_baja = conteos['baja']
    conductores = Conductor.objects.aggregate(total=Count('id'), activos=Count('id', filter=Q(activo=True)))
    total_conductores = conductores['total']
    conductores_activos = conductores['activos']
    total_empresas = Empresa.objects.count()
    tags = TagVehicular.objects.aggregate(
        total=Count('id'),
        pendientes_regreso=Count('id', filter=Q(estado='EN_USO')),
    )
    tarjetas_gasolina = TarjetaGasolina.objects.aggregate(
        total=Count('id'),
        pendientes_regreso=Count('id', filter=Q(estado='EN_USO')),
    )
    
    # Mantenimientos por atender
    mantenimientos_por_atender = len(service_alerts())
            
    # Operaciones del día y mes
    hoy = timezone.localdate()
    operaciones_hoy = OperacionVehicular.objects.filter(created_at__date=hoy).count()
    operaciones_mes = OperacionVehicular.objects.filter(
        created_at__year=hoy.year, 
        created_at__month=hoy.month
    ).count()
    
    # Últimas operaciones realizadas
    ultimas_operaciones = OperacionVehicular.objects.select_related('vehiculo').annotate(
        total_combustible=Sum('cargas_combustible__monto'),
    ).order_by('-id')[:15]
    vehiculos_en_operacion = (
        OperacionVehicular.objects
        .filter(estado='ABIERTA')
        .select_related('vehiculo', 'tag', 'tarjeta_gasolina')
        .prefetch_related('acompanantes')
        .order_by('-hora_salida', '-id')
    )
    
    # Precalcular porcentajes de estados para la barra de progreso
    fleet_status = [
        {
            'label': 'Disponibles',
            'value': vehiculos_disponibles,
            'percent': int((vehiculos_disponibles / total_vehiculos * 100) if total_vehiculos else 0),
            'class': 'bg-emerald-500'
        },
        {
            'label': 'En uso',
            'value': vehiculos_en_uso,
            'percent': int((vehiculos_en_uso / total_vehiculos * 100) if total_vehiculos else 0),
            'class': 'bg-blue-500'
        },
        {
            'label': 'Mantenimiento',
            'value': vehiculos_mantenimiento,
            'percent': int((vehiculos_mantenimiento / total_vehiculos * 100) if total_vehiculos else 0),
            'class': 'bg-amber-500'
        },
        {
            'label': 'Baja',
            'value': vehiculos_baja,
            'percent': int((vehiculos_baja / total_vehiculos * 100) if total_vehiculos else 0),
            'class': 'bg-red-500'
        },
    ]
    
    context = {
        'total_vehiculos': total_vehiculos,
        'vehiculos_disponibles': vehiculos_disponibles,
        'vehiculos_en_uso': vehiculos_en_uso,
        'vehiculos_mantenimiento': vehiculos_mantenimiento,
        'vehiculos_baja': vehiculos_baja,
        'total_conductores': total_conductores,
        'conductores_activos': conductores_activos,
        'total_empresas': total_empresas,
        'total_tags': tags['total'],
        'tags_pendientes_regreso': tags['pendientes_regreso'],
        'total_tarjetas_gasolina': tarjetas_gasolina['total'],
        'tarjetas_gasolina_pendientes_regreso': tarjetas_gasolina['pendientes_regreso'],
        'mantenimientos_por_atender': mantenimientos_por_atender,
        'operaciones_hoy': operaciones_hoy,
        'operaciones_mes': operaciones_mes,
        'ultimas_operaciones': ultimas_operaciones,
        'vehiculos_en_operacion': vehiculos_en_operacion,
        'puede_liberar_vehiculo': _puede_liberar_vehiculo(request.user),
        'fleet_status': fleet_status,
    }
    
    return render(request, 'dashboard.html', context)


@login_required
@require_POST
def operacion_observaciones_update(request, id):
    if not request.user.tiene_modulo('RECURSOS_VIAJE'):
        return render(request, 'errors/403.html', status=403)
    operacion = get_object_or_404(OperacionVehicular, pk=id, estado='ABIERTA')
    observaciones = request.POST.get('observaciones_operacion', '').strip()
    if len(observaciones) > 1000:
        messages.error(request, 'La observación no puede superar 1000 caracteres.')
    else:
        operacion.observaciones_operacion = observaciones or None
        operacion.save(update_fields=['observaciones_operacion', 'updated_at'])
        messages.success(request, 'Observación de la operación actualizada correctamente.')
    return redirect('dashboard')

@login_required
def profile_view(request):
    return render(request, 'users/profile.html')


def _solo_admin(request):
    return request.user.is_authenticated and request.user.puede_administrar_usuarios


@login_required
def usuario_list(request):
    if not _solo_admin(request):
        return render(request, 'errors/403.html', status=403)
    usuarios = User.objects.select_related('empresa').order_by('first_name', 'last_name', 'username')
    return render(request, 'users/list.html', {'usuarios': usuarios})


def _campo_conductor_usuario(usuario=None):
    disponibles = Q(activo=True, cuenta_usuario__isnull=True)
    if usuario and usuario.conductor_id:
        disponibles |= Q(pk=usuario.conductor_id)
    return forms.ModelChoiceField(
        queryset=Conductor.objects.filter(disponibles).select_related('empresa').order_by('nombre', 'pk'),
        required=False,
    )


@login_required
def usuario_create(request):
    if not _solo_admin(request):
        return render(request, 'errors/403.html', status=403)
    campo_conductor = _campo_conductor_usuario()
    conductor_form = forms.Form(request.POST or None)
    conductor_form.fields['conductor'] = campo_conductor
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')
        password_confirmation = request.POST.get('password_confirmation', '')
        rol = request.POST.get('rol', '').strip()
        privilegios = User.completar_privilegios(rol, request.POST.getlist('privilegios'))
        modulos_validos = dict(User.MODULOS)
        empresa_id = request.POST.get('empresa', '').strip()
        empresa_valida = empresa_id.isascii() and empresa_id.isdecimal() and len(empresa_id) <= 20
        if not username or not email or not password or rol not in dict(User.ROLES):
            messages.error(request, 'Nombre de usuario, correo, contraseña y rol son obligatorios.')
        elif not conductor_form.is_valid():
            messages.error(request, 'Selecciona un conductor válido que no esté vinculado a otra cuenta.')
        elif not empresa_valida or not Empresa.objects.filter(pk=empresa_id, activo=True).exists():
            messages.error(request, 'Selecciona una empresa válida.')
        elif not privilegios or any(modulo not in modulos_validos for modulo in privilegios):
            messages.error(request, 'Selecciona al menos un módulo válido para el usuario.')
        elif password != password_confirmation:
            messages.error(request, 'Las contraseñas no coinciden.')
        elif User.objects.filter(username__iexact=username).exists() or User.objects.filter(email__iexact=email).exists():
            messages.error(request, 'El nombre de usuario o el correo ya están registrados.')
        else:
            first_name = request.POST.get('first_name', '').strip()
            last_name = request.POST.get('last_name', '').strip()
            usuario = User.objects.create_user(
                username=username, email=email, password=password,
                first_name=first_name, last_name=last_name,
                name=' '.join(part for part in (first_name, last_name) if part) or username,
                rol=rol,
                privilegios=privilegios,
                empresa_id=empresa_id,
                conductor=conductor_form.cleaned_data['conductor'],
            )
            messages.success(request, 'Usuario creado correctamente.')
            return redirect('usuario_detail', id=usuario.id)
    seleccionados = request.POST.getlist('privilegios') if request.method == 'POST' else []
    return render(request, 'users/create.html', {
        'roles': User.ROLES,
        'empresas': Empresa.objects.filter(activo=True).order_by('nombre'),
        'conductores': campo_conductor.queryset,
        'conductor_seleccionado': request.POST.get('conductor', ''),
        'grupos_privilegios': User.grupos_privilegios(),
        'modulos_roles': User.MODULOS_POR_ROL,
        'reglas_privilegios': User.reglas_privilegios_por_rol(),
        'privilegios_seleccionados': seleccionados,
    })


@login_required
def usuario_edit(request, id):
    if not _solo_admin(request):
        return render(request, 'errors/403.html', status=403)

    usuario = get_object_or_404(User.objects.select_related('empresa'), pk=id)
    empresas = Empresa.objects.filter(Q(activo=True) | Q(pk=usuario.empresa_id)).order_by('nombre')
    campo_conductor = _campo_conductor_usuario(usuario)
    conductor_seleccionado = request.POST.get('conductor', str(usuario.conductor_id or ''))
    conductor_form = forms.Form({'conductor': conductor_seleccionado})
    conductor_form.fields['conductor'] = campo_conductor
    modulos_validos = dict(User.MODULOS)
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        empresa_id = request.POST.get('empresa', '').strip()
        rol = request.POST.get('rol', '').strip()
        is_active = request.POST.get('is_active') == 'on'
        password = request.POST.get('password', '')
        password_confirmation = request.POST.get('password_confirmation', '')
        privilegios = User.completar_privilegios(rol, request.POST.getlist('privilegios'))

        error = None
        if not username or not email or rol not in dict(User.ROLES):
            error = 'Nombre de usuario, correo y perfil administrativo son obligatorios.'
        elif not empresa_id.isascii() or not empresa_id.isdecimal() or len(empresa_id) > 20 or not empresas.filter(pk=empresa_id).exists():
            error = 'Selecciona una empresa válida.'
        elif any(modulo not in modulos_validos for modulo in privilegios):
            error = 'Selecciona únicamente módulos válidos para el usuario.'
        elif User.objects.filter(username__iexact=username).exclude(pk=usuario.pk).exists():
            error = 'El nombre de usuario ya está registrado.'
        elif User.objects.filter(email__iexact=email).exclude(pk=usuario.pk).exists():
            error = 'El correo electrónico ya está registrado.'
        elif usuario.pk == request.user.pk and (not is_active or rol != User.ROL_ADMIN or 'USUARIOS' not in privilegios):
            error = 'No puedes desactivar tu cuenta ni quitarle el perfil o acceso de administración de usuarios.'
        elif (
            usuario.rol == User.ROL_ADMIN
            and usuario.is_active
            and (rol != User.ROL_ADMIN or not is_active)
            and not User.objects.filter(rol=User.ROL_ADMIN, is_active=True).exclude(pk=usuario.pk).exists()
        ):
            error = 'Debe permanecer al menos un administrador activo en el sistema.'
        elif password != password_confirmation:
            error = 'Las contraseñas no coinciden.'
        elif password and len(password) < 8:
            error = 'La contraseña debe tener al menos 8 caracteres.'

        if not error and not conductor_form.is_valid():
            error = 'Selecciona un conductor válido que no esté vinculado a otra cuenta.'
        if error:
            messages.error(request, error)
        else:
            usuario.first_name = first_name
            usuario.last_name = last_name
            usuario.username = username
            usuario.email = email
            usuario.name = ' '.join(part for part in (first_name, last_name) if part) or username
            usuario.empresa_id = empresa_id
            usuario.conductor = conductor_form.cleaned_data['conductor']
            usuario.rol = rol
            usuario.privilegios = privilegios
            usuario.is_active = is_active
            if password:
                usuario.set_password(password)
            usuario.save()
            messages.success(request, 'Usuario y rol actualizados correctamente.')
            return redirect('usuario_detail', id=usuario.id)

    seleccionados = request.POST.getlist('privilegios') if request.method == 'POST' else list(usuario.modulos_asignados)
    return render(request, 'users/edit.html', {
        'usuario_consultado': usuario,
        'roles': User.ROLES,
        'empresas': empresas,
        'conductores': campo_conductor.queryset,
        'conductor_seleccionado': conductor_seleccionado,
        'grupos_privilegios': User.grupos_privilegios(),
        'modulos_roles': User.MODULOS_POR_ROL,
        'reglas_privilegios': User.reglas_privilegios_por_rol(),
        'privilegios_seleccionados': seleccionados,
    })


@login_required
@require_POST
def usuario_delete(request, id):
    if not _solo_admin(request):
        return render(request, 'errors/403.html', status=403)
    usuario = get_object_or_404(User, pk=id)
    if usuario.pk == request.user.pk:
        messages.error(request, 'No puedes eliminar la cuenta con la que tienes iniciada la sesión.')
    elif usuario.rol == User.ROL_ADMIN and usuario.is_active and not User.objects.filter(
        rol=User.ROL_ADMIN, is_active=True
    ).exclude(pk=usuario.pk).exists():
        messages.error(request, 'No puedes eliminar al último administrador activo del sistema.')
    else:
        nombre = usuario.get_full_name() or usuario.username
        try:
            usuario.delete()
        except ProtectedError:
            messages.error(
                request,
                f'No se puede eliminar al usuario {nombre} porque tiene movimientos registrados '
                'en el historial de cochera. Desactiva su cuenta para conservar esos registros.',
            )
        else:
            messages.success(request, f'El usuario {nombre} fue eliminado correctamente.')
    return redirect('usuarios_list')


@login_required
def usuario_privilegios_edit(request, id):
    if not _solo_admin(request):
        return render(request, 'errors/403.html', status=403)

    usuario = get_object_or_404(User.objects.select_related('empresa'), pk=id)
    modulos_validos = dict(User.MODULOS)

    if request.method == 'POST':
        privilegios = User.completar_privilegios(usuario.rol, request.POST.getlist('privilegios'))
        if any(modulo not in modulos_validos for modulo in privilegios):
            messages.error(request, 'Selecciona únicamente módulos válidos para el usuario.')
        elif usuario.pk == request.user.pk and 'USUARIOS' not in privilegios:
            messages.error(request, 'No puedes quitarte el privilegio de Administración de usuarios.')
        else:
            usuario.privilegios = privilegios
            usuario.save(update_fields=['privilegios'])
            messages.success(request, 'Privilegios actualizados correctamente.')
            return redirect('usuario_detail', id=usuario.id)

    seleccionados = (
        request.POST.getlist('privilegios')
        if request.method == 'POST'
        else list(usuario.modulos_asignados)
    )
    return render(request, 'users/privileges.html', {
        'usuario_consultado': usuario,
        'grupos_privilegios': User.grupos_privilegios(),
        'reglas_privilegios': User.reglas_privilegios_por_rol(),
        'privilegios_seleccionados': seleccionados,
    })


@login_required
def usuario_detail(request, id):
    usuario = get_object_or_404(User.objects.select_related('empresa'), pk=id)
    if not (_solo_admin(request) or request.user.pk == usuario.pk):
        return render(request, 'errors/403.html', status=403)
    return render(request, 'users/show.html', {'usuario_consultado': usuario})

