from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Checklist, Empresa, OperacionVehicular, TarjetaGasolina, User, Vehiculo, Conductor


class TarjetaGasolinaFlowTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nombre='Empresa combustible')
        self.vehiculo = Vehiculo.objects.create(
            empresa_propietaria=self.empresa, placas='GAS-001', estado='DISPONIBLE',
            kilometraje_actual=100, combustible_actual=75,
        )
        self.tarjeta = TarjetaGasolina.objects.create(nombre='GASOLINA 01')
        Checklist.objects.create(tipo='SALIDA', nombre='Salida', version='99', activo=True, items_json=[])
        Checklist.objects.create(tipo='REGRESO', nombre='Regreso', version='1', activo=True, items_json=[])

    def preparar_flujo_tablet(self):
        session = self.client.session
        session['tablet_operacion'] = {
            'vehiculo_id': self.vehiculo.pk,
            'conductor': {'id': '1', 'nombre': 'Conductor', 'empresa': 'Empresa combustible'},
            'movimiento': {'tipo': 'MANUAL', 'motivo': 'Viaje', 'destino': 'Destino', 'descripcion': '', 'servicio': None},
        }
        session.save()

    def crear_operacion(self, con_tarjeta=True):
        conductor = Conductor.objects.create(empresa=self.empresa, nombre='Conductor')
        self.client.force_login(User.objects.create_user(username='conductor_tarjeta', conductor=conductor))
        operacion = OperacionVehicular.objects.create(
            vehiculo=self.vehiculo,
            tarjeta_gasolina=self.tarjeta if con_tarjeta else None,
            tipo_movimiento='MANUAL', estado='ABIERTA', conductor_externo_id=str(conductor.pk),
            conductor_nombre='Conductor', motivo='Viaje', destino='Destino',
            hora_salida=timezone.now(), km_inicial=100,
            mobile_checklist_token='salida-gasolina', mobile_regreso_token='regreso-gasolina',
        )
        self.vehiculo.estado = 'EN_USO'
        self.vehiculo.save(update_fields=['estado'])
        if con_tarjeta:
            self.tarjeta.estado = 'EN_USO'
            self.tarjeta.save(update_fields=['estado'])
        return operacion

    def test_seleccion_opcional_reserva_tarjeta(self):
        self.preparar_flujo_tablet()
        response = self.client.post(reverse('tablet:finalizar_uso', args=[self.vehiculo.pk]), {
            'tarjeta_gasolina_id': str(self.tarjeta.pk),
        })
        self.assertEqual(response.status_code, 302)
        operacion = OperacionVehicular.objects.get(vehiculo=self.vehiculo)
        self.tarjeta.refresh_from_db()
        self.assertEqual(operacion.tarjeta_gasolina_id, self.tarjeta.pk)
        self.assertEqual(self.tarjeta.estado, 'EN_USO')

    def test_salida_sin_tarjeta_muestra_control_deshabilitado(self):
        self.crear_operacion(con_tarjeta=False)
        response = self.client.get(reverse('mobile:checklist', args=['salida-gasolina']))
        self.assertContains(response, 'Deshabilitado: este viaje no tiene tarjeta de gasolina asignada.')
        self.assertNotContains(response, 'name="tarjeta_gasolina_llevada"')

    def test_no_llevar_tarjeta_la_libera_y_deshabilita_devolucion(self):
        operacion = self.crear_operacion()
        response = self.client.post(reverse('mobile:checklist_guardar', args=['salida-gasolina']), {
            'km_inicial': '100', 'combustible_inicial': '75',
            'reporta_danio': '0', 'tarjeta_gasolina_llevada': '0',
        })
        self.assertEqual(response.status_code, 302)
        operacion.refresh_from_db()
        self.tarjeta.refresh_from_db()
        self.assertFalse(operacion.tarjeta_gasolina_llevada)
        self.assertEqual(self.tarjeta.estado, 'DISPONIBLE')
        response = self.client.get(reverse('mobile:regreso', args=['regreso-gasolina']))
        self.assertContains(response, 'Deshabilitado: este viaje salió sin tarjeta de gasolina.')

    def test_devolver_tarjeta_la_libera(self):
        operacion = self.crear_operacion()
        operacion.tarjeta_gasolina_llevada = True
        operacion.save(update_fields=['tarjeta_gasolina_llevada'])
        response = self.client.post(reverse('mobile:regreso_guardar', args=['regreso-gasolina']), {
            'km_final': '101', 'combustible_final': '75',
            'reporta_danio_regreso': '0', 'tarjeta_gasolina_devuelta': '1',
        })
        self.assertEqual(response.status_code, 302)
        operacion.refresh_from_db()
        self.tarjeta.refresh_from_db()
        self.assertTrue(operacion.tarjeta_gasolina_devuelta)
        self.assertEqual(self.tarjeta.estado, 'DISPONIBLE')


class TarjetaGasolinaAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='admin-gas', password='secret', rol=User.ROL_ADMIN)
        self.otro = User.objects.create_user(username='servicios-gas', password='secret', rol=User.ROL_SERVICIOS)

    def test_admin_puede_agregar_tarjeta_desde_submodulo_unificado(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('app_admin:vehiculos_list'))
        self.assertNotContains(response, 'data-admin-modal-title="Tarjetas de gasolina"')
        response = self.client.get(reverse('app_admin:recursos_viaje'))
        self.assertContains(response, 'Tarjetas de gasolina')
        response = self.client.post(reverse('app_admin:tarjetas_gasolina'), {'nombre': 'gasolina 02'})
        self.assertRedirects(response, reverse('app_admin:recursos_viaje'))
        self.assertTrue(TarjetaGasolina.objects.filter(nombre='GASOLINA 02').exists())

    def test_usuario_no_admin_no_ve_ni_abre_administracion(self):
        self.client.force_login(self.otro)
        response = self.client.get(reverse('app_admin:vehiculos_list'))
        self.assertNotContains(response, 'Tarjetas de gasolina')
        response = self.client.get(reverse('app_admin:tarjetas_gasolina'))
        self.assertEqual(response.status_code, 403)
