from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.test import TestCase
from django.urls import reverse

from core.models import Conductor, Empresa


class DriverDeleteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username='driver-delete-admin', password='test-pass', rol='ADMIN'
        )
        cls.company = Empresa.objects.create(nombre='Empresa conductores')

    def setUp(self):
        self.client.force_login(self.user)

    def create_driver(self, activo=False):
        return Conductor.objects.create(
            empresa=self.company,
            activo=activo,
            nombre='Conductor eliminable',
            numero_identificacion='DEL-CON-1',
            pin_hash=make_password('1234'),
        )

    def test_list_shows_permanent_delete_button(self):
        driver = self.create_driver()

        response = self.client.get(reverse('app_admin:conductores_list'))

        self.assertContains(response, reverse('app_admin:conductor_destroy', args=[driver.id]))
        self.assertContains(response, '>Eliminar<', html=False)
        self.assertContains(response, 'background:#fff1f2')

    def test_driver_can_be_deleted_permanently(self):
        driver = self.create_driver()

        response = self.client.post(reverse('app_admin:conductor_destroy', args=[driver.id]))

        self.assertRedirects(response, reverse('app_admin:conductores_list'))
        self.assertFalse(Conductor.objects.filter(pk=driver.id).exists())

    def test_active_driver_cannot_be_deleted(self):
        driver = self.create_driver(activo=True)
        url = reverse('app_admin:conductor_destroy', args=[driver.id])

        self.assertNotContains(self.client.get(reverse('app_admin:conductores_list')), url)
        response = self.client.post(url, follow=True)

        self.assertContains(response, 'Da de baja al conductor')
        self.assertTrue(Conductor.objects.filter(pk=driver.id).exists())

    def test_permanent_delete_requires_post(self):
        driver = self.create_driver()

        response = self.client.get(reverse('app_admin:conductor_destroy', args=[driver.id]))

        self.assertEqual(response.status_code, 405)
        self.assertTrue(Conductor.objects.filter(pk=driver.id).exists())
