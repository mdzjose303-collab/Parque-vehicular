import base64
import datetime
import hashlib
import json
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase, SimpleTestCase, Client, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import (
    Empresa, OperacionVehicular, PushAlert, PushDelivery, PushSubscription,
    ServicioVehicular, TagVehicular, TarjetaGasolina, User, Vehiculo,
)
from core.services.webpush import (
    alert_record, current_alerts, dispatch_notifications, queue_resource_checkout_alert,
    synchronize_alerts, validate_subscription,
)


def sample_subscription():
    return {
        'endpoint': 'https://fcm.googleapis.com/fcm/send/test-device',
        'keys': {
            'p256dh': base64.urlsafe_b64encode(b'\x04' + b'k' * 64).rstrip(b'=').decode(),
            'auth': base64.urlsafe_b64encode(b'a' * 16).rstrip(b'=').decode(),
        },
    }


class PushRuleTests(SimpleTestCase):
    def service_records(self, service):
        with patch('core.services.webpush.service_alerts', return_value=[service]), \
             patch('core.services.webpush.license_alerts', return_value=[]), \
             patch('core.services.webpush.verification_alerts', return_value=[]), \
             patch('core.services.webpush.PolizaSeguro.objects') as policies:
            policies.select_related.return_value.filter.return_value = []
            return list(current_alerts())

    def test_km_threshold_and_time_are_independent(self):
        vehicle = Vehiculo(pk=1, placas='TEST-1', kilometraje_actual=9999)
        service = ServicioVehicular(
            pk=1, vehiculo=vehicle, categoria='MOTOR_AFINACION',
            kilometraje=0, proximo_servicio_km=20000,
        )
        self.assertEqual(self.service_records(service), [])
        vehicle.kilometraje_actual = 10000
        km = self.service_records(service)
        self.assertEqual(len(km), 1)
        self.assertIn('por km', km[0]['title'])
        with patch('django.utils.timezone.localdate', return_value=datetime.date(2026, 10, 28)):
            service.proximo_servicio_fecha = datetime.date(2027, 4, 28)
            records = self.service_records(service)
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]['fingerprint'], km[0]['fingerprint'])
        self.assertIn('por tiempo', records[1]['title'])
        vehicle.kilometraje_actual = 20000
        overdue = self.service_records(service)
        self.assertNotEqual(overdue[0]['fingerprint'], km[0]['fingerprint'])

    def test_other_service_categories_do_not_generate_maintenance_push(self):
        service = ServicioVehicular(pk=1, vehiculo=Vehiculo(pk=1), categoria='LLANTAS', proximo_servicio_km=0)
        self.assertEqual(self.service_records(service), [])

    def test_subscription_rejects_local_and_arbitrary_network_targets(self):
        for endpoint in ['http://127.0.0.1/', 'https://127.0.0.1/', 'https://example.com/',
                         'https://fcm.googleapis.com.attacker.invalid/', 'https://user@fcm.googleapis.com/']:
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                validate_subscription({**sample_subscription(), 'endpoint': endpoint})
        self.assertEqual(validate_subscription(sample_subscription()), sample_subscription())


class PushDeliveryTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.override = override_settings(WEBPUSH_PRIVATE_KEY_PATH=Path(self.temp.name) / 'push.pem')
        self.override.enable()
        self.addCleanup(self.override.disable)
        call_command('configurar_push', verbosity=0)
        self.user = User.objects.create_user(username='push-admin', rol='ADMIN')
        info = sample_subscription()
        self.sub = PushSubscription.objects.create(
            user=self.user, subscription=info,
            endpoint_hash=hashlib.sha256(info['endpoint'].encode()).hexdigest(),
        )
        self.record = alert_record('service:1:km:20000:warning', 'SERVICIOS', 'Servicio por km', 'Faltan 10000 km', '/admin/servicios-vehiculares/')

    def test_one_delivery_per_device_and_alert_with_no_daily_duplicates(self):
        sender = Mock()
        synchronize_alerts([self.record])
        self.assertEqual(dispatch_notifications(sender), 1)
        synchronize_alerts([self.record])
        self.assertEqual(dispatch_notifications(sender), 0)
        self.assertEqual(sender.call_count, 1)
        self.assertEqual(PushDelivery.objects.get().status, 'sent')
        # La segunda condición (tiempo) debe generar otra notificación.
        other = alert_record('service:1:time:2027-04-28:warning', 'SERVICIOS', 'Tiempo', 'Próximo', '/')
        synchronize_alerts([self.record, other])
        self.assertEqual(dispatch_notifications(sender), 1)

    def test_permissions_and_inactive_users_are_checked_at_send_time(self):
        synchronize_alerts([self.record])
        self.user.rol = 'NORMATIVO'
        self.user.privilegios = ['CONDUCTORES']
        self.user.save()
        sender = Mock()
        self.assertEqual(dispatch_notifications(sender), 0)
        self.user.rol = 'ADMIN'
        self.user.is_active = False
        self.user.save()
        self.assertEqual(dispatch_notifications(sender), 0)
        sender.assert_not_called()

    def test_resolved_alert_is_not_delivered(self):
        synchronize_alerts([self.record])
        synchronize_alerts([])
        self.assertEqual(dispatch_notifications(Mock()), 0)

    def test_expired_subscription_is_removed_from_future_sends(self):
        from pywebpush import WebPushException
        synchronize_alerts([self.record])
        sender = Mock(side_effect=WebPushException('Expired', response=Mock(status_code=410)))
        self.assertEqual(dispatch_notifications(sender), 0)
        self.sub.refresh_from_db()
        self.assertFalse(self.sub.active)
        self.assertEqual(PushDelivery.objects.get().status, 'expired')

    def test_temporary_failure_is_retried_and_not_marked_sent(self):
        synchronize_alerts([self.record])
        sender = Mock(side_effect=ConnectionError('offline'))
        self.assertEqual(dispatch_notifications(sender), 0)
        delivery = PushDelivery.objects.get()
        self.assertEqual(delivery.status, 'pending')
        self.assertIsNone(delivery.sent_at)
        self.assertGreater(delivery.next_attempt_at, timezone.now())
        self.assertEqual(dispatch_notifications(sender), 0)
        self.assertEqual(sender.call_count, 1)
        PushDelivery.objects.update(next_attempt_at=timezone.now())
        self.assertEqual(dispatch_notifications(Mock()), 1)

    def test_real_library_encrypts_and_signs_payload(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        recipient = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint,
        )
        info = sample_subscription()
        info['keys']['p256dh'] = base64.urlsafe_b64encode(recipient).rstrip(b'=').decode()
        self.sub.subscription = info
        self.sub.save()
        synchronize_alerts([self.record])
        with patch('requests.post', return_value=Mock(status_code=201, text='', headers={})) as post:
            self.assertEqual(dispatch_notifications(), 1)
        payload = post.call_args.kwargs
        self.assertIsInstance(payload['data'], bytes)
        self.assertNotIn(b'Faltan', payload['data'])
        self.assertIn('Authorization', payload['headers'])
        self.assertEqual(payload['timeout'], 15)

    def test_enable_status_disable_logout_and_other_user_isolation(self):
        self.client.force_login(self.user)
        endpoint = reverse('push_subscription')
        payload = {'action': 'enable', 'subscription': sample_subscription()}
        self.assertTrue(self.client.post(endpoint, json.dumps(payload), content_type='application/json').json()['active'])
        other = User.objects.create_user(username='another-admin', rol='ADMIN')
        stranger = Client()
        stranger.force_login(other)
        payload['action'] = 'disable'
        stranger.post(endpoint, json.dumps(payload), content_type='application/json')
        self.sub.refresh_from_db()
        self.assertTrue(self.sub.active)
        self.client.get(reverse('logout'))
        self.sub.refresh_from_db()
        self.assertFalse(self.sub.active)

    def test_anonymous_cannot_subscribe_and_csrf_is_required(self):
        self.assertEqual(self.client.post(reverse('push_subscription')).status_code, 302)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        self.assertEqual(strict.post(reverse('push_subscription'), '{}', content_type='application/json').status_code, 403)

    def test_preferences_manifest_and_worker_render(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('push_preferences')), 'Activar en este dispositivo')
        worker = self.client.get(reverse('push_worker'))
        self.assertEqual(worker['Service-Worker-Allowed'], '/')
        self.assertIn('no-store', worker['Cache-Control'])
        self.assertEqual(self.client.get(reverse('push_manifest')).json()['display'], 'standalone')

    def test_configuration_preserves_existing_private_key(self):
        before = settings.WEBPUSH_PRIVATE_KEY_PATH.read_bytes()
        call_command('configurar_push', verbosity=0)
        self.assertEqual(settings.WEBPUSH_PRIVATE_KEY_PATH.read_bytes(), before)

    def test_device_test_sends_only_to_its_owner_and_is_throttled(self):
        self.client.force_login(self.user)
        payload = json.dumps({'action': 'test', 'subscription': sample_subscription()})
        with patch('pywebpush.webpush', create=True) as sender:
            response = self.client.post(reverse('push_subscription'), payload, content_type='application/json')
            self.assertEqual(response.status_code, 200)
            sender.assert_called_once()
            self.assertEqual(self.client.post(reverse('push_subscription'), payload, content_type='application/json').status_code, 429)
        other = User.objects.create_user(username='not-owner', rol='ADMIN')
        self.client.force_login(other)
        with patch('pywebpush.webpush', create=True) as sender:
            self.assertEqual(self.client.post(reverse('push_subscription'), payload, content_type='application/json').status_code, 409)
            sender.assert_not_called()

    def test_resource_checkout_alert_names_tag_card_driver_and_vehicle(self):
        company = Empresa.objects.create(nombre='Empresa recursos')
        vehicle = Vehiculo.objects.create(
            empresa_propietaria=company, placas='REC-001', nombre_vehiculo='Unidad recursos',
        )
        tag = TagVehicular.objects.create(nombre='TAG NORTE')
        card = TarjetaGasolina.objects.create(nombre='GASOLINA 7')
        operation = OperacionVehicular.objects.create(
            vehiculo=vehicle, tag=tag, tarjeta_gasolina=card,
            tag_llevado=True, tarjeta_gasolina_llevada=True,
            tipo_movimiento='MANUAL', estado='ABIERTA', conductor_nombre='Juan Pérez',
        )

        alert = queue_resource_checkout_alert(operation.pk)
        duplicate = queue_resource_checkout_alert(operation.pk)

        self.assertEqual(alert.pk, duplicate.pk)
        self.assertEqual(PushAlert.objects.filter(module='RECURSOS_VIAJE').count(), 1)
        self.assertIn('Juan Pérez', alert.body)
        self.assertIn('TAG NORTE', alert.body)
        self.assertIn('tarjeta GASOLINA 7', alert.body)
        self.assertIn('REC-001', alert.body)
        self.assertEqual(PushDelivery.objects.filter(alert=alert).count(), 1)
        self.assertEqual(dispatch_notifications(Mock()), 1)

    def test_resource_alert_is_preserved_for_one_day_and_none_created_without_resources(self):
        company = Empresa.objects.create(nombre='Empresa sin recursos')
        vehicle = Vehiculo.objects.create(empresa_propietaria=company, placas='NONE-1')
        operation = OperacionVehicular.objects.create(
            vehiculo=vehicle, tipo_movimiento='MANUAL', estado='ABIERTA',
            conductor_nombre='Sin recursos',
        )
        self.assertIsNone(queue_resource_checkout_alert(operation.pk))

        tag = TagVehicular.objects.create(nombre='TAG TEMPORAL')
        operation.tag = tag
        operation.tag_llevado = True
        operation.save(update_fields=['tag', 'tag_llevado'])
        alert = queue_resource_checkout_alert(operation.pk)
        synchronize_alerts([])
        alert.refresh_from_db()
        self.assertTrue(alert.active)
        PushAlert.objects.filter(pk=alert.pk).update(
            created_at=timezone.now() - datetime.timedelta(days=2),
        )
        synchronize_alerts([])
        alert.refresh_from_db()
        self.assertFalse(alert.active)
