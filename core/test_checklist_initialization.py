from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from core.models import Checklist, Empresa, Vehiculo, OperacionVehicular


class ChecklistInitializationTests(TestCase):
    def initialize(self):
        initialize = import_module('core.migrations.0051_initialize_checklists').initialize_checklists
        initialize(apps, SimpleNamespace(connection=SimpleNamespace(alias='default')))

    def test_new_database_has_active_departure_and_return_forms(self):
        self.initialize()
        self.initialize()
        self.assertEqual(Checklist.objects.count(), 2)
        for stage in ('SALIDA', 'REGRESO'):
            checklist = Checklist.objects.get(tipo=stage, activo=True)
            self.assertTrue(checklist.items_json)

    def test_existing_questions_are_preserved(self):
        items = [{'key': 'custom', 'label': 'Pregunta personalizada', 'tipo': 'boolean'}]
        checklist = Checklist.objects.create(tipo='REGRESO', nombre='Propio', version='5', activo=False, items_json=items)
        self.initialize()
        checklist.refresh_from_db()
        self.assertTrue(checklist.activo)
        self.assertEqual(checklist.items_json, items)
        self.assertEqual(Checklist.objects.filter(tipo='REGRESO').count(), 1)

    def test_plate_and_code_open_forms_after_initialization(self):
        company = Empresa.objects.create(nombre='Empresa')
        vehicle = Vehiculo.objects.create(empresa_propietaria=company, placas='HLI-00-00')
        operation = OperacionVehicular.objects.create(
            vehiculo=vehicle, estado='ABIERTA', tipo_movimiento='MANUAL',
            mobile_checklist_code='123456', mobile_checklist_token='departure-token',
        )
        self.initialize()
        departure = self.client.post(reverse('mobile:codigo_abrir'), {'codigo': '123456'}, follow=True)
        self.assertEqual(departure.status_code, 200)
        self.assertTemplateUsed(departure, 'mobile/checklist.html')
        operation.mobile_checklist_completed_at = timezone.now()
        operation.save()
        returned = self.client.post(reverse('mobile:regreso_placas'), {'placas': 'HLI0000'}, follow=True)
        self.assertEqual(returned.status_code, 200)
        self.assertTemplateUsed(returned, 'mobile/regreso.html')
