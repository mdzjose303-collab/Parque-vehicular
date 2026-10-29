from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory, SimpleTestCase
from django.urls import reverse

from core.views import tablet_views


class TabletVehicleChangeTests(SimpleTestCase):
    def test_vehicle_change_preserves_driver_and_trip_details(self):
        request = RequestFactory().post('/tablet/operacion/cambiar-vehiculo/8/seleccionar/')
        SessionMiddleware(lambda req: None).process_request(request)
        original_flow = {
            'vehiculo_id': 3,
            'conductor': {'id': 21, 'nombre': 'Conductor de prueba'},
            'movimiento': {
                'tipo': 'MANUAL',
                'motivo': 'Entrega de paquete',
                'destino': 'Sucursal Centro',
            },
        }
        request.session['tablet_operacion'] = original_flow.copy()

        open_operations = Mock()
        open_operations.filter.return_value.exists.return_value = False
        new_vehicle = SimpleNamespace(
            pk=8,
            placas='ABC-123-A',
            estado='DISPONIBLE',
            operaciones_vehiculares=open_operations,
        )

        with patch.object(tablet_views, 'get_object_or_404', return_value=new_vehicle), patch.object(tablet_views.messages, 'success'):
            response = tablet_views.seleccionar_cambio_vehiculo(request, 8)

        saved_flow = request.session['tablet_operacion']
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('tablet:resumen', kwargs={'vehiculo_id': 8}))
        self.assertEqual(saved_flow['vehiculo_id'], 8)
        self.assertEqual(saved_flow['conductor'], original_flow['conductor'])
        self.assertEqual(saved_flow['movimiento'], original_flow['movimiento'])

