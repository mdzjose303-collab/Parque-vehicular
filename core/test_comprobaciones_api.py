from decimal import Decimal
from uuid import uuid4

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import CargaCombustible, ComisionViaje, Empresa, GastoComprobacion, OperacionVehicular, Vehiculo


@override_settings(COMPROBACIONES_API_TOKEN='clave-exclusiva-de-pruebas')
class ComprobacionesApiTests(TestCase):
    def setUp(self):
        self.url = reverse('comprobaciones_api')
        self.auth = {'HTTP_AUTHORIZATION': 'Bearer clave-exclusiva-de-pruebas'}
        empresa = Empresa.objects.create(nombre='Empresa de integración')
        self.unidad = Vehiculo.objects.create(empresa_propietaria=empresa, placas='API-123')

    def crear_comprobacion(self):
        operacion = OperacionVehicular.objects.create(
            vehiculo=self.unidad, estado='CERRADA', conductor_nombre='Nombre no exportable',
            hora_salida=timezone.now(),
        )
        return ComisionViaje.objects.create(operacion=operacion, efectivo=Decimal('500.00'))

    def test_access_requires_token_and_only_allows_reading(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.client.get(self.url, HTTP_AUTHORIZATION='Bearer incorrecta').status_code, 401)
        self.assertEqual(self.client.post(self.url, **self.auth).status_code, 405)
        with override_settings(COMPROBACIONES_API_TOKEN=''):
            self.assertEqual(self.client.get(self.url, **self.auth).status_code, 503)

    def test_exports_exact_totals_and_supports_pagination(self):
        primera = self.crear_comprobacion()
        segunda = self.crear_comprobacion()
        CargaCombustible.objects.create(
            operacion=primera.operacion, monto=Decimal('199.99'), referencia=uuid4(), pago='EFECTIVO',
        )
        GastoComprobacion.objects.create(
            comision=primera, fecha=timezone.localdate(), categoria='CASETA',
            concepto='Caseta de prueba', pago='TAG', monto=Decimal('69.00'),
        )
        respuesta = self.client.get(self.url, {'limite': 1}, **self.auth)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('no-store', respuesta.headers['Cache-Control'])
        payload = respuesta.json()
        self.assertEqual(payload['siguiente_despues_de'], primera.pk)
        item = payload['comprobaciones'][0]
        self.assertEqual(item['gasto_total'], '268.99')
        self.assertEqual(item['saldo'], '300.01')
        self.assertEqual(sum(Decimal(gasto['monto']) for gasto in item['gastos']), Decimal('268.99'))
        self.assertNotContains(respuesta, 'Nombre no exportable')
        siguiente = self.client.get(self.url, {'despues_de': primera.pk}, **self.auth).json()
        self.assertEqual([item['id'] for item in siguiente['comprobaciones']], [segunda.pk])
        self.assertIsNone(siguiente['siguiente_despues_de'])
        self.assertEqual(self.client.get(self.url, {'limite': 51}, **self.auth).status_code, 400)
