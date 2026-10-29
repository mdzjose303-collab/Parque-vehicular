import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import CasetaRuta, RutaCaseta


class RouteTollTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username='route-admin', password='test-pass', rol='ADMIN'
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_route_totals_include_outbound_and_return_tolls(self):
        route = RutaCaseta.objects.create(
            nombre='Ciudad de México a Querétaro', origen='Ciudad de México',
            destino='Querétaro', tipo_vehiculo='Automóvil',
            fecha_actualizacion=datetime.date(2026, 9, 30),
        )
        CasetaRuta.objects.create(
            ruta=route, nombre='Tepotzotlán', costo_ida='105.00', costo_regreso='105.00', orden=1,
        )
        CasetaRuta.objects.create(
            ruta=route, nombre='Palmillas', costo_ida='102.00', costo_regreso='102.00', orden=2,
        )

        self.assertEqual(route.total_ida, Decimal('207.00'))
        self.assertEqual(route.total_regreso, Decimal('207.00'))
        self.assertEqual(route.total_redondo, Decimal('414.00'))

    def test_create_route_with_multiple_tolls_and_export_pdf(self):
        form = self.client.get(reverse('app_admin:ruta_caseta_create'))
        self.assertEqual(form.status_code, 200)
        self.assertContains(form, 'Datos de la ruta')

        response = self.client.post(reverse('app_admin:ruta_caseta_create'), {
            'nombre': 'Ruta de prueba', 'origen': 'Origen', 'destino': 'Destino',
            'tipo_vehiculo': 'Camioneta', 'fecha_actualizacion': '2026-09-30',
            'observaciones': 'Costo aproximado',
            'viaticos': '300.00',
            'caseta_nombre': ['Caseta uno', 'Caseta dos'],
            'caseta_costo_ida': ['50.00', '75.50'],
            'caseta_costo_regreso': ['55.00', '80.50'],
            'caseta_url_facturacion': [
                'https://facturacion.example.com/caseta-uno',
                'https://facturacion.example.com/caseta-dos',
            ],
        })

        route = RutaCaseta.objects.get(nombre='Ruta de prueba')
        self.assertRedirects(response, reverse('app_admin:ruta_caseta_detail', args=[route.id]))
        self.assertEqual(route.casetas.count(), 2)
        self.assertEqual(route.total_redondo, Decimal('261.00'))
        self.assertEqual(route.total_viaje_estimado, Decimal('561.00'))
        self.assertEqual(
            route.casetas.first().url_facturacion,
            'https://facturacion.example.com/caseta-uno',
        )

        detail = self.client.get(reverse('app_admin:ruta_caseta_detail', args=[route.id]))
        self.assertContains(detail, '$261.00')
        self.assertContains(detail, 'Viáticos')
        self.assertContains(detail, '$561.00')
        self.assertNotContains(detail, 'Desayuno')
        self.assertNotContains(detail, 'Almuerzo')
        self.assertNotContains(detail, 'Cena')

        pdf = self.client.get(reverse('app_admin:ruta_caseta_pdf', args=[route.id]))
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertGreater(len(pdf.content), 1000)

        route_list = self.client.get(reverse('app_admin:rutas_casetas_list'))
        self.assertContains(route_list, 'Factura tu ticket')
        self.assertContains(route_list, 'data-admin-modal')
        self.assertContains(route_list, 'data-admin-modal-title="Factura tu ticket"')

        billing = self.client.get(
            reverse('app_admin:ruta_caseta_facturacion', args=[route.id]) + '?modal=1'
        )
        self.assertNotContains(billing, 'Enlaces específicos de la ruta')
        self.assertNotContains(billing, 'Enlace pendiente')
        self.assertContains(billing, 'com-osfra@outlook.com')
        self.assertContains(billing, 'facturas@gdsmx.com')
        self.assertContains(billing, 'window.smartBack')
        self.assertContains(billing, 'https://facturacioncapufe.com.mx/Capufe/facturacionrapida')
        self.assertContains(billing, 'https://facturacion.plandelrio.mx/usuarios')
        self.assertContains(billing, 'https://facturacion.cardel.mx/usuarios')

    def test_route_list_can_search_by_destination(self):
        RutaCaseta.objects.create(
            nombre='Ruta norte', origen='México', destino='Monterrey',
            tipo_vehiculo='Automóvil', fecha_actualizacion=datetime.date(2026, 9, 30),
        )
        response = self.client.get(reverse('app_admin:rutas_casetas_list'), {'q': 'Monterrey'})
        self.assertContains(response, 'Ruta norte')
        self.assertContains(response, '/media/documentos/manual-tag-vehiculos.pdf')
        self.assertContains(response, 'Manual de TAG')

    def test_create_route_closes_modal_after_save(self):
        response = self.client.post(
            f"{reverse('app_admin:ruta_caseta_create')}?modal=1",
            {
                'nombre': 'Ruta modal', 'origen': 'Origen', 'destino': 'Destino',
                'tipo_vehiculo': 'Automóvil', 'fecha_actualizacion': '2026-09-30',
                'caseta_nombre': ['Caseta'], 'caseta_costo_ida': ['100'],
                'caseta_costo_regreso': ['100'],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'admin-modal-saved')
        self.assertTrue(RutaCaseta.objects.filter(nombre='Ruta modal').exists())

    def test_detail_back_button_and_delete_keep_modal_flow(self):
        route = RutaCaseta.objects.create(
            nombre='Ruta modal', origen='Origen', destino='Destino',
            tipo_vehiculo='Automóvil', fecha_actualizacion=datetime.date(2026, 9, 30),
        )
        detail = self.client.get(f"{reverse('app_admin:ruta_caseta_detail', args=[route.id])}?modal=1")
        self.assertContains(detail, 'window.smartBack')
        self.assertContains(detail, f"{reverse('app_admin:ruta_caseta_edit', args=[route.id])}?modal=1")

        deleted = self.client.post(
            f"{reverse('app_admin:ruta_caseta_delete', args=[route.id])}?modal=1"
        )
        self.assertContains(deleted, 'admin-modal-saved')
        self.assertFalse(RutaCaseta.objects.filter(pk=route.id).exists())
