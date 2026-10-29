from django.test import TestCase
from django.urls import reverse

from .models import TagVehicular, User


class TagAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='admin-tags', password='secret', rol=User.ROL_ADMIN,
        )
        self.otro_usuario = User.objects.create_user(
            username='servicios-tags', password='secret', rol=User.ROL_SERVICIOS,
        )
        for numero in range(1, 4):
            TagVehicular.objects.get_or_create(nombre=f'TAG {numero}')

    def test_submodulo_solo_aparece_para_administrador(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('app_admin:recursos_viaje'))
        self.assertContains(response, 'TAGs y tarjetas de gasolina')
        self.assertContains(response, 'Agregar TAG')

        response = self.client.get(reverse('app_admin:rutas_casetas_list'))
        self.assertNotContains(response, 'Agregar TAG')

        self.client.force_login(self.otro_usuario)
        response = self.client.get(reverse('app_admin:recursos_viaje'))
        self.assertEqual(response.status_code, 403)

    def test_administrador_ve_los_tres_tags_y_puede_agregar_otro(self):
        self.client.force_login(self.admin)
        url = reverse('app_admin:tags_vehiculares')
        response = self.client.get(url)
        self.assertContains(response, 'TAG 1')
        self.assertContains(response, 'TAG 2')
        self.assertContains(response, 'TAG 3')

        response = self.client.post(url, {'nombre': 'tag 4'})
        self.assertRedirects(response, reverse('app_admin:recursos_viaje'))
        self.assertTrue(TagVehicular.objects.filter(nombre='TAG 4').exists())

    def test_usuario_no_administrador_no_puede_gestionar_tags(self):
        self.client.force_login(self.otro_usuario)
        response = self.client.get(reverse('app_admin:tags_vehiculares'))
        self.assertEqual(response.status_code, 403)

    def test_no_permite_nombres_duplicados(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse('app_admin:tags_vehiculares'), {'nombre': ' tag 1 '})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Ya existe un TAG con el nombre TAG 1.')
        self.assertEqual(TagVehicular.objects.filter(nombre='TAG 1').count(), 1)
