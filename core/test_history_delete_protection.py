from django.contrib.auth.hashers import make_password
from django.test import TestCase
from django.urls import reverse

from core.models import (
    ArticuloCochera,
    Conductor,
    Empresa,
    OperacionVehicular,
    ServicioVehicular,
    UsoCochera,
    User,
    Vehiculo,
)


class HistoryDeleteProtectionTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='history-admin', password='test-pass', rol='ADMIN',
        )
        self.company = Empresa.objects.create(nombre='Empresa historial')
        self.vehicle = Vehiculo.objects.create(
            empresa_propietaria=self.company, placas='HIS-001', nombre_vehiculo='Historial',
        )
        self.client.force_login(self.admin)

    def test_service_can_be_deleted_from_history(self):
        service = ServicioVehicular.objects.create(vehiculo=self.vehicle)

        response = self.client.post(
            reverse('app_admin:servicio_delete', args=[service.pk]), follow=True,
        )

        self.assertFalse(ServicioVehicular.objects.filter(pk=service.pk).exists())
        self.assertContains(response, 'Servicio eliminado del historial')

    def test_service_history_protection_requires_post(self):
        service = ServicioVehicular.objects.create(vehiculo=self.vehicle)
        self.assertEqual(
            self.client.get(reverse('app_admin:servicio_delete', args=[service.pk])).status_code,
            405,
        )

    def test_driver_with_open_trip_is_preserved_with_reason(self):
        driver = Conductor.objects.create(
            empresa=self.company,
            nombre='Conductor histórico',
            activo=False,
            numero_identificacion='HIST-1',
            pin_hash=make_password('1234'),
        )
        OperacionVehicular.objects.create(
            vehiculo=self.vehicle,
            tipo_movimiento='MANUAL',
            estado='ABIERTA',
            conductor_externo_id=str(driver.pk),
            conductor_nombre=driver.nombre,
        )

        response = self.client.post(
            reverse('app_admin:conductor_destroy', args=[driver.pk]), follow=True,
        )

        self.assertTrue(Conductor.objects.filter(pk=driver.pk).exists())
        self.assertContains(response, 'salidas pendientes del conductor')

    def test_user_is_deleted_and_garage_history_is_preserved(self):
        operator = User.objects.create_user(
            username='history-operator', password='test-pass', rol='ADMIN_SERVICIOS',
        )
        article = ArticuloCochera.objects.create(
            nombre='Herramienta histórica', tipo='HERRAMIENTA', existencias=1,
        )
        uso = UsoCochera.objects.create(
            articulo=article, vehiculo=self.vehicle, usuario=operator, cantidad=1,
        )

        response = self.client.post(reverse('usuario_delete', args=[operator.pk]), follow=True)

        self.assertFalse(User.objects.filter(pk=operator.pk).exists())
        uso.refresh_from_db()
        self.assertIsNone(uso.usuario_id)
        self.assertEqual(uso.usuario_nombre, 'history-operator')
        self.assertContains(response, 'fue eliminado correctamente')
