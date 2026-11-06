from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from core.models import Empresa, Vehiculo, OperacionVehicular, TagVehicular, TarjetaGasolina


class TabletCancelTests(TestCase):
    def setUp(self):
        empresa = Empresa.objects.create(nombre='Prueba')
        self.vehicle = Vehiculo.objects.create(empresa_propietaria=empresa, placas='TEST', estado='EN_USO')
        self.tag = TagVehicular.objects.create(nombre='TAG prueba', estado='EN_USO')
        self.card = TarjetaGasolina.objects.create(nombre='Tarjeta prueba', estado='EN_USO')
        self.op = OperacionVehicular.objects.create(vehiculo=self.vehicle, tag=self.tag,
            tarjeta_gasolina=self.card, estado='ABIERTA', tipo_movimiento='MANUAL',
            conductor_externo_id='1', conductor_nombre='Prueba', motivo='Prueba', destino='Prueba',
            mobile_checklist_token='token', mobile_checklist_code='1234')
        session = self.client.session
        session['tablet_salida_cancelable'] = self.op.pk
        session.save()
        self.url = reverse('tablet:salida_cancelar', args=[self.op.pk])

    def test_cancel_releases_resources_and_preserves_history(self):
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 302)
        self.op.refresh_from_db()
        self.assertEqual(self.op.estado, 'CANCELADA')
        self.assertIsNone(self.op.mobile_checklist_code)
        self.assertIsNone(self.op.mobile_checklist_token)
        for resource in (self.vehicle, self.tag, self.card):
            resource.refresh_from_db()
            self.assertEqual(resource.estado, 'DISPONIBLE')
        self.assertEqual(self.client.post(self.url).status_code, 403)

    def test_other_session_cannot_cancel(self):
        self.assertEqual(Client().post(self.url).status_code, 403)
        self.op.refresh_from_db()
        self.assertEqual(self.op.estado, 'ABIERTA')

    def test_completed_checklist_cannot_cancel(self):
        self.op.mobile_checklist_completed_at = timezone.now()
        self.op.save()
        self.client.post(self.url)
        self.op.refresh_from_db()
        self.vehicle.refresh_from_db()
        self.assertEqual(self.op.estado, 'ABIERTA')
        self.assertEqual(self.vehicle.estado, 'EN_USO')

    def test_get_and_missing_csrf_rejected(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(Client(enforce_csrf_checks=True).post(self.url).status_code, 403)

    def test_button_shown_for_pending_creator(self):
        response = self.client.get(reverse('tablet:confirmacion', args=[self.op.pk]))
        self.assertContains(response, 'Cancelar salida')
        self.assertNotContains(Client().get(reverse('tablet:confirmacion', args=[self.op.pk])), 'Cancelar salida')
