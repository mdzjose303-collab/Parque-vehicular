from django.test import TestCase
from django.urls import reverse

from core.models import Empresa, User


class EmpresaFormTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user(username='empresa-test', rol='ADMIN'))

    def test_create_reads_active_checkbox(self):
        for active in (True, False):
            with self.subTest(active=active):
                payload = {'nombre': f'Empresa nueva {active}'}
                if active:
                    payload['activo'] = 'on'
                response = self.client.post(reverse('app_admin:empresa_create'), payload)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(Empresa.objects.get(nombre=payload['nombre']).activo, active)

    def test_edit_reads_active_checkbox(self):
        company = Empresa.objects.create(nombre='Empresa original', activo=True)
        for active in (False, True):
            with self.subTest(active=active):
                payload = {'nombre': 'Empresa editada'}
                if active:
                    payload['activo'] = 'on'
                response = self.client.post(reverse('app_admin:empresa_edit', args=[company.pk]), payload)
                self.assertEqual(response.status_code, 302)
                company.refresh_from_db()
                self.assertEqual(company.activo, active)
                self.assertEqual(company.nombre, 'Empresa editada')

    def test_empty_name_does_not_create_company(self):
        response = self.client.post(reverse('app_admin:empresa_create'), {'nombre': '  ', 'activo': 'on'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Empresa.objects.exists())

    def test_modal_create_preserves_modal_response(self):
        response = self.client.post(reverse('app_admin:empresa_create') + '?modal=1', {'nombre': 'Empresa modal', 'activo': 'on'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Empresa.objects.get(nombre='Empresa modal').activo)
