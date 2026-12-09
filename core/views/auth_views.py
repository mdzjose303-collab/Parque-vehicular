from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from django.views.csrf import csrf_failure as default_csrf_failure


@never_cache
@require_GET
def login_csrf_token(request):
    """Renueva el token del formulario sin cambiar la sesion ni autenticar."""
    return JsonResponse({'csrfToken': get_token(request)})


@never_cache
def csrf_failure(request, reason=''):
    if request.path == '/login/':
        return render(request, 'auth/login.html', {
            'csrf_error': 'El formulario de acceso venció. Vuelve a ingresar tu usuario y contraseña.',
        }, status=403)
    return default_csrf_failure(request, reason=reason)


@never_cache
def login_view(request):
    """
    Login oficial del sistema Django.

    A partir de la migración, Django ya no intenta validar hashes de Laravel.
    El usuario debe existir en la tabla users con una contraseña generada por Django.
    """
    siguiente = request.POST.get('next') or request.GET.get('next', '')
    if not siguiente.startswith('/mobile/') or not url_has_allowed_host_and_scheme(
        siguiente, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
    ):
        siguiente = ''
    acceso_mobile = bool(siguiente) or request.GET.get('mobile') == '1' or request.POST.get('mobile') == '1'
    if request.user.is_authenticated:
        if acceso_mobile and request.user.tiene_modulo('MOBILE'):
            return redirect(siguiente or 'mobile:codigo')
        return redirect(request.user.pagina_inicial())

    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''

        if not username or not password:
            messages.error(request, 'Por favor, ingresa tu usuario y contraseña.')
            return render(request, 'auth/login.html', {'username': username, 'acceso_mobile': acceso_mobile, 'siguiente': siguiente})

        user = authenticate(request, username=username, password=password)
        if user is not None and user.tiene_acceso_panel:
            login(request, user)
            request.session.set_expiry(0)
            if acceso_mobile and user.tiene_modulo('MOBILE'):
                return redirect(siguiente or 'mobile:codigo')
            return redirect(user.pagina_inicial())

        messages.error(request, 'Las credenciales proporcionadas son incorrectas.')
        return render(request, 'auth/login.html', {'username': username, 'acceso_mobile': acceso_mobile, 'siguiente': siguiente})

    return render(request, 'auth/login.html', {'acceso_mobile': acceso_mobile, 'siguiente': siguiente})


def logout_view(request):
    """Cierra la sesión del administrador y lo redirige al login."""
    subscription_id = request.session.get('push_subscription_id')
    if subscription_id and request.user.is_authenticated:
        from ..models import PushSubscription
        PushSubscription.objects.filter(pk=subscription_id, user=request.user).update(active=False)
    logout(request)
    return redirect('login')

