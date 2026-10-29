from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import ActividadChofer


class MobileDriverActivitiesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username='activities-admin', password='test-pass', rol='ADMIN'
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_seeded_activities_are_displayed_in_order(self):
        response = self.client.get(reverse('mobile:actividades'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ActividadChofer.objects.filter(activa=True).count(), 23)
        self.assertContains(response, 'Actividades que debe realizar el chofer')
        self.assertContains(response, 'No utilizar gorra.')
        self.assertContains(response, 'data-open-activity')

    def test_plus_form_adds_activity_at_end(self):
        response = self.client.post(reverse('mobile:actividad_create'), {
            'descripcion': 'Revisar documentos antes de salir.',
        })
        self.assertRedirects(response, reverse('mobile:actividades'))
        activity = ActividadChofer.objects.get(descripcion='Revisar documentos antes de salir.')
        self.assertEqual(activity.orden, 24)

    def test_mobile_home_links_to_driver_activities(self):
        response = self.client.get(reverse('mobile:codigo'))
        self.assertContains(response, reverse('mobile:actividades'))
        self.assertContains(response, 'Lista de actividades del chofer')
