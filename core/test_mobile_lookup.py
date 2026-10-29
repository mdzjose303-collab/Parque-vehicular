from unittest.mock import patch
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from core.models import Empresa, Vehiculo, OperacionVehicular, Checklist


class MobileLookupTests(TestCase):
    def setUp(self):
        company = Empresa.objects.create(nombre='Empresa de prueba')
        self.vehicle = Vehiculo.objects.create(empresa_propietaria=company, placas='TEST-123')
        for stage in ('SALIDA', 'REGRESO'):
            Checklist.objects.create(tipo=stage, nombre=stage, version='1', items_json=[])

    def create_operation(self):
        session = self.client.session
        session['tablet_operacion'] = {'test': True}
        session.save()
        flow = {'conductor': {'id': '1', 'nombre': 'Conductor de prueba'},
                'movimiento': {'tipo': 'MANUAL', 'motivo': 'COMBUSTIBLE', 'destino': 'Destino'}}
        with patch('core.views.tablet_views._flujo_valido', return_value=flow):
            response = self.client.post(reverse('tablet:finalizar_uso', args=[self.vehicle.pk]))
        operation = OperacionVehicular.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(operation.estado, 'ABIERTA')
        self.assertEqual(len(operation.mobile_checklist_code), 4)
        return operation

    def test_generated_tablet_code_opens_mobile_checklist(self):
        operation = self.create_operation()
        response = self.client.post(reverse('mobile:codigo_abrir'), {'codigo': operation.mobile_checklist_code})
        self.assertRedirects(response, reverse('mobile:checklist', args=[operation.mobile_checklist_token]))

    def test_plate_lookup_finds_new_operation_ignoring_spaces_and_hyphens(self):
        operation = self.create_operation()
        operation.mobile_checklist_completed_at = timezone.now()
        operation.save()
        response = self.client.post(reverse('mobile:regreso_placas'), {'placas': ' test 123 '})
        operation.refresh_from_db()
        self.assertRedirects(response, reverse('mobile:regreso', args=[operation.mobile_regreso_token]))

    def test_completed_departure_code_opens_return(self):
        operation = self.create_operation()
        operation.mobile_checklist_completed_at = timezone.now()
        operation.save()
        response = self.client.post(reverse('mobile:codigo_abrir'), {'codigo': operation.mobile_checklist_code})
        operation.refresh_from_db()
        self.assertRedirects(response, reverse('mobile:regreso', args=[operation.mobile_regreso_token]))

    def test_closed_operation_is_not_reopened_by_code_or_plate(self):
        operation = self.create_operation()
        operation.estado = 'CERRADA'
        operation.save()
        for route, payload in [('mobile:codigo_abrir', {'codigo': operation.mobile_checklist_code}),
                               ('mobile:regreso_placas', {'placas': self.vehicle.placas})]:
            self.assertRedirects(self.client.post(reverse(route), payload), reverse('mobile:codigo'))
