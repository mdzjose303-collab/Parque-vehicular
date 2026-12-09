from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import Empresa, ServicioVehicular, Vehiculo


class ServiceCategoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username='category-test', password='test-pass')
        company = Empresa.objects.create(nombre='Empresa de prueba')
        cls.first = Vehiculo.objects.create(empresa_propietaria=company, placas='CAT-001', nombre_vehiculo='Unidad uno')
        cls.second = Vehiculo.objects.create(empresa_propietaria=company, placas='CAT-002', nombre_vehiculo='Unidad dos')
        ServicioVehicular.objects.create(vehiculo=cls.first, categoria='LLANTAS', fecha_servicio_realizado=date(2026, 1, 10), costo_con_iva=Decimal('1200.00'))
        ServicioVehicular.objects.create(vehiculo=cls.second, categoria='LLANTAS', fecha_servicio_realizado=date(2026, 1, 12), costo_con_iva=Decimal('800.00'))
        ServicioVehicular.objects.create(vehiculo=cls.second, categoria='ELECTRICO', fecha_servicio_realizado=date(2026, 2, 12), costo_con_iva=Decimal('500.00'))

    def setUp(self):
        self.client.force_login(self.user)

    def test_analysis_compares_all_vehicles_in_one_month(self):
        response = self.client.get(reverse('app_admin:servicio_analisis'), {'anio': 2026, 'mes': 1})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_gasto'], Decimal('2000.00'))
        self.assertEqual(response.context['por_vehiculo'][0]['vehiculo__placas'], 'CAT-001')
        self.assertEqual(response.context['lideres'][0]['categoria'], 'Llantas')
        self.assertEqual([item['placas'] for item in response.context['grafica_vehiculos']], ['CAT-001', 'CAT-002'])
        self.assertEqual(response.context['periodo_nombre'], 'Enero 2026')
        self.assertContains(response, 'Gastos por categoría y vehículo')
        self.assertContains(response, 'Gasto por vehículo · Enero 2026')
        self.assertContains(response, '<span class="service-chart-vehicle">Unidad uno</span>', html=True)
        self.assertContains(response, '<span class="service-chart-plates">CAT-001</span>', html=True)
        self.assertContains(response, '--label-height: 76px')
        self.assertContains(response, '<option value="">Todos</option>', count=2, html=True)
        self.assertNotContains(response, 'name="vehiculo"')
        self.assertContains(response, 'target="_top"')
        self.assertContains(response, "window.parent.location.replace")
        self.assertContains(response, 'data-topbar-ignore')
        content = response.content.decode()
        self.assertLess(content.index('Gastos por categoría y vehículo'), content.index('name="anio"'))

    def test_analysis_can_sum_all_years_and_months(self):
        response = self.client.get(reverse('app_admin:servicio_analisis'), {'anio': '', 'mes': ''})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['anio'])
        self.assertIsNone(response.context['mes'])
        self.assertEqual(response.context['periodo_nombre'], 'Todos los periodos')
        self.assertEqual(response.context['total_gasto'], Decimal('2500.00'))
        totals = {item['placas']: item['total'] for item in response.context['grafica_vehiculos']}
        self.assertEqual(totals['CAT-001'], Decimal('1200.00'))
        self.assertEqual(totals['CAT-002'], Decimal('1300.00'))
        self.assertContains(response, 'Sumatoria de todos los vehículos durante el periodo seleccionado.')

    def test_analysis_link_is_marked_as_full_page(self):
        response = self.client.get(reverse('app_admin:servicios_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-admin-full-page')

    def test_vehicle_history_filters_by_month_and_year_and_sums_period(self):
        ServicioVehicular.objects.create(
            vehiculo=self.first, categoria='FRENOS',
            fecha_servicio_realizado=date(2026, 2, 10), costo_con_iva=Decimal('300.00'),
        )
        ServicioVehicular.objects.create(
            vehiculo=self.first, categoria='ELECTRICO',
            fecha_servicio_realizado=date(2026, 3, 10), costo_con_iva=Decimal('900.00'),
        )

        response = self.client.get(
            reverse('app_admin:servicio_historial', args=[self.first.id]),
            {'anio': '2026', 'mes': '1', 'modal': '1'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['anio_seleccionado'], 2026)
        self.assertEqual(response.context['mes_seleccionado'], 1)
        self.assertEqual(response.context['resumen_periodo']['total_servicios'], 1)
        self.assertEqual(response.context['resumen_periodo']['total_gasto'], Decimal('1200.00'))
        self.assertContains(response, 'Aplicar filtros')
        self.assertContains(response, '$1200.00')
        self.assertContains(response, '10/01/2026')
        self.assertNotContains(response, '10/02/2026')

    def test_vehicle_history_can_switch_vehicle_from_filter(self):
        response = self.client.get(
            reverse('app_admin:servicio_historial', args=[self.first.id]),
            {'vehiculo': self.second.id},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['vehiculo'].id, self.second.id)
        self.assertEqual(response.context['vehiculo_seleccionado'], self.second.id)
        self.assertContains(response, 'CAT-002')
        self.assertContains(response, 'Vehículo')

    def test_vehicle_card_is_summary_and_history_contains_every_service(self):
        list_response = self.client.get(reverse('app_admin:servicios_list'))
        self.assertEqual(list_response.status_code, 200)
        self.assertContains(list_response, 'Servicios registrados por vehículo')
        self.assertContains(list_response, 'Ver historial')
        self.assertContains(list_response, 'Editar')
        tarjeta = next(item for item in list_response.context['serviciosVigentes'] if item.vehiculo_id == self.second.id)
        historial = self.client.get(reverse('app_admin:servicio_historial', args=[self.second.id]))
        self.assertEqual(tarjeta.resumen_total_servicios, historial.context['resumen_periodo']['total_servicios'])
        self.assertEqual(tarjeta.resumen_total_gasto, historial.context['resumen_periodo']['total_gasto'])
        servicio_tarjeta = ServicioVehicular.objects.filter(vehiculo=self.first).latest(
            'fecha_servicio_realizado', 'id'
        )
        self.assertContains(
            list_response,
            reverse('app_admin:servicio_edit', args=[servicio_tarjeta.id]),
        )
        self.assertNotContains(list_response, 'Último servicio por vehículo')

        history_response = self.client.get(
            reverse('app_admin:servicio_historial', args=[self.first.id]),
        )
        self.assertEqual(history_response.context['resumen_periodo']['total_servicios'], 1)
        self.assertContains(history_response, '10/01/2026')

    def test_vehicle_card_color_only_uses_latest_motor_service_status(self):
        motor = ServicioVehicular.objects.create(
            vehiculo=self.first,
            categoria='MOTOR_AFINACION',
            fecha_servicio_realizado=date(2026, 3, 1),
            proximo_servicio_km=50000,
            proximo_servicio_fecha=date(2027, 12, 1),
        )
        ServicioVehicular.objects.create(
            vehiculo=self.first,
            categoria='LLANTAS',
            fecha_servicio_realizado=date(2026, 4, 1),
        )
        with patch.object(ServicioVehicular, 'requiereAtencion', autospec=True) as requiere:
            requiere.side_effect = lambda servicio: servicio.pk == motor.pk
            response = self.client.get(reverse('app_admin:servicios_list'))

        tarjetas = {item.vehiculo_id: item for item in response.context['serviciosVigentes']}
        self.assertEqual(tarjetas[self.first.id].estado_motor_afinacion, 'atencion')
        self.assertEqual(tarjetas[self.second.id].estado_motor_afinacion, 'sin_afinacion')
        self.assertContains(response, 'data-service-status="atencion"')
        self.assertContains(response, 'data-service-status="sin_afinacion"')

    def test_category_is_required_and_saved(self):
        url = reverse('app_admin:servicio_create')
        response = self.client.post(url, {'vehiculo_id': self.first.id, 'fecha_servicio_realizado': '2026-03-01'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'categoría y la fecha')
        response = self.client.post(url, {'vehiculo_id': self.first.id, 'fecha_servicio_realizado': '2026-03-01', 'categoria': 'MOTOR_AFINACION'})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(ServicioVehicular.objects.filter(vehiculo=self.first, categoria='MOTOR_AFINACION').exists())

    def test_service_form_can_change_vehicle_to_maintenance(self):
        response = self.client.post(reverse('app_admin:servicio_create'), {
            'vehiculo_id': self.first.id,
            'fecha_servicio_realizado': '2026-03-01',
            'categoria': 'LLANTAS',
            'estado_operativo': 'EN_MANTENIMIENTO',
        })

        self.assertEqual(response.status_code, 302)
        self.first.refresh_from_db()
        self.assertEqual(self.first.estado, 'EN_MANTENIMIENTO')

    def test_service_form_displays_operational_state_field(self):
        response = self.client.get(reverse('app_admin:servicio_create'))

        self.assertContains(response, 'Cambiar estado operativo')
        self.assertContains(response, 'value="EN_MANTENIMIENTO"')

    def test_service_warns_when_registered_mileage_reaches_next_service(self):
        self.first.kilometraje_actual = 14
        self.first.save(update_fields=['kilometraje_actual'])
        servicio = ServicioVehicular.objects.create(
            vehiculo=self.first,
            categoria='MOTOR_AFINACION',
            fecha_servicio_realizado=date(2026, 10, 21),
            kilometraje=2700,
            proximo_servicio_km=2700,
        )
        self.assertEqual(servicio.kilometrajeActualServicio(), 2700)
        self.assertTrue(servicio.vencidoPorKilometraje())
        self.assertTrue(servicio.requiereAtencion())
        self.assertEqual(servicio.motivoAlertaServicio(), 'Kilometraje de servicio alcanzado')

    def test_mileage_warning_starts_ten_thousand_km_before_limit(self):
        self.first.kilometraje_actual = 50000
        servicio = ServicioVehicular(
            vehiculo=self.first,
            categoria='MOTOR_AFINACION',
            proximo_servicio_km=60001,
        )
        self.assertFalse(servicio.proximoPorKilometraje())

        servicio.proximo_servicio_km = 60000
        self.assertTrue(servicio.proximoPorKilometraje())
        self.assertEqual(servicio.kmRestantesServicio(), 10000)

    def test_time_warning_starts_six_calendar_months_before_limit(self):
        servicio = ServicioVehicular(
            vehiculo=self.first,
            categoria='MOTOR_AFINACION',
            proximo_servicio_fecha=date(2027, 9, 30),
        )
        with patch('core.models.timezone.localdate', return_value=date(2027, 3, 29)):
            self.assertFalse(servicio.proximoPorTiempo())
        with patch('core.models.timezone.localdate', return_value=date(2027, 3, 30)):
            self.assertTrue(servicio.proximoPorTiempo())
