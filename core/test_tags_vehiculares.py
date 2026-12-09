from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Checklist, Empresa, OperacionVehicular, TagVehicular, Vehiculo, Conductor, User


class TagVehicularFlowTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nombre='Empresa TAG')
        self.vehiculo = Vehiculo.objects.create(
            empresa_propietaria=self.empresa,
            placas='TAG-001',
            estado='DISPONIBLE',
            kilometraje_actual=100,
            combustible_actual=75,
        )
        self.tag = TagVehicular.objects.order_by('id').first()
        if not self.tag:
            self.tag = TagVehicular.objects.create(nombre='TAG 1')
        self.checklist = Checklist.objects.create(
            tipo='REGRESO', nombre='Regreso', version='1', activo=True, items_json=[]
        )
        self.checklist_salida = Checklist.objects.create(
            tipo='SALIDA', nombre='Salida', version='99', activo=True, items_json=[]
        )

    def crear_operacion(self, con_tag=True):
        conductor = Conductor.objects.create(empresa=self.empresa, nombre='Conductor')
        self.client.force_login(User.objects.create_user(username='conductor_tag', conductor=conductor))
        operacion = OperacionVehicular.objects.create(
            vehiculo=self.vehiculo,
            tag=self.tag if con_tag else None,
            tipo_movimiento='MANUAL',
            estado='ABIERTA',
            conductor_nombre='Conductor', conductor_externo_id=str(conductor.pk),
            motivo='Viaje',
            destino='Destino',
            hora_salida=timezone.now(),
            km_inicial=100,
            mobile_checklist_token='token-salida',
            mobile_regreso_token='token-regreso',
        )
        self.vehiculo.estado = 'EN_USO'
        self.vehiculo.save(update_fields=['estado'])
        if con_tag:
            self.tag.estado = 'EN_USO'
            self.tag.save(update_fields=['estado'])
        return operacion

    def preparar_flujo_tablet(self):
        session = self.client.session
        session['tablet_operacion'] = {
            'vehiculo_id': self.vehiculo.pk,
            'conductor': {'id': '1', 'nombre': 'Conductor', 'empresa': 'Empresa TAG'},
            'movimiento': {
                'tipo': 'MANUAL', 'motivo': 'Viaje largo', 'destino': 'Destino',
                'descripcion': '', 'servicio': None,
            },
        }
        session.save()

    def test_seleccionar_tag_en_salida_lo_reserva(self):
        self.preparar_flujo_tablet()
        response = self.client.post(
            reverse('tablet:finalizar_uso', args=[self.vehiculo.pk]),
            {'tag_id': str(self.tag.pk)},
        )
        self.assertEqual(response.status_code, 302)
        operacion = OperacionVehicular.objects.get(vehiculo=self.vehiculo)
        self.tag.refresh_from_db()
        self.assertEqual(operacion.tag_id, self.tag.pk)
        self.assertEqual(self.tag.estado, 'EN_USO')

    def test_tag_en_uso_no_puede_asignarse(self):
        self.tag.estado = 'EN_USO'
        self.tag.save(update_fields=['estado'])
        self.preparar_flujo_tablet()
        response = self.client.post(
            reverse('tablet:finalizar_uso', args=[self.vehiculo.pk]),
            {'tag_id': str(self.tag.pk)},
        )
        self.assertRedirects(
            response,
            reverse('tablet:resumen', args=[self.vehiculo.pk]),
            fetch_redirect_response=False,
        )
        self.assertFalse(OperacionVehicular.objects.filter(vehiculo=self.vehiculo).exists())

    def test_regreso_muestra_confirmacion_si_hay_tag(self):
        self.crear_operacion()
        response = self.client.get(reverse('mobile:regreso', args=['token-regreso']))
        self.assertContains(response, '¿Regresaste TAG 1?')
        self.assertContains(response, 'name="tag_devuelto"')

    def test_salida_muestra_confirmacion_si_hay_tag(self):
        self.crear_operacion()
        response = self.client.get(reverse('mobile:checklist', args=['token-salida']))
        self.assertContains(response, '¿Llevas TAG 1?')
        self.assertContains(response, 'name="tag_llevado"')

    def test_salida_sin_tag_muestra_campo_deshabilitado(self):
        self.crear_operacion(con_tag=False)
        response = self.client.get(reverse('mobile:checklist', args=['token-salida']))
        self.assertContains(response, 'Deshabilitado: este viaje no tiene TAG asignado.')
        self.assertNotContains(response, 'name="tag_llevado"')

    def test_confirmar_que_no_lleva_tag_lo_libera_y_deshabilita_entrada(self):
        operacion = self.crear_operacion()
        response = self.client.post(reverse('mobile:checklist_guardar', args=['token-salida']), {
            'km_inicial': '100',
            'combustible_inicial': '75',
            'reporta_danio': '0',
            'tag_llevado': '0',
        })
        self.assertEqual(response.status_code, 302)
        operacion.refresh_from_db()
        self.tag.refresh_from_db()
        self.assertFalse(operacion.tag_llevado)
        self.assertEqual(self.tag.estado, 'DISPONIBLE')
        response = self.client.get(reverse('mobile:regreso', args=['token-regreso']))
        self.assertContains(response, 'Deshabilitado: este viaje salió sin TAG.')
        self.assertNotContains(response, 'name="tag_devuelto"')

    def test_regreso_sin_tag_muestra_campo_deshabilitado(self):
        self.crear_operacion(con_tag=False)
        response = self.client.get(reverse('mobile:regreso', args=['token-regreso']))
        self.assertContains(response, 'Deshabilitado: este viaje salió sin TAG.')
        self.assertNotContains(response, 'name="tag_devuelto"')

    def test_devolver_tag_lo_libera_al_cerrar_entrada(self):
        operacion = self.crear_operacion()
        response = self.client.post(reverse('mobile:regreso_guardar', args=['token-regreso']), {
            'km_final': '101',
            'combustible_final': '75',
            'reporta_danio_regreso': '0',
            'tag_devuelto': '1',
        })
        self.assertEqual(response.status_code, 302)
        operacion.refresh_from_db()
        self.tag.refresh_from_db()
        self.assertEqual(operacion.estado, 'CERRADA')
        self.assertTrue(operacion.tag_devuelto)
        self.assertEqual(self.tag.estado, 'DISPONIBLE')

    def test_tag_no_devuelto_permanece_en_uso(self):
        operacion = self.crear_operacion()
        response = self.client.post(reverse('mobile:regreso_guardar', args=['token-regreso']), {
            'km_final': '101',
            'combustible_final': '75',
            'reporta_danio_regreso': '0',
            'tag_devuelto': '0',
        })
        self.assertEqual(response.status_code, 302)
        operacion.refresh_from_db()
        self.tag.refresh_from_db()
        self.assertFalse(operacion.tag_devuelto)
        self.assertEqual(self.tag.estado, 'EN_USO')
