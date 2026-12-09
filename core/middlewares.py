import datetime
from django.shortcuts import render


class RoleAccessMiddleware:
    """Restringe cada módulo según los privilegios guardados en el usuario."""

    RULES = (
        ('/dashboard/', 'DASHBOARD'),
        ('/admin/empresas/', 'EMPRESAS'),
        ('/admin/conductores/', 'CONDUCTORES'),
        ('/admin/servicios-vehiculares/cotizaciones/', 'COTIZACIONES_SERVICIO'),
        ('/admin/servicios-vehiculares/baja-autopartes/', 'BAJA_AUTOPARTES'),
        ('/admin/servicios-vehiculares/analisis/', 'ANALISIS_SERVICIOS'),
        ('/admin/servicios-vehiculares/', 'SERVICIOS'),
        ('/admin/derecho-vehicular/', 'DERECHO_VEHICULAR'),
        ('/admin/polizas-seguro/', 'POLIZAS_SEGURO'),
        ('/admin/incidencias/', 'INCIDENCIAS'),
        ('/admin/analisis-combustible/', 'ANALISIS_COMBUSTIBLE'),
        ('/admin/vehiculos/tarjetas-gasolina/', 'RECURSOS_VIAJE'),
        ('/admin/verificaciones-vehiculares/', 'VERIFICACIONES'),
        ('/admin/recursos-viaje/', 'RECURSOS_VIAJE'),
        ('/admin/jaula-cochera/', 'JAULA_COCHERA'),
        ('/admin/vehiculos/', 'VEHICULOS'),
        ('/tablet/', 'TABLET'),
        ('/mobile/', 'MOBILE'),
        ('/usuarios/', 'USUARIOS'),
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user and user.is_authenticated and not user.is_superuser:
            module = next((module for prefix, module in self.RULES if request.path.startswith(prefix)), None)
            viewing_own_user = module == 'USUARIOS' and request.path == f'/usuarios/{user.pk}/'
            if module and not viewing_own_user and not user.tiene_modulo(module):
                return render(request, 'errors/403.html', status=403)
            if module == 'SERVICIOS' and user.rol == user.ROL_CAPTURA_SERVICIOS and request.path not in {
                '/admin/servicios-vehiculares/', '/admin/servicios-vehiculares/create/',
            }:
                return render(request, 'errors/403.html', status=403)
        return self.get_response(request)


class PreventBackHistoryMiddleware:
    """
    Agrega cabeceras HTTP para evitar que el navegador conserve pantallas
    sensibles del panel, tablet y mobile en caché.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        if (
            getattr(getattr(request, 'user', None), 'is_authenticated', False)
            or request.path in ('/login/', '/logout/', '/profile/')
            or request.path.startswith('/dashboard/')
            or request.path.startswith('/admin/')
            or request.path.startswith('/tablet/')
            or request.path.startswith('/mobile/')
        ):
            response['Cache-Control'] = (
                'no-store, no-cache, private, max-age=0, s-maxage=0, '
                'must-revalidate, proxy-revalidate'
            )
            response['Pragma'] = 'no-cache'
            response['Expires'] = '0'
            response['Last-Modified'] = datetime.datetime.utcnow().strftime(
                '%a, %d %b %Y %H:%M:%S GMT'
            )

        return response

from django.conf import settings
from django.contrib.sessions.exceptions import SessionInterrupted
from django.shortcuts import redirect


class SessionInterruptedMiddleware:
    """
    Evita que Django muestre la pantalla tecnica cuando una sesion fue
    eliminada mientras una pagina aun estaba cargando.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            return self.get_response(request)
        except SessionInterrupted:
            if request.path.startswith('/admin/') or request.path.startswith('/dashboard/'):
                response = redirect(settings.LOGIN_URL)
            else:
                response = redirect(request.get_full_path() or '/')
            response.delete_cookie(settings.SESSION_COOKIE_NAME)
            return response
