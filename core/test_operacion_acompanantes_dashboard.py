from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Conductor, Empresa, OperacionVehicular, TagVehicular, TarjetaGasolina, User, Vehiculo


class OperacionAcompanantesDashboardTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nombre='Empresa acompañantes')
        self.principal = Conductor.objects.create(
            empresa=self.empresa, nombre='Conductor Principal', activo=True, pin_hash='x',
        )
        self.acompanante = Conductor.objects.create(
            empresa=self.empresa, nombre='Persona Acompañante', activo=True, pin_hash='x',
        )
        self.vehiculo = Vehiculo.objects.create(
            empresa_propietaria=self.empresa, placas='ACO-001', nombre_vehiculo='Unidad acompañantes', estado='DISPONIBLE',
        )
        self.admin = User.objects.create_user(username='admin-dashboard', password='secret', rol=User.ROL_ADMIN)

    def preparar_flujo(self):
        session = self.client.session
        session['tablet_operacion'] = {
            'vehiculo_id': self.vehiculo.pk,
            'conductor': {'id': str(self.principal.pk), 'nombre': self.principal.nombre, 'empresa': self.empresa.nombre},
            'movimiento': {'tipo': 'MANUAL', 'motivo': 'Viaje', 'destino': 'Destino', 'descripcion': '', 'servicio': None},
        }
        session.save()

    def test_conductor_nuevo_aparece_automaticamente_y_se_guarda(self):
        self.preparar_flujo()
        response = self.client.get(reverse('tablet:resumen', args=[self.vehiculo.pk]))
        self.assertContains(response, self.acompanante.nombre)
        self.assertContains(response, f'name="acompanantes" value="{self.acompanante.pk}"')
        self.assertNotContains(response, f'name="acompanantes" value="{self.principal.pk}"')

        response = self.client.post(reverse('tablet:finalizar_uso', args=[self.vehiculo.pk]), {
            'acompanantes': [str(self.acompanante.pk)],
        })
        self.assertEqual(response.status_code, 302)
        operacion = OperacionVehicular.objects.get(vehiculo=self.vehiculo)
        self.assertEqual(list(operacion.acompanantes.values_list('id', flat=True)), [self.acompanante.pk])

    def test_dashboard_muestra_personas_tag_y_tarjeta_en_operacion(self):
        tag = TagVehicular.objects.create(nombre='TAG DASHBOARD', estado='EN_USO')
        tarjeta = TarjetaGasolina.objects.create(nombre='GAS DASHBOARD', estado='EN_USO')
        operacion = OperacionVehicular.objects.create(
            vehiculo=self.vehiculo, tag=tag, tag_llevado=True,
            tarjeta_gasolina=tarjeta, tarjeta_gasolina_llevada=True,
            tipo_movimiento='MANUAL', estado='ABIERTA', conductor_externo_id=str(self.principal.pk),
            conductor_nombre=self.principal.nombre, motivo='Viaje', destino='Destino', hora_salida=timezone.now(),
        )
        operacion.acompanantes.add(self.acompanante)
        self.client.force_login(self.admin)
        response = self.client.get(reverse('dashboard'))
        self.assertContains(response, 'Vehículos en operación')
        self.assertContains(response, self.principal.nombre)
        self.assertContains(response, self.acompanante.nombre)
        self.assertContains(response, tag.nombre)
        self.assertContains(response, tarjeta.nombre)

    def test_dashboard_deja_recursos_vacios_si_no_se_llevan(self):
        tag = TagVehicular.objects.create(nombre='TAG NO LLEVADO', estado='DISPONIBLE')
        tarjeta = TarjetaGasolina.objects.create(nombre='GAS NO LLEVADA', estado='DISPONIBLE')
        OperacionVehicular.objects.create(
            vehiculo=self.vehiculo, tag=tag, tag_llevado=False,
            tarjeta_gasolina=tarjeta, tarjeta_gasolina_llevada=False,
            tipo_movimiento='MANUAL', estado='ABIERTA', conductor_externo_id=str(self.principal.pk),
            conductor_nombre=self.principal.nombre, motivo='Viaje', destino='Destino', hora_salida=timezone.now(),
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse('dashboard'))
        self.assertNotContains(response, tag.nombre)
        self.assertNotContains(response, tarjeta.nombre)

    def test_admin_guarda_observacion_de_ubicacion_en_operacion_abierta(self):
        operacion = OperacionVehicular.objects.create(
            vehiculo=self.vehiculo, tipo_movimiento='MANUAL', estado='ABIERTA',
            conductor_externo_id=str(self.principal.pk), conductor_nombre=self.principal.nombre,
            motivo='Viaje', destino='Destino original', hora_salida=timezone.now(),
        )
        self.client.force_login(self.admin)
        response = self.client.post(reverse('operacion_observaciones_update', args=[operacion.pk]), {
            'observaciones_operacion': 'Cambió de ubicación y se trasladó al almacén norte.',
        })
        self.assertRedirects(response, reverse('dashboard'))
        operacion.refresh_from_db()
        self.assertEqual(operacion.observaciones_operacion, 'Cambió de ubicación y se trasladó al almacén norte.')
        self.assertContains(self.client.get(reverse('dashboard')), 'Cambió de ubicación')

    def test_administrador_de_tags_puede_editar_observacion_y_administrador_de_rutas_solo_verla(self):
        operacion = OperacionVehicular.objects.create(
            vehiculo=self.vehiculo, tipo_movimiento='MANUAL', estado='ABIERTA',
            conductor_externo_id=str(self.principal.pk), conductor_nombre=self.principal.nombre,
            motivo='Viaje', destino='Destino', hora_salida=timezone.now(),
        )
        rutas = User.objects.create_user(username='rutas-dashboard', password='secret', rol=User.ROL_ADMIN_RUTAS)
        recursos = User.objects.create_user(username='recursos-dashboard', password='secret', rol=User.ROL_ADMIN_TAGS_TARJETAS)

        self.client.force_login(rutas)
        self.assertEqual(self.client.post(reverse('operacion_observaciones_update', args=[operacion.pk]), {
            'observaciones_operacion': 'No debe guardarse',
        }).status_code, 403)

        self.client.force_login(recursos)
        response = self.client.post(reverse('operacion_observaciones_update', args=[operacion.pk]), {
            'observaciones_operacion': 'Nueva ubicación confirmada',
        })
        self.assertRedirects(response, reverse('dashboard'))
        operacion.refresh_from_db()
        self.assertEqual(operacion.observaciones_operacion, 'Nueva ubicación confirmada')
