from django.test import TestCase, Client
from django.urls import reverse
from core.models import User, TagVehicular, TarjetaGasolina, Empresa, Vehiculo, OperacionVehicular


class TagDeleteTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='tag-manager', rol='ADMIN_TAGS_TARJETAS')
        self.client.force_login(self.user)
        self.tag = TagVehicular.objects.create(nombre='TAG de prueba')
        self.url = reverse('app_admin:tag_delete', args=[self.tag.pk])

    def test_unused_tag_is_deleted(self):
        self.assertEqual(self.client.post(self.url).status_code, 302)
        self.assertFalse(TagVehicular.objects.filter(pk=self.tag.pk).exists())

    def test_tag_in_use_can_be_deleted(self):
        self.tag.estado = 'EN_USO'
        self.tag.save()
        self.client.post(self.url)
        self.assertFalse(TagVehicular.objects.filter(pk=self.tag.pk).exists())

    def test_historical_operation_survives_tag_deletion(self):
        company = Empresa.objects.create(nombre='Empresa')
        vehicle = Vehiculo.objects.create(empresa_propietaria=company, placas='TEST-1')
        operation = OperacionVehicular.objects.create(vehiculo=vehicle, tag=self.tag, tipo_movimiento='MANUAL', estado='CERRADA')
        self.client.post(self.url)
        self.assertFalse(TagVehicular.objects.filter(pk=self.tag.pk).exists())
        operation.refresh_from_db()
        self.assertIsNone(operation.tag_id)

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


class FuelCardDeleteTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='fuel-card-manager', rol='ADMIN_TAGS_TARJETAS')
        self.client.force_login(self.user)
        self.card = TarjetaGasolina.objects.create(nombre='GASOLINA PRUEBA')
        self.url = reverse('app_admin:tarjeta_gasolina_delete', args=[self.card.pk])

    def test_unused_card_is_deleted(self):
        self.assertEqual(self.client.post(self.url).status_code, 302)
        self.assertFalse(TarjetaGasolina.objects.filter(pk=self.card.pk).exists())

    def test_card_in_use_can_be_deleted(self):
        self.card.estado = 'EN_USO'
        self.card.save(update_fields=['estado'])
        self.client.post(self.url)
        self.assertFalse(TarjetaGasolina.objects.filter(pk=self.card.pk).exists())

    def test_historical_operation_survives_card_deletion(self):
        company = Empresa.objects.create(nombre='Empresa tarjeta')
        vehicle = Vehiculo.objects.create(empresa_propietaria=company, placas='CARD-1')
        operation = OperacionVehicular.objects.create(
            vehiculo=vehicle, tarjeta_gasolina=self.card,
            tipo_movimiento='MANUAL', estado='CERRADA',
        )
        self.client.post(self.url)
        self.assertFalse(TarjetaGasolina.objects.filter(pk=self.card.pk).exists())
        operation.refresh_from_db()
        self.assertIsNone(operation.tarjeta_gasolina_id)

    def test_get_cannot_delete_card(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertTrue(TarjetaGasolina.objects.filter(pk=self.card.pk).exists())

    def test_admin_can_mark_unreturned_card_as_returned(self):
        company = Empresa.objects.create(nombre='Empresa devolución')
        vehicle = Vehiculo.objects.create(empresa_propietaria=company, placas='RETURN-1')
        operation = OperacionVehicular.objects.create(
            vehiculo=vehicle, tarjeta_gasolina=self.card,
            tarjeta_gasolina_llevada=True, tarjeta_gasolina_devuelta=False,
            tipo_movimiento='MANUAL', estado='CERRADA',
        )
        self.card.estado = 'EN_USO'
        self.card.save(update_fields=['estado'])

        response = self.client.post(
            reverse('app_admin:tarjeta_gasolina_devolver', args=[self.card.pk])
        )

        self.assertEqual(response.status_code, 302)
        self.card.refresh_from_db()
        operation.refresh_from_db()
        self.assertEqual(self.card.estado, 'DISPONIBLE')
        self.assertTrue(operation.tarjeta_gasolina_devuelta)
        self.assertIsNotNone(operation.tarjeta_gasolina_devuelta_en)
