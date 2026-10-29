import datetime
import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Conductor, ConductorRegistroLink, Empresa


User = get_user_model()


@override_settings(FACIAL_RECOGNITION_ENABLED=False, PUBLIC_BASE_URL='')
class DriverRegistrationLinkTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='admin-links', password='password-123', rol='ADMIN'
        )
        self.empresa = Empresa.objects.create(nombre='Empresa de prueba', activo=True)

    def create_link(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse('app_admin:conductor_registration_link_create'),
            {'empresa_id': self.empresa.pk},
        )
        self.client.logout()
        return response

    def test_admin_generates_absolute_single_use_link(self):
        response = self.create_link()

        self.assertEqual(response.status_code, 201)
        payload = response.json()
        registration = ConductorRegistroLink.objects.get(pk=payload['id'])
        self.assertTrue(payload['url'].startswith('http://testserver/registro-conductor/'))
        self.assertEqual(registration.empresa, self.empresa)
        self.assertIsNone(registration.utilizado_en)

    def test_anonymous_user_cannot_generate_link(self):
        response = self.client.post(
            reverse('app_admin:conductor_registration_link_create'),
            {'empresa_id': self.empresa.pk},
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)

    def test_public_form_creates_driver_and_consumes_link(self):
        payload = self.create_link().json()
        registration = ConductorRegistroLink.objects.get(pk=payload['id'])
        photo = SimpleUploadedFile('rostro.jpg', b'fake-image-content', content_type='image/jpeg')
        license_photo = SimpleUploadedFile('licencia.jpg', b'fake-license-content', content_type='image/jpeg')

        response = self.client.post(reverse('conductor_public_register', args=[registration.token]), {
            'nombre': 'Juan Pérez',
            'tipo_licencia': 'B',
            'licencia_numero': 'LIC-12345',
            'licencia_emision': '2026-01-01',
            'licencia_vencimiento': '2028-01-01',
            'tipo_sangre': 'O+',
            'restricciones': 'Usa lentes',
            'foto_rostro': photo,
            'licencia_imagen': license_photo,
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Datos guardados correctamente')
        conductor = Conductor.objects.get(licencia_numero='LIC-12345')
        self.addCleanup(
            lambda: os.path.exists(os.path.join(settings.MEDIA_ROOT, conductor.foto_rostro))
            and os.remove(os.path.join(settings.MEDIA_ROOT, conductor.foto_rostro))
        )
        self.addCleanup(
            lambda: conductor.licencia_imagen
            and os.path.exists(os.path.join(settings.MEDIA_ROOT, conductor.licencia_imagen))
            and os.remove(os.path.join(settings.MEDIA_ROOT, conductor.licencia_imagen))
        )
        self.assertEqual(conductor.empresa, self.empresa)
        self.assertEqual(conductor.nombre, 'Juan Pérez')
        self.assertTrue(conductor.rostro_activo)
        self.assertTrue(conductor.licencia_imagen.startswith('licencias/conductores/'))
        self.assertTrue(os.path.exists(os.path.join(settings.MEDIA_ROOT, conductor.licencia_imagen)))
        registration.refresh_from_db()
        self.assertEqual(registration.conductor, conductor)
        self.assertIsNotNone(registration.utilizado_en)

        second_response = self.client.get(reverse('conductor_public_register', args=[registration.token]))
        self.assertContains(second_response, 'Registro ya completado')

    def test_public_form_can_save_driver_without_photos(self):
        payload = self.create_link().json()
        registration = ConductorRegistroLink.objects.get(pk=payload['id'])

        response = self.client.post(
            reverse('conductor_public_register', args=[registration.token]),
            {
                'nombre': 'Conductor sin fotografías',
                'tipo_licencia': 'B',
                'licencia_numero': 'SIN-FOTOS-1',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Datos guardados correctamente')
        conductor = Conductor.objects.get(licencia_numero='SIN-FOTOS-1')
        self.assertFalse(conductor.foto_rostro)
        self.assertFalse(conductor.licencia_imagen)
        self.assertFalse(conductor.rostro_activo)
        self.assertIsNone(conductor.rostro_registrado_en)

    def test_public_form_labels_both_photos_as_optional(self):
        payload = self.create_link().json()
        registration = ConductorRegistroLink.objects.get(pk=payload['id'])

        response = self.client.get(reverse('conductor_public_register', args=[registration.token]))

        self.assertContains(response, 'Foto de rostro (opcional)')
        self.assertContains(response, 'Imagen de la licencia (opcional)')

    def test_expired_link_returns_gone(self):
        registration = ConductorRegistroLink.objects.create(
            token='expired-token',
            empresa=self.empresa,
            creado_por=self.admin,
            vence_en=timezone.now() - datetime.timedelta(minutes=1),
        )

        response = self.client.get(reverse('conductor_public_register', args=[registration.token]))

        self.assertEqual(response.status_code, 410)
        self.assertContains(response, 'El enlace ya no está disponible', status_code=410)

    def test_public_form_offers_camera_and_device_upload_for_license(self):
        payload = self.create_link().json()
        registration = ConductorRegistroLink.objects.get(pk=payload['id'])

        response = self.client.get(reverse('conductor_public_register', args=[registration.token]))

        self.assertContains(response, 'name="licencia_imagen"', html=False)
        self.assertContains(response, 'Cargar desde el dispositivo')
        self.assertContains(response, 'Tomar fotografía')
        self.assertContains(response, 'Centra tu rostro en el recuadro e ilumina tu rostro')
        self.assertContains(response, 'Centra la licencia completa dentro del recuadro')
        self.assertEqual(response.content.decode().count('Cambiar cámara'), 2)

    def test_admin_form_saves_uploaded_license_image(self):
        self.client.force_login(self.admin)
        license_photo = SimpleUploadedFile('licencia.png', b'admin-license-content', content_type='image/png')

        response = self.client.post(reverse('app_admin:conductor_create'), {
            'nombre': 'Conductor Administrativo',
            'empresa_id': str(self.empresa.pk),
            'licencia_numero': 'ADMIN-LIC-1',
            'licencia_imagen': license_photo,
        })

        self.assertEqual(response.status_code, 302)
        conductor = Conductor.objects.get(licencia_numero='ADMIN-LIC-1')
        self.addCleanup(
            lambda: conductor.licencia_imagen
            and os.path.exists(os.path.join(settings.MEDIA_ROOT, conductor.licencia_imagen))
            and os.remove(os.path.join(settings.MEDIA_ROOT, conductor.licencia_imagen))
        )
        self.assertTrue(os.path.exists(os.path.join(settings.MEDIA_ROOT, conductor.licencia_imagen)))

