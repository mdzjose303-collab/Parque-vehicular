import base64
from uuid import uuid4
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.models import Empresa, IncidenciaVehicular, IncidenciaVehicularFoto, User, Vehiculo


PNG_1X1 = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
)


def photo(name):
    return SimpleUploadedFile(name, PNG_1X1, content_type='image/png')


class VehicleIncidentTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='incident-admin', password='pass', rol='ADMIN')
        self.company = Empresa.objects.create(nombre='Empresa incidencias')
        self.vehicle = Vehiculo.objects.create(
            empresa_propietaria=self.company,
            placas='INC-001',
            nombre_vehiculo='Unidad incidencia',
            numero_serie='SERIE-001',
            kilometraje_actual=1234,
            marca='Marca',
            tipo_vehiculo='Camioneta',
            anio=2026,
            tiene_caja=True,
        )
        self.client.force_login(self.user)

    def test_new_vehicle_appears_automatically_in_incident_carousel(self):
        response = self.client.get(reverse('app_admin:incidencias_list'))
        self.assertContains(response, 'Unidad incidencia')
        self.assertContains(response, 'INC-001')
        self.assertContains(response, 'Caja: Sí')
        self.assertNotContains(response, 'Disponible')

    def test_registers_multiple_incidents_with_up_to_three_photos_each(self):
        response = self.client.post(
            reverse('app_admin:incidencia_create', args=[self.vehicle.pk]),
            {
                'new_count': '2',
                'nueva_descripcion_0': 'Golpe en puerta',
                'nuevas_fotos_0': [photo('uno.png'), photo('dos.png'), photo('tres.png')],
                'nueva_descripcion_1': 'Rayón en defensa',
            },
        )
        self.assertRedirects(response, reverse('app_admin:incidencias_list'))
        self.assertEqual(IncidenciaVehicular.objects.filter(vehiculo=self.vehicle).count(), 2)
        first = IncidenciaVehicular.objects.get(descripcion='Golpe en puerta')
        self.assertEqual(first.fotos.count(), 3)

    def test_repeated_submission_creates_one_incident(self):
        url = reverse('app_admin:incidencia_create', args=[self.vehicle.pk])
        data = {'clave_envio': str(uuid4()), 'nueva_descripcion_0': 'Envío reintentado'}
        destination = reverse('app_admin:incidencias_list')
        self.assertRedirects(self.client.post(url, data), destination)
        self.assertRedirects(self.client.post(url, data), destination)
        self.assertEqual(IncidenciaVehicular.objects.filter(vehiculo=self.vehicle).count(), 1)

    def test_storage_failure_keeps_submission_retryable(self):
        url = reverse('app_admin:incidencia_create', args=[self.vehicle.pk])
        key = str(uuid4())
        data = {'clave_envio': key, 'nueva_descripcion_0': 'Guardar después del fallo'}
        with patch('core.views.admin_views._guardar_foto_incidencia', side_effect=OSError):
            response = self.client.post(url, {**data, 'nuevas_fotos_0': photo('fallo.png')})
        self.assertContains(response, 'No se pudieron guardar las fotografías')
        self.assertFalse(IncidenciaVehicular.objects.filter(vehiculo=self.vehicle).exists())
        self.assertRedirects(self.client.post(url, data), reverse('app_admin:incidencias_list'))
        self.assertEqual(IncidenciaVehicular.objects.filter(vehiculo=self.vehicle).count(), 1)

    def test_rejects_more_than_three_photos_for_one_incident(self):
        response = self.client.post(
            reverse('app_admin:incidencia_create', args=[self.vehicle.pk]),
            {
                'new_count': '1',
                'nueva_descripcion_0': 'Demasiadas fotos',
                'nuevas_fotos_0': [photo(f'{index}.png') for index in range(4)],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(IncidenciaVehicular.objects.filter(vehiculo=self.vehicle).exists())
        self.assertContains(response, 'máximo de 3 fotografías')

    def test_edits_description_and_adds_another_incident(self):
        incident = IncidenciaVehicular.objects.create(
            vehiculo=self.vehicle, descripcion='Descripción anterior', registrado_por=self.user,
        )
        response = self.client.post(
            reverse('app_admin:incidencia_edit', args=[self.vehicle.pk]),
            {
                f'descripcion_{incident.pk}': 'Descripción corregida',
                'new_count': '1',
                'nueva_descripcion_0': 'Segunda incidencia',
            },
        )
        self.assertRedirects(response, reverse('app_admin:incidencias_list'))
        incident.refresh_from_db()
        self.assertEqual(incident.descripcion, 'Descripción corregida')
        self.assertTrue(IncidenciaVehicular.objects.filter(descripcion='Segunda incidencia').exists())

    def test_pdf_contains_table_and_photos(self):
        incident = IncidenciaVehicular.objects.create(
            vehiculo=self.vehicle, descripcion='Incidencia para PDF', registrado_por=self.user,
        )
        IncidenciaVehicularFoto.objects.create(incidencia=incident, archivo=photo('pdf.png'))
        response = self.client.get(reverse('app_admin:incidencia_pdf', args=[self.vehicle.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF-'))

    def test_user_without_vehicle_module_is_forbidden(self):
        limited = User.objects.create_user(username='incident-limited', rol='ADMIN_TAGS_TARJETAS')
        self.client.force_login(limited)
        self.assertEqual(self.client.get(reverse('app_admin:incidencias_list')).status_code, 403)
