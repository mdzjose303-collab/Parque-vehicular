import datetime
import base64
import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from core.models import Empresa, Vehiculo, VerificacionVehicular
from core.services.alerts import (
    _verification_period_state,
    primary_verification_alerts,
    verification_period_items,
)
from core.services.verification_calendar import (
    ensure_annual_verifications,
    ensure_vehicle_annual_verification,
    plate_ending,
    verification_schedule,
)
from core.services.vehicle_pdf import vehicle_pdf_response
from core.views.admin_views import validate_vehicle_photos


class VerificationCalendarTests(SimpleTestCase):
    def test_vehicle_photo_limit_is_four(self):
        photos = [
            SimpleUploadedFile(f'foto-{index}.jpg', b'photo', content_type='image/jpeg')
            for index in range(5)
        ]
        self.assertIsNotNone(validate_vehicle_photos(photos))
        self.assertIsNone(validate_vehicle_photos(photos[:2], existing_count=2))

    def test_calendar_matches_every_plate_group(self):
        expected = {
            '5': ('Amarillo', 'Enero - Febrero', 'Julio - Agosto'),
            '6': ('Amarillo', 'Enero - Febrero', 'Julio - Agosto'),
            '7': ('Rosa', 'Febrero - Marzo', 'Agosto - Septiembre'),
            '8': ('Rosa', 'Febrero - Marzo', 'Agosto - Septiembre'),
            '3': ('Rojo', 'Marzo - Abril', 'Septiembre - Octubre'),
            '4': ('Rojo', 'Marzo - Abril', 'Septiembre - Octubre'),
            '1': ('Verde', 'Abril - Mayo', 'Octubre - Noviembre'),
            '2': ('Verde', 'Abril - Mayo', 'Octubre - Noviembre'),
            '9': ('Azul', 'Mayo - Junio', 'Noviembre - Diciembre'),
            '0': ('Azul', 'Mayo - Junio', 'Noviembre - Diciembre'),
        }
        for ending, values in expected.items():
            schedule = verification_schedule(f'ABC-12{ending}', 2027)
            self.assertEqual(schedule['color_nombre'], values[0])
            self.assertEqual(schedule['periodos'][0]['rango_fechas'], values[1])
            self.assertEqual(schedule['periodos'][1]['rango_fechas'], values[2])

    def test_last_numeric_character_is_used(self):
        self.assertEqual(plate_ending('ABC-56-X'), '6')
        self.assertEqual(plate_ending('4A'), '4')
        self.assertEqual(plate_ending('4-A'), '4')
        self.assertEqual(plate_ending('ABC-4-A'), '4')
        self.assertEqual(verification_schedule('ABC-4-A', 2027)['color_nombre'], 'Rojo')

    def test_warning_starts_on_first_day_and_counts_remaining_time(self):
        start = datetime.date(2027, 1, 1)
        limit = datetime.date(2027, 2, 28)
        with patch('core.services.alerts.timezone.localdate', return_value=datetime.date(2026, 12, 31)):
            state = _verification_period_state(start, limit)
            self.assertEqual(state['estado_visual'], 'programada')
            self.assertFalse(state['requiere_atencion'])
        with patch('core.services.alerts.timezone.localdate', return_value=start):
            state = _verification_period_state(start, limit)
            self.assertEqual(state['estado_visual'], 'atencion')
            self.assertTrue(state['requiere_atencion'])
            self.assertIn('58 días', state['detalle_alerta'])
        with patch('core.services.alerts.timezone.localdate', return_value=datetime.date(2027, 3, 1)):
            state = _verification_period_state(start, limit)
            self.assertEqual(state['estado_visual'], 'vencida')

    def test_only_most_urgent_period_is_shown_per_vehicle(self):
        vehicle = type('Vehicle', (), {'id': 7})()
        periods = [
            {
                'vehiculo': vehicle, 'requiere_atencion': True,
                'estado_visual': 'atencion', 'fecha_limite': datetime.date(2026, 10, 31),
                'periodo_numero': 2,
            },
            {
                'vehiculo': vehicle, 'requiere_atencion': True,
                'estado_visual': 'vencida', 'fecha_limite': datetime.date(2026, 4, 30),
                'periodo_numero': 1,
            },
        ]

        alerts = primary_verification_alerts(periods)

        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]['periodo_numero'], 1)


class VerificationFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username='verification-admin', password='test-pass', rol='ADMIN'
        )
        company = Empresa.objects.create(nombre='Empresa calendario')
        cls.vehicle = Vehiculo.objects.create(
            empresa_propietaria=company,
            placas='ABC-126',
            nombre_vehiculo='Unidad amarilla',
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_new_vehicle_gets_current_year_verification_immediately(self):
        verification, created = ensure_vehicle_annual_verification(self.vehicle, 2026)

        self.assertTrue(created)
        self.assertEqual(verification.anio, 2026)
        self.assertEqual(verification.fechas_1er_periodo, 'Enero - Febrero')
        self.assertEqual(verification.fechas_2do_periodo, 'Julio - Agosto')

    def test_vehicle_plate_is_always_saved_in_uppercase(self):
        self.vehicle.placas = 'gfd-658-a'
        self.vehicle.save()

        self.vehicle.refresh_from_db()
        self.assertEqual(self.vehicle.placas, 'GFD-658-A')

    def test_vehicle_pdf_includes_uploaded_photos(self):
        png = base64.b64decode(
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
        )
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            self.vehicle.fotos.create(
                archivo=SimpleUploadedFile('vehiculo.png', png, content_type='image/png')
            )
            response = vehicle_pdf_response(self.vehicle)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertGreater(len(response.content), 1000)

    def test_annual_records_are_created_once_and_old_years_remain(self):
        old_record = VerificacionVehicular.objects.create(
            vehiculo=self.vehicle,
            anio=2025,
            fechas_1er_periodo='Enero - Febrero',
            fechas_2do_periodo='Julio - Agosto',
        )

        self.assertEqual(ensure_annual_verifications(2026), 1)
        self.assertEqual(ensure_annual_verifications(2026), 0)
        self.assertEqual(
            VerificacionVehicular.objects.filter(vehiculo=self.vehicle, anio=2026).count(),
            1,
        )
        self.assertTrue(VerificacionVehicular.objects.filter(pk=old_record.pk).exists())

    def test_vehicle_history_shows_all_years_and_both_periods(self):
        older = VerificacionVehicular.objects.create(
            vehiculo=self.vehicle,
            anio=2025,
            fechas_1er_periodo='Enero - Febrero',
            fechas_2do_periodo='Julio - Agosto',
            fecha_verificacion=datetime.date(2025, 2, 10),
            fecha_verificacion_2do_periodo=datetime.date(2025, 8, 12),
            importe_1er_periodo='700.00',
            importe_2do_periodo='800.00',
            realizado_1er_periodo_at=datetime.datetime(2025, 2, 10, 12, 0, tzinfo=datetime.timezone.utc),
            realizado_2do_periodo_at=datetime.datetime(2025, 8, 12, 12, 0, tzinfo=datetime.timezone.utc),
        )
        current = VerificacionVehicular.objects.create(
            vehiculo=self.vehicle,
            anio=2026,
            fechas_1er_periodo='Enero - Febrero',
            fechas_2do_periodo='Julio - Agosto',
        )

        detail_response = self.client.get(reverse('app_admin:verificacion_detail', args=[current.id]))
        self.assertContains(detail_response, 'Historial de verificaciones')

        response = self.client.get(reverse('app_admin:verificacion_historial', args=[current.id]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item['verificacion'].anio for item in response.context['historial']], [2026, 2025])
        self.assertEqual(len(response.context['historial'][0]['periodos']), 2)
        self.assertEqual(len(response.context['historial'][1]['periodos']), 2)
        self.assertContains(response, '10/02/2025')
        self.assertContains(response, '12/08/2025')
        self.assertContains(response, str(older.anio))

        pdf_response = self.client.get(
            reverse('app_admin:verificacion_historial_completo_pdf', args=[current.id])
        )
        self.assertEqual(pdf_response.status_code, 200)
        self.assertEqual(pdf_response['Content-Type'], 'application/pdf')
        self.assertIn('historial_verificaciones_ABC-126.pdf', pdf_response['Content-Disposition'])
        self.assertGreater(len(pdf_response.content), 1000)

    @patch('core.views.admin_views.timezone.localdate', return_value=datetime.date(2026, 1, 1))
    def test_list_shows_only_one_current_year_card_per_vehicle(self, _localdate):
        VerificacionVehicular.objects.create(
            vehiculo=self.vehicle,
            anio=2025,
            fechas_1er_periodo='Enero - Febrero',
            fechas_2do_periodo='Julio - Agosto',
        )

        response = self.client.get(reverse('app_admin:verificaciones_list'))

        self.assertEqual(response.status_code, 200)
        current_records = response.context['verificaciones']
        self.assertEqual([record['anio'] for record in current_records], [2026])

    @patch('core.views.admin_views.timezone.localdate', return_value=datetime.date(2026, 1, 1))
    def test_deleted_verification_does_not_reappear(self, _localdate):
        ensure_annual_verifications(2026)
        verification = VerificacionVehicular.objects.get(vehiculo=self.vehicle, anio=2026)

        response = self.client.post(reverse('app_admin:verificacion_delete', args=[verification.id]))

        self.assertRedirects(response, reverse('app_admin:verificaciones_list'))
        verification.refresh_from_db()
        self.assertTrue(verification.eliminada)
        ensure_annual_verifications(2026)
        self.assertEqual(
            VerificacionVehicular.objects.filter(vehiculo=self.vehicle, anio=2026).count(),
            1,
        )
        list_response = self.client.get(reverse('app_admin:verificaciones_list'))
        self.assertEqual(len(list_response.context['verificaciones']), 0)

    def test_create_calculates_ranges_and_removes_manual_schedule_fields(self):
        response = self.client.get(reverse('app_admin:verificacion_create'))
        self.assertNotContains(response, 'name="fechas_1er_periodo"')
        self.assertNotContains(response, 'name="fecha_verificacion"')
        self.assertNotContains(response, 'name="estado"')

        response = self.client.post(reverse('app_admin:verificacion_create'), {
            'vehiculo_id': self.vehicle.id,
            'anio': 2027,
            'importe_1er_periodo': '500',
            'importe_2do_periodo': '600',
        })
        self.assertEqual(response.status_code, 302)
        verification = VerificacionVehicular.objects.get(vehiculo=self.vehicle, anio=2027)
        self.assertEqual(verification.fechas_1er_periodo, 'Enero - Febrero')
        self.assertEqual(verification.fechas_2do_periodo, 'Julio - Agosto')

        with patch('core.services.alerts.timezone.localdate', return_value=datetime.date(2027, 1, 1)):
            periods = verification_period_items([verification])
        self.assertEqual(periods[0]['estado_visual'], 'atencion')
        self.assertEqual(periods[1]['estado_visual'], 'programada')

    def test_confirmation_requires_real_date_and_positive_amount(self):
        verification = VerificacionVehicular.objects.create(
            vehiculo=self.vehicle,
            anio=2027,
            fechas_1er_periodo='Enero - Febrero',
            fechas_2do_periodo='Julio - Agosto',
        )
        url = reverse('app_admin:verificacion_periodo_realizado', args=[verification.id, 1])
        today = datetime.date(2027, 1, 15)
        with patch('django.utils.timezone.localdate', return_value=today):
            response = self.client.post(url, {
                'fecha_realizada': '2027-01-15',
                'importe_realizado': '',
            })
        self.assertEqual(response.status_code, 302)
        verification.refresh_from_db()
        self.assertIsNone(verification.realizado_1er_periodo_at)

        with patch('django.utils.timezone.localdate', return_value=today):
            response = self.client.post(url, {
                'fecha_realizada': '2027-01-15',
                'importe_realizado': '1250.50',
            })
        self.assertEqual(response.status_code, 302)
        verification.refresh_from_db()
        self.assertIsNotNone(verification.realizado_1er_periodo_at)
        self.assertEqual(verification.fecha_verificacion, today)
        self.assertEqual(str(verification.importe_1er_periodo), '1250.50')

