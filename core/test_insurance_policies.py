import datetime
import shutil
import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from core.models import Empresa, PolizaSeguro, PolizaSeguroHistorial
from core.views.admin_views import _poliza_pdf_error


class InsurancePolicyTests(SimpleTestCase):
    def test_only_valid_pdf_is_accepted(self):
        valid = SimpleUploadedFile('poliza.pdf', b'%PDF-1.7 contenido', content_type='application/pdf')
        invalid = SimpleUploadedFile('poliza.pdf', b'archivo falso', content_type='application/pdf')
        self.assertIsNone(_poliza_pdf_error(valid))
        self.assertEqual(_poliza_pdf_error(invalid), 'El archivo seleccionado no es un PDF válido.')

    @patch('core.models.timezone.localdate')
    def test_policy_status_uses_expiration_date(self, localdate):
        localdate.return_value = datetime.date(2026, 10, 2)
        self.assertEqual(PolizaSeguro(fecha_fin=datetime.date(2026, 10, 1)).estado_vigencia, 'vencida')
        self.assertEqual(PolizaSeguro(fecha_fin=datetime.date(2026, 11, 1)).estado_vigencia, 'proxima')
        self.assertEqual(PolizaSeguro(fecha_fin=datetime.date(2027, 1, 1)).estado_vigencia, 'vigente')


class InsuranceEndorsementTests(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.settings_override = override_settings(MEDIA_ROOT=self.media_root)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.addCleanup(shutil.rmtree, self.media_root, True)
        self.admin = get_user_model().objects.create_user(
            username='policy-admin', password='test-pass', rol='ADMIN'
        )
        self.company = Empresa.objects.create(nombre='Flotilla con endoso', activo=True)
        self.client.force_login(self.admin)

    def _pdf(self, name):
        return SimpleUploadedFile(name, b'%PDF-1.7 documento', content_type='application/pdf')

    def test_policy_can_store_and_open_optional_endorsement(self):
        response = self.client.post(reverse('app_admin:poliza_seguro_create'), {
            'empresa_id': self.company.pk,
            'aseguradora': 'Seguros Uno',
            'numero_poliza': 'POL-100',
            'fecha_inicio': '2026-01-01',
            'fecha_fin': '2027-01-01',
            'archivo': self._pdf('poliza.pdf'),
            'archivo_endoso': self._pdf('endoso.pdf'),
        })

        self.assertEqual(response.status_code, 302)
        policy = PolizaSeguro.objects.get(numero_poliza='POL-100')
        self.assertTrue(policy.archivo_endoso.name.startswith('polizas_seguro/endosos/'))
        document = self.client.get(reverse('app_admin:poliza_seguro_endoso_pdf', args=[policy.pk]))
        self.assertEqual(document.status_code, 200)
        self.assertEqual(document['Content-Type'], 'application/pdf')

    def test_invalid_endorsement_is_rejected(self):
        invalid = SimpleUploadedFile('endoso.pdf', b'no es pdf', content_type='application/pdf')
        response = self.client.post(reverse('app_admin:poliza_seguro_create'), {
            'empresa_id': self.company.pk,
            'aseguradora': 'Seguros Dos',
            'numero_poliza': 'POL-200',
            'fecha_inicio': '2026-01-01',
            'fecha_fin': '2027-01-01',
            'archivo': self._pdf('poliza.pdf'),
            'archivo_endoso': invalid,
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'El archivo seleccionado para el endoso no es un PDF válido.')
        self.assertFalse(PolizaSeguro.objects.filter(numero_poliza='POL-200').exists())

    def test_replaced_policy_and_endorsement_remain_in_history(self):
        policy = PolizaSeguro.objects.create(
            empresa=self.company,
            aseguradora='Seguros Histórico',
            numero_poliza='POL-HIST',
            fecha_inicio=datetime.date(2026, 1, 1),
            fecha_fin=datetime.date(2027, 1, 1),
            archivo=self._pdf('poliza-anterior.pdf'),
            archivo_endoso=self._pdf('endoso-anterior.pdf'),
        )
        old_policy_name = policy.archivo.name
        old_endorsement_name = policy.archivo_endoso.name

        response = self.client.post(reverse('app_admin:poliza_seguro_edit', args=[policy.pk]), {
            'empresa_id': self.company.pk,
            'aseguradora': policy.aseguradora,
            'numero_poliza': policy.numero_poliza,
            'fecha_inicio': '2026-01-01',
            'fecha_fin': '2027-01-01',
            'archivo': self._pdf('poliza-actual.pdf'),
            'archivo_endoso': self._pdf('endoso-actual.pdf'),
        })

        self.assertEqual(response.status_code, 302)
        policy.refresh_from_db()
        history = PolizaSeguroHistorial.objects.get(poliza=policy)
        self.assertEqual(history.archivo.name, old_policy_name)
        self.assertEqual(history.archivo_endoso.name, old_endorsement_name)
        self.assertNotEqual(policy.archivo.name, old_policy_name)
        historical_policy = self.client.get(reverse(
            'app_admin:poliza_seguro_historial_pdf', args=[history.pk, 'poliza']
        ))
        historical_endorsement = self.client.get(reverse(
            'app_admin:poliza_seguro_historial_pdf', args=[history.pk, 'endoso']
        ))
        self.assertEqual(historical_policy.status_code, 200)
        self.assertEqual(historical_endorsement.status_code, 200)

    def test_detail_shows_current_documents_without_duplicated_fleet_table(self):
        first = PolizaSeguro.objects.create(
            empresa=self.company, aseguradora='Uno', numero_poliza='P-1',
            fecha_inicio=datetime.date(2025, 1, 1), fecha_fin=datetime.date(2025, 12, 31),
            archivo=self._pdf('uno.pdf'),
        )
        second = PolizaSeguro.objects.create(
            empresa=self.company, aseguradora='Dos', numero_poliza='P-2',
            fecha_inicio=datetime.date(2026, 1, 1), fecha_fin=datetime.date(2026, 12, 31),
            archivo=self._pdf('dos.pdf'), archivo_endoso=self._pdf('dos-endoso.pdf'),
        )

        response = self.client.get(reverse('app_admin:poliza_seguro_detail', args=[second.pk]))

        self.assertContains(response, 'Abrir última póliza')
        self.assertContains(response, 'Abrir último endoso')
        self.assertContains(response, second.numero_poliza)
        self.assertNotContains(response, 'Historial de pólizas de la flotilla')
        self.assertNotContains(response, first.numero_poliza)
