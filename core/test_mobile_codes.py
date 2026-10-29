from django.test import TestCase
from unittest.mock import patch
from core.models import Empresa, Vehiculo, OperacionVehicular
from core.services.mobile_codes import generate_mobile_code
from core.views.mobile_views import _generar_codigo_regreso
from core.views.tablet_views import _generar_codigo_checklist


class MobileCodeTests(TestCase):
    def test_both_generators_use_four_digits(self):
        for generator in (_generar_codigo_checklist, _generar_codigo_regreso):
            self.assertRegex(generator(), r'^[1-9][0-9]{3}$')

    def test_departure_and_return_codes_are_not_reused_while_open(self):
        company = Empresa.objects.create(nombre='Empresa')
        vehicle = Vehiculo.objects.create(empresa_propietaria=company, placas='TEST')
        operation = OperacionVehicular.objects.create(
            vehiculo=vehicle, tipo_movimiento='MANUAL', estado='ABIERTA',
            mobile_checklist_code='1000', mobile_regreso_code='1001',
        )
        with patch('core.services.mobile_codes.secrets.choice', side_effect=lambda values: values[0]):
            self.assertEqual(generate_mobile_code(), '1002')
            operation.estado = 'CERRADA'
            operation.save()
            self.assertEqual(generate_mobile_code(), '1000')
