from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from django.db.models import Count, Q
from django.views.decorators.http import require_POST
from ..models import Vehiculo, Conductor, Empresa, OperacionVehicular, TagVehicular, TarjetaGasolina, User
from ..services.alerts import service_alerts

def welcome(request):
    if request.user.is_authenticated:
        return redirect(request.user.pagina_inicial())
    return redirect('login')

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
    ultimas_operaciones = OperacionVehicular.objects.select_related('vehiculo').order_by('-id')[:15]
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
    return render(request, 'profile/edit.html')


def _solo_admin(request):
    return request.user.is_authenticated and request.user.puede_administrar_usuarios


@login_required
def usuario_list(request):
    if not _solo_admin(request):
        return render(request, 'errors/403.html', status=403)
    usuarios = User.objects.select_related('empresa').order_by('first_name', 'last_name', 'username')
    return render(request, 'users/list.html', {'usuarios': usuarios})


@login_required
def usuario_create(request):
    if not _solo_admin(request):
        return render(request, 'errors/403.html', status=403)
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')
        password_confirmation = request.POST.get('password_confirmation', '')
        rol = request.POST.get('rol', '').strip()
        privilegios = request.POST.getlist('privilegios')
        if rol == User.ROL_CAPTURA_SERVICIOS and 'SERVICIOS' not in privilegios:
            privilegios.insert(0, 'SERVICIOS')
        modulos_validos = dict(User.MODULOS)
        empresa_id = request.POST.get('empresa', '').strip()
        if not username or not email or not password or rol not in dict(User.ROLES):
            messages.error(request, 'Nombre de usuario, correo, contraseña y rol son obligatorios.')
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
                empresa_id=empresa_id or None,
            )
            messages.success(request, 'Usuario creado correctamente.')
            return redirect('usuario_detail', id=usuario.id)
    seleccionados = request.POST.getlist('privilegios') if request.method == 'POST' else []
    return render(request, 'users/create.html', {
        'roles': User.ROLES,
        'empresas': Empresa.objects.filter(activo=True).order_by('nombre'),
        'modulos': User.MODULOS,
        'modulos_roles': User.MODULOS_POR_ROL,
        'privilegios_seleccionados': seleccionados,
    })


@login_required
def usuario_edit(request, id):
    if not _solo_admin(request):
        return render(request, 'errors/403.html', status=403)

    usuario = get_object_or_404(User.objects.select_related('empresa'), pk=id)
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
        privilegios = request.POST.getlist('privilegios')
        if rol == User.ROL_CAPTURA_SERVICIOS and 'SERVICIOS' not in privilegios:
            privilegios.insert(0, 'SERVICIOS')

        error = None
        if not username or not email or rol not in dict(User.ROLES):
            error = 'Nombre de usuario, correo y perfil administrativo son obligatorios.'
        elif not privilegios or any(modulo not in modulos_validos for modulo in privilegios):
            error = 'Selecciona al menos un módulo válido para el usuario.'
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

        if error:
            messages.error(request, error)
        else:
            usuario.first_name = first_name
            usuario.last_name = last_name
            usuario.username = username
            usuario.email = email
            usuario.name = ' '.join(part for part in (first_name, last_name) if part) or username
            usuario.empresa_id = empresa_id or None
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
        'empresas': Empresa.objects.filter(Q(activo=True) | Q(pk=usuario.empresa_id)).distinct().order_by('nombre'),
        'modulos': User.MODULOS,
        'modulos_roles': User.MODULOS_POR_ROL,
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
        usuario.delete()
        messages.success(request, f'El usuario {nombre} fue eliminado correctamente.')
    return redirect('usuarios_list')


@login_required
def usuario_privilegios_edit(request, id):
    if not _solo_admin(request):
        return render(request, 'errors/403.html', status=403)

    usuario = get_object_or_404(User.objects.select_related('empresa'), pk=id)
    modulos_validos = dict(User.MODULOS)

    if request.method == 'POST':
        privilegios = request.POST.getlist('privilegios')
        if usuario.rol == User.ROL_CAPTURA_SERVICIOS and 'SERVICIOS' not in privilegios:
            privilegios.insert(0, 'SERVICIOS')
        if not privilegios or any(modulo not in modulos_validos for modulo in privilegios):
            messages.error(request, 'Selecciona al menos un módulo válido para el usuario.')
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
        'modulos': User.MODULOS,
        'privilegios_seleccionados': seleccionados,
    })


@login_required
def usuario_detail(request, id):
    usuario = get_object_or_404(User.objects.select_related('empresa'), pk=id)
    if not (_solo_admin(request) or request.user.pk == usuario.pk):
        return render(request, 'errors/403.html', status=403)
    return render(request, 'users/show.html', {'usuario_consultado': usuario})

