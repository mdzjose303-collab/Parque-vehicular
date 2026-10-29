from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from .models import Conductor, Empresa, Vehiculo


class FacialLivenessTests(TestCase):
    def setUp(self):
        empresa = Empresa.objects.create(nombre='Empresa prueba de vida')
        self.vehiculo = Vehiculo.objects.create(
            empresa_propietaria=empresa,
            placas='VID-001',
            estado='DISPONIBLE',
        )
        self.conductor = Conductor.objects.create(
            empresa=empresa,
            nombre='Persona real',
            activo=True,
            rostro_activo=True,
            rostro_embedding=[0.1, 0.2],
            pin_hash='x',
        )

    def _abrir_desafio(self):
        response = self.client.get(reverse('tablet:identificar', args=[self.vehiculo.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'runLivenessChallenge')
        return self.client.session['facial_liveness']['nonce']

    @patch('core.views.tablet_views._reconocer_desde_base64')
    def test_rechaza_imagen_sin_prueba_de_vida(self, reconocer):
        nonce = self._abrir_desafio()
        response = self.client.post(reverse('tablet:validar_rostro', args=[self.vehiculo.pk]), {
            'rostro_captura': 'data:image/jpeg;base64,Zm90bw==',
            'liveness_nonce': nonce,
            'liveness_completed': '0',
        })
        self.assertRedirects(response, reverse('tablet:identificar', args=[self.vehiculo.pk]))
        reconocer.assert_not_called()

    @patch('core.views.tablet_views._reconocer_desde_base64')
    def test_acepta_identidad_despues_de_prueba_de_vida_valida(self, reconocer):
        nonce = self._abrir_desafio()
        reconocer.return_value = {
            'conductor': self.conductor,
            'confianza': 0.96,
            'simulado': False,
        }
        response = self.client.post(reverse('tablet:validar_rostro', args=[self.vehiculo.pk]), {
            'rostro_captura': 'data:image/jpeg;base64,cm9zdHJvLXJlYWw=',
            'liveness_nonce': nonce,
            'liveness_completed': '1',
        })
        self.assertRedirects(response, reverse('tablet:identidad_confirmada', args=[self.vehiculo.pk]))
        self.assertEqual(self.client.session['tablet_operacion']['conductor']['id'], str(self.conductor.pk))
