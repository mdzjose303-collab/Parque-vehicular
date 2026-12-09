from django.test import Client, TestCase
from django.urls import reverse

from .models import Empresa, User


class SubmodulePermissionsTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nombre='Empresa de permisos')
        self.usuario = User.objects.create_user(
            username='submodulos', email='permisos@example.test', empresa=self.empresa,
            rol=User.ROL_NORMATIVO, privilegios=[],
        )
        self.client.force_login(self.usuario)

    def test_lower_level_permissions_do_not_require_parent_access(self):
        pantallas = {
            'VEHICULOS': 'vehiculos_list',
            'VERIFICACIONES': 'verificaciones_list',
            'DERECHO_VEHICULAR': 'derecho_vehicular_list',
            'POLIZAS_SEGURO': 'polizas_seguro_list',
            'INCIDENCIAS': 'incidencias_list',
            'COMPROBACION_VIAJES': 'comision_list',
            'RECURSOS_VIAJE': 'recursos_viaje',
            'ANALISIS_COMBUSTIBLE': 'vehiculo_analisis_combustible',
            'JAULA_COCHERA': 'cochera',
            'SERVICIOS': 'servicios_list',
            'COTIZACIONES_SERVICIO': 'servicio_cotizaciones',
            'BAJA_AUTOPARTES': 'servicio_bajas_autopartes',
            'ANALISIS_SERVICIOS': 'servicio_analisis',
        }
        for permiso, ruta in pantallas.items():
            with self.subTest(permiso=permiso):
                self.usuario.privilegios = [permiso]
                self.usuario.save(update_fields=['privilegios'])
                destino = reverse('app_admin:' + ruta)
                respuesta = self.client.get(destino)
                self.assertContains(respuesta, f'href="{destino}"')
                self.assertEqual(self.usuario.pagina_inicial(), 'app_admin:' + ruta)
                for otro_permiso, otra_ruta in pantallas.items():
                    if otro_permiso == permiso:
                        continue
                    sin_permiso = reverse('app_admin:' + otra_ruta)
                    self.assertNotContains(respuesta, f'href="{sin_permiso}"')
                    self.assertEqual(self.client.get(sin_permiso).status_code, 403)

    def test_documents_and_exports_follow_the_submodule_permission(self):
        self.usuario.privilegios = ['SERVICIOS', 'VERIFICACIONES', 'RECURSOS_VIAJE']
        self.usuario.save(update_fields=['privilegios'])
        for ruta, args in (
            ('servicio_cotizacion_create', []),
            ('servicio_cotizacion_pdf', [1]),
            ('servicio_bajas_autopartes_pdf', []),
            ('servicio_analisis_excel', []),
            ('vehiculo_analisis_combustible_pdf', []),
            ('derecho_vehicular_pdf', [1]),
            ('poliza_seguro_pdf', [1]),
        ):
            with self.subTest(ruta=ruta):
                self.assertEqual(self.client.get(reverse('app_admin:' + ruta, args=args)).status_code, 403)

    def test_granular_permissions_can_be_added_and_removed_in_user_admin(self):
        admin = User.objects.create_user(username='gestor_submodulos')
        self.client.force_login(admin)
        cuenta = Client()
        cuenta.force_login(self.usuario)
        editar = reverse('usuario_edit', args=[self.usuario.pk])
        detalle = reverse('usuario_detail', args=[self.usuario.pk])
        cotizaciones = reverse('app_admin:servicio_cotizaciones')
        incidencias = reverse('app_admin:incidencias_list')
        datos = {
            'username': self.usuario.username, 'email': self.usuario.email,
            'empresa': self.empresa.pk, 'rol': self.usuario.rol, 'is_active': 'on',
        }
        self.assertContains(self.client.get(editar), 'value="COTIZACIONES_SERVICIO"')
        for permisos in (['COTIZACIONES_SERVICIO', 'INCIDENCIAS'], ['INCIDENCIAS'], []):
            with self.subTest(permisos=permisos):
                respuesta = self.client.post(editar, {**datos, 'privilegios': permisos})
                self.assertRedirects(respuesta, detalle)
                self.usuario.refresh_from_db()
                self.assertCountEqual(self.usuario.modulos_asignados, permisos)
                self.assertEqual(cuenta.get(cotizaciones).status_code, 200 if 'COTIZACIONES_SERVICIO' in permisos else 403)
                self.assertEqual(cuenta.get(incidencias).status_code, 200 if 'INCIDENCIAS' in permisos else 403)
                if permisos == ['INCIDENCIAS']:
                    self.assertNotContains(cuenta.get(incidencias), f'href="{cotizaciones}"')
