from django.test import RequestFactory, SimpleTestCase
from core.views.admin_views import _datos_caja_desde_post


class VehicleCargoTests(SimpleTestCase):
    def test_sedan_and_hatchback_ignore_cargo_even_if_submitted(self):
        request = RequestFactory().post('/', {
            'tiene_caja': '1', 'caja_largo': '4', 'caja_ancho': '2', 'caja_alto': '2',
        })
        for kind in ('SEDAN', 'Sedán', ' sedan ', 'HATCHBACK', 'Hatchback'):
            with self.subTest(kind=kind):
                self.assertEqual(_datos_caja_desde_post(request, kind), (False, None, None, None))

    def test_pickup_can_keep_cargo_dimensions(self):
        request = RequestFactory().post('/', {
            'tiene_caja': '1', 'caja_largo': '4', 'caja_ancho': '2', 'caja_alto': '2',
        })
        self.assertEqual(_datos_caja_desde_post(request, 'PICK-UP'), (True, '4', '2', '2'))

    def test_sedan_does_not_require_any_cargo_fields(self):
        request = RequestFactory().post('/', {})
        self.assertEqual(_datos_caja_desde_post(request, 'SEDAN'), (False, None, None, None))
