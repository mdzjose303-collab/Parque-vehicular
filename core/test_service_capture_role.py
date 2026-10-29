import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import Empresa, ServicioVehicular, Vehiculo
from core.services.alerts import latest_services_by_vehicle, service_alerts


User = get_user_model()


class ServiceCaptureRoleTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='capturista-taller',
            password='password-123',
            rol='CAPTURA_SERVICIOS',
        )
        self.empresa = Empresa.objects.create(nombre='Empresa Taller', activo=True)
        self.vehiculo = Vehiculo.objects.create(
            empresa_propietaria=self.empresa,
            placas='TST-123-A',
            nombre_vehiculo='Unidad de prueba',
            estado='DISPONIBLE',
            kilometraje_actual=50000,
        )
        self.client.force_login(self.user)

    def service_data(self, category='FRENOS'):
        return {
            'vehiculo_id': self.vehiculo.pk,
            'categoria': category,
            'fecha_servicio_realizado': '2026-10-20',
            'kilometraje': '51000',
            'proximo_servicio_km': '60000',
            'proximo_servicio_fecha': '2027-10-20',
            'atiende_kilometraje': '1',
            'atiende_tiempo': '1',
            'folio': 'F-123',
            'folio_fiscal': 'FF-456',
            'servicio_realizado_reportado': 'Cambio de balatas',
            'proveedor': 'Taller de prueba',
            'costo_con_iva': '1500.00',
        }

    def test_restricted_form_hides_tune_up_and_exclusive_fields(self):
        response = self.client.get(reverse('app_admin:servicio_create'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, '<option value="MOTOR_AFINACION"', html=False)
        self.assertNotContains(response, 'name="kilometraje"')
        self.assertNotContains(response, 'name="proximo_servicio_km"')
        self.assertNotContains(response, 'name="proximo_servicio_fecha"')
        self.assertNotContains(response, 'name="atiende_kilometraje"')
        self.assertNotContains(response, 'name="folio"')
        self.assertNotContains(response, 'name="folio_fiscal"')

    def test_restricted_role_cannot_forge_tune_up_service(self):
        response = self.client.post(
            reverse('app_admin:servicio_create'),
            self.service_data('MOTOR_AFINACION'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'no puede registrar servicios de Motor/Afinación')
        self.assertEqual(ServicioVehicular.objects.count(), 0)

    def test_restricted_role_creates_other_category_without_exclusive_data(self):
        response = self.client.post(
            reverse('app_admin:servicio_create'),
            self.service_data('FRENOS'),
        )

        self.assertRedirects(response, reverse('app_admin:servicios_list'))
        service = ServicioVehicular.objects.get()
        self.assertEqual(service.categoria, 'FRENOS')
        self.assertEqual(str(service.fecha_servicio_realizado), '2026-10-20')
        self.assertIsNone(service.kilometraje)
        self.assertIsNone(service.proximo_servicio_km)
        self.assertIsNone(service.proximo_servicio_fecha)
        self.assertFalse(service.atiende_kilometraje)
        self.assertFalse(service.atiende_tiempo)
        self.assertIsNone(service.folio)
        self.assertIsNone(service.folio_fiscal)
        self.assertEqual(service.servicio_realizado_reportado, 'Cambio de balatas')

    def test_restricted_role_cannot_open_analysis_or_edit(self):
        service = ServicioVehicular.objects.create(
            vehiculo=self.vehiculo,
            categoria='FRENOS',
            fecha_servicio_realizado=timezone.localdate(),
        )

        self.assertEqual(self.client.get(reverse('app_admin:servicio_analisis')).status_code, 403)
        self.assertEqual(self.client.get(reverse('app_admin:servicio_edit', args=[service.pk])).status_code, 403)

    def test_role_keeps_services_and_honors_assigned_extra_modules(self):
        self.user.privilegios = ['SERVICIOS', 'MOBILE']
        self.user.save(update_fields=['privilegios'])

        self.assertEqual(self.user.modulos_asignados, ('SERVICIOS', 'MOBILE'))
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 403)
        self.assertEqual(self.client.get(reverse('usuarios_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('mobile:codigo')).status_code, 200)


class MaintenanceCategoryRulesTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='admin-maintenance', password='password-123', rol='ADMIN'
        )
        self.empresa = Empresa.objects.create(nombre='Empresa Afinación', activo=True)
        self.vehiculo = Vehiculo.objects.create(
            empresa_propietaria=self.empresa,
            placas='AFI-456-B',
            estado='DISPONIBLE',
            kilometraje_actual=50000,
        )

    def test_non_tune_up_never_generates_countdown_or_alert(self):
        service = ServicioVehicular.objects.create(
            vehiculo=self.vehiculo,
            categoria='LLANTAS',
            fecha_servicio_realizado=timezone.localdate(),
            proximo_servicio_km=50000,
            proximo_servicio_fecha=timezone.localdate(),
        )

        self.assertFalse(service.requiereAtencion())
        self.assertIsNone(service.kmRestantesServicio())
        self.assertIsNone(service.diasRestantesServicio())

    def test_admin_submission_clears_next_service_for_other_categories(self):
        self.client.force_login(self.admin)

        response = self.client.post(reverse('app_admin:servicio_create'), {
            'vehiculo_id': self.vehiculo.pk,
            'categoria': 'CARROCERIA',
            'fecha_servicio_realizado': '2026-10-20',
            'proximo_servicio_km': '70000',
            'proximo_servicio_fecha': '2027-10-20',
            'atiende_kilometraje': '1',
            'atiende_tiempo': '1',
        })

        self.assertRedirects(response, reverse('app_admin:servicios_list'))
        service = ServicioVehicular.objects.get(categoria='CARROCERIA')
        self.assertIsNone(service.proximo_servicio_km)
        self.assertIsNone(service.proximo_servicio_fecha)
        self.assertFalse(service.atiende_kilometraje)
        self.assertFalse(service.atiende_tiempo)

    def test_tune_up_alert_survives_newer_non_tune_up_record(self):
        tune_up = ServicioVehicular.objects.create(
            vehiculo=self.vehiculo,
            categoria='MOTOR_AFINACION',
            fecha_servicio_realizado=timezone.localdate() - datetime.timedelta(days=5),
            proximo_servicio_fecha=timezone.localdate() + datetime.timedelta(days=1),
        )
        tires = ServicioVehicular.objects.create(
            vehiculo=self.vehiculo,
            categoria='LLANTAS',
            fecha_servicio_realizado=timezone.localdate(),
        )

        self.assertEqual(latest_services_by_vehicle()[self.vehiculo.pk], tires)
        self.assertIn(tune_up, service_alerts())

