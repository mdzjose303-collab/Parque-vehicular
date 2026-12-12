from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import CargaCombustible, ComisionViaje, Empresa, GastoComprobacion, OperacionVehicular, Vehiculo


class VehicleDeleteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username='vehicle-delete-admin', password='test-pass', rol='ADMIN'
        )
        cls.company = Empresa.objects.create(nombre='Empresa vehículos')

    def setUp(self):
        self.client.force_login(self.user)

    def test_delete_action_appears_only_after_retirement(self):
        vehicle = Vehiculo.objects.create(empresa_propietaria=self.company, placas='DEL-001')
        listado = reverse('app_admin:vehiculos_list')
        eliminar = reverse('app_admin:vehiculo_destroy', args=[vehicle.pk])

        self.assertNotContains(self.client.get(listado), eliminar)
        self.client.post(reverse('app_admin:vehiculo_delete', args=[vehicle.pk]))
        self.assertContains(self.client.get(listado), eliminar)

    def test_direct_post_cannot_delete_a_vehicle_that_is_not_retired(self):
        vehicle = Vehiculo.objects.create(empresa_propietaria=self.company, placas='DEL-002')
        response = self.client.post(reverse('app_admin:vehiculo_destroy', args=[vehicle.pk]), follow=True)
        self.assertContains(response, 'Da de baja el vehículo')
        self.assertTrue(Vehiculo.objects.filter(pk=vehicle.pk).exists())

    def test_retired_vehicle_and_its_closed_history_are_deleted(self):
        vehicle = Vehiculo.objects.create(empresa_propietaria=self.company, placas='DEL-003', estado='BAJA')
        otro = Vehiculo.objects.create(empresa_propietaria=self.company, placas='DEL-004', estado='BAJA')
        operacion = OperacionVehicular.objects.create(vehiculo=vehicle, tipo_movimiento='MANUAL', estado='CERRADA')
        operacion_ajena = OperacionVehicular.objects.create(vehiculo=otro, tipo_movimiento='MANUAL', estado='CERRADA')
        comision = ComisionViaje.objects.create(operacion=operacion)
        carga = CargaCombustible.objects.create(operacion=operacion, monto='200.00', referencia=uuid4())
        gasto = GastoComprobacion.objects.create(
            comision=comision, fecha=timezone.localdate(), categoria='CASETA', concepto='Peaje',
            pago='TAG', monto='100.00',
        )

        response = self.client.post(reverse('app_admin:vehiculo_destroy', args=[vehicle.pk]))

        self.assertRedirects(response, reverse('app_admin:vehiculos_list'))
        for objeto in (vehicle, operacion, comision, carga, gasto):
            self.assertFalse(type(objeto).objects.filter(pk=objeto.pk).exists())
        self.assertTrue(OperacionVehicular.objects.filter(pk=operacion_ajena.pk).exists())

    def test_retired_vehicle_with_open_trip_keeps_its_history(self):
        vehicle = Vehiculo.objects.create(empresa_propietaria=self.company, placas='DEL-005', estado='BAJA')
        operacion = OperacionVehicular.objects.create(vehiculo=vehicle, tipo_movimiento='MANUAL', estado='ABIERTA')

        response = self.client.post(reverse('app_admin:vehiculo_destroy', args=[vehicle.pk]), follow=True)

        self.assertContains(response, 'Cierra las salidas')
        self.assertTrue(OperacionVehicular.objects.filter(pk=operacion.pk).exists())
