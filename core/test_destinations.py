import json
from django.test import TestCase, Client
from django.urls import reverse
from core.models import User, DestinoGuardado
from core.views.destination_views import destinos_para_mapa


class SavedDestinationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='route-manager', rol='ADMIN_RUTAS')
        self.client.force_login(self.user)
        self.url = reverse('guardar_destino')
        self.payload = {'nombre': 'Ferche Gas Américas', 'direccion': 'Avenida Américas, Xalapa', 'latitud': '19.54', 'longitud': '-96.91'}

    def post(self, data):
        return self.client.post(self.url, json.dumps(data), content_type='application/json')

    def test_save_and_retrieve_destination_with_coordinates(self):
        response = self.post(self.payload)
        self.assertEqual(response.status_code, 201)
        destination = DestinoGuardado.objects.get()
        self.assertEqual(destination.creado_por, self.user)
        self.assertEqual(str(destination.latitud), '19.540000')
        result = destinos_para_mapa()[0]
        self.assertEqual(result['main_text'], self.payload['nombre'])
        self.assertTrue(result['saved'])
        self.assertEqual(result['lon'], '-96.910000')

    def test_duplicate_name_is_not_overwritten(self):
        self.post(self.payload)
        self.assertEqual(self.post({**self.payload, 'nombre': 'ferche gas américas'}).status_code, 409)
        self.assertEqual(DestinoGuardado.objects.count(), 1)

    def test_invalid_coordinates_are_rejected(self):
        for coords in ({'latitud': ''}, {'latitud': 'NaN'}, {'longitud': 'Infinity'}, {'latitud': '91'}, {'longitud': '-181'}):
            with self.subTest(coords=coords):
                self.assertEqual(self.post({**self.payload, **coords}).status_code, 400)
        self.assertFalse(DestinoGuardado.objects.exists())

    def test_blank_name_is_rejected(self):
        self.assertEqual(self.post({**self.payload, 'nombre': '  '}).status_code, 400)

    def test_anonymous_and_unauthorized_cannot_add(self):
        self.client.logout()
        self.assertEqual(self.post(self.payload).status_code, 403)
        user = User.objects.create_user(username='no-routes', rol='NORMATIVO', privilegios=['CONDUCTORES'])
        self.client.force_login(user)
        self.assertEqual(self.post(self.payload).status_code, 403)
        self.assertFalse(DestinoGuardado.objects.exists())

    def test_csrf_is_required(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.url, json.dumps(self.payload), content_type='application/json').status_code, 403)

    def test_get_does_not_create(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertFalse(DestinoGuardado.objects.exists())
