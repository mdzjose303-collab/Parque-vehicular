from django.test import TestCase, Client
from django.urls import reverse
from core.models import User, TagVehicular, Empresa, Vehiculo, OperacionVehicular


class TagDeleteTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='tag-manager', rol='ADMIN_TAGS_TARJETAS')
        self.client.force_login(self.user)
        self.tag = TagVehicular.objects.create(nombre='TAG de prueba')
        self.url = reverse('app_admin:tag_delete', args=[self.tag.pk])

    def test_unused_tag_is_deleted(self):
        self.assertEqual(self.client.post(self.url).status_code, 302)
        self.assertFalse(TagVehicular.objects.filter(pk=self.tag.pk).exists())

    def test_tag_in_use_is_preserved(self):
        self.tag.estado = 'EN_USO'
        self.tag.save()
        self.client.post(self.url)
        self.assertTrue(TagVehicular.objects.filter(pk=self.tag.pk).exists())

    def test_historical_operation_prevents_deletion(self):
        company = Empresa.objects.create(nombre='Empresa')
        vehicle = Vehiculo.objects.create(empresa_propietaria=company, placas='TEST-1')
        OperacionVehicular.objects.create(vehiculo=vehicle, tag=self.tag, tipo_movimiento='MANUAL', estado='CERRADA')
        self.client.post(self.url)
        self.assertTrue(TagVehicular.objects.filter(pk=self.tag.pk).exists())

    def test_get_cannot_delete(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertTrue(TagVehicular.objects.filter(pk=self.tag.pk).exists())

    def test_unauthorized_user_cannot_delete(self):
        user = User.objects.create_user(username='other-user', rol='NORMATIVO')
        self.client.force_login(user)
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.assertTrue(TagVehicular.objects.filter(pk=self.tag.pk).exists())

    def test_csrf_is_required(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.url).status_code, 403)
        self.assertTrue(TagVehicular.objects.filter(pk=self.tag.pk).exists())
