from datetime import date
from decimal import Decimal
from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from core.models import Empresa, ServicioVehicular, Vehiculo


User = get_user_model()


class ServiceAnalysisExportTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='analysis-admin', password='test-pass', rol='ADMIN'
        )
        company = Empresa.objects.create(nombre='Flotilla exportación', activo=True)
        self.vehicle = Vehiculo.objects.create(
            empresa_propietaria=company,
            placas='EXP-101',
            nombre_vehiculo='Unidad exportable',
        )
        ServicioVehicular.objects.create(
            vehiculo=self.vehicle,
            categoria=ServicioVehicular.CATEGORIA_FRENOS,
            fecha_servicio_realizado=date(2026, 1, 15),
            costo_con_iva=Decimal('1234.56'),
            kilometraje=42000,
            proveedor='Taller Uno',
            folio='F-100',
        )
        ServicioVehicular.objects.create(
            vehiculo=self.vehicle,
            categoria=ServicioVehicular.CATEGORIA_LLANTAS,
            fecha_servicio_realizado=date(2026, 2, 10),
            costo_con_iva=Decimal('900.00'),
        )
        self.client.force_login(self.admin)

    def test_pdf_exports_all_records_even_when_filters_are_sent(self):
        response = self.client.get(reverse('app_admin:servicio_analisis_pdf'), {
            'anio': '2026', 'mes': '1', 'categoria': '',
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))
        self.assertIn('analisis_gastos.pdf', response['Content-Disposition'])

    def test_excel_contains_all_numeric_detail_even_when_filters_are_sent(self):
        response = self.client.get(reverse('app_admin:servicio_analisis_excel'), {
            'anio': '2026', 'mes': '1', 'categoria': '',
        })

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content), data_only=False)
        self.assertEqual(
            workbook.sheetnames,
            ['Resumen', 'Detalle de servicios', 'Por categoría', 'Por vehículo', 'Líderes por categoría'],
        )
        detail = workbook['Detalle de servicios']
        self.assertEqual(detail.max_row, 3)
        self.assertEqual(detail['E2'].value, 'EXP-101')
        self.assertEqual(detail['E3'].value, 'EXP-101')
        self.assertEqual({detail['J2'].value, detail['J3'].value}, {42000, None})
        self.assertEqual({detail['O2'].value, detail['O3'].value}, {1234.56, 900.0})
        self.assertIsInstance(detail['O2'].value, (int, float))
        self.assertEqual(workbook['Resumen']['B4'].value, 2)
        self.assertEqual(workbook['Resumen']['B5'].value, 2134.56)

    def test_analysis_page_exports_all_without_filter_query_string(self):
        response = self.client.get(reverse('app_admin:servicio_analisis'), {
            'anio': '2026', 'mes': '1', 'categoria': 'FRENOS',
        })

        self.assertContains(response, reverse('app_admin:servicio_analisis_pdf'))
        self.assertContains(response, reverse('app_admin:servicio_analisis_excel'))
        self.assertContains(response, 'Exportar todo en PDF')
        self.assertContains(response, 'Exportar todo en Excel')
        self.assertNotContains(response, reverse('app_admin:servicio_analisis_pdf') + '?')
        self.assertNotContains(response, reverse('app_admin:servicio_analisis_excel') + '?')
