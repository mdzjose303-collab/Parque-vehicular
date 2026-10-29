from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import Empresa, OperacionVehicular, Vehiculo


class VehicleDeleteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username='vehicle-delete-admin', password='test-pass', rol='ADMIN'
        )
        cls.company = Empresa.objects.create(nombre='Empresa vehículos')

    def setUp(self):
        self.client.force_login(self.user)

    def test_list_shows_low_and_permanent_delete_actions(self):
        vehicle = Vehiculo.objects.create(
            empresa_propietaria=self.company, placas='DEL-001', nombre_vehiculo='Unidad uno'
        )

        response = self.client.get(reverse('app_admin:vehiculos_list'))

        self.assertContains(response, 'Baja')
        self.assertContains(response, reverse('app_admin:vehiculo_destroy', args=[vehicle.id]))
        self.assertContains(response, '>Eliminar<', html=False)

    def test_vehicle_without_operations_can_be_deleted(self):
        vehicle = Vehiculo.objects.create(
            empresa_propietaria=self.company, placas='DEL-002', nombre_vehiculo='Unidad dos'
        )

        response = self.client.post(reverse('app_admin:vehiculo_destroy', args=[vehicle.id]))

        self.assertRedirects(response, reverse('app_admin:vehiculos_list'))
        self.assertFalse(Vehiculo.objects.filter(pk=vehicle.id).exists())

    def test_vehicle_with_operations_is_not_deleted(self):
        vehicle = Vehiculo.objects.create(
            empresa_propietaria=self.company, placas='DEL-003', nombre_vehiculo='Unidad tres'
        )
        OperacionVehicular.objects.create(
            vehiculo=vehicle,
            tipo_movimiento='MANUAL',
            estado='CERRADA',
            conductor_externo_id='CON-1',
            conductor_nombre='Conductor histórico',
            motivo='Prueba',
            destino='Destino',
            km_inicial=0,
            combustible_inicial=100,
        )

        response = self.client.post(reverse('app_admin:vehiculo_destroy', args=[vehicle.id]), follow=True)

        self.assertTrue(Vehiculo.objects.filter(pk=vehicle.id).exists())
        self.assertContains(response, 'No se puede eliminar el vehículo porque tiene movimientos registrados.')
