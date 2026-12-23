from io import BytesIO
from unittest.mock import patch
from uuid import uuid4
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from core.models import Empresa, Vehiculo, OperacionVehicular, Checklist, Conductor, User, IncidenciaVehicular


class MobileLookupTests(TestCase):
    def setUp(self):
        company = Empresa.objects.create(nombre='Empresa de prueba')
        self.conductor = Conductor.objects.create(empresa=company, nombre='Conductor de prueba')
        self.usuario = User.objects.create_user(username='conductor_del_viaje', conductor=self.conductor)
        self.client.force_login(self.usuario)
        self.vehicle = Vehiculo.objects.create(empresa_propietaria=company, placas='TEST-123')
        for stage in ('SALIDA', 'REGRESO'):
            Checklist.objects.create(tipo=stage, nombre=stage, version='1', items_json=[])

    def create_operation(self):
        session = self.client.session
        session['tablet_operacion'] = {'test': True}
        session.save()
        flow = {'conductor': {'id': str(self.conductor.pk), 'nombre': 'Conductor de prueba'},
                'movimiento': {'tipo': 'MANUAL', 'motivo': 'COMBUSTIBLE', 'destino': 'Destino'}}
        with patch('core.views.tablet_views._flujo_valido', return_value=flow):
            response = self.client.post(reverse('tablet:finalizar_uso', args=[self.vehicle.pk]))
        operation = OperacionVehicular.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(operation.estado, 'ABIERTA')
        self.assertEqual(len(operation.mobile_checklist_code), 4)
        return operation

    def test_generated_tablet_code_opens_mobile_checklist(self):
        operation = self.create_operation()
        response = self.client.post(reverse('mobile:codigo_abrir'), {'codigo': operation.mobile_checklist_code})
        self.assertRedirects(response, reverse('mobile:checklist', args=[operation.mobile_checklist_token]))

    def test_linked_account_can_resume_unsaved_departure_after_new_login(self):
        operation = self.create_operation()
        checklist_url = reverse('mobile:checklist', args=[operation.mobile_checklist_token])
        self.assertRedirects(
            self.client.post(reverse('mobile:codigo_abrir'), {'codigo': operation.mobile_checklist_code}),
            checklist_url,
        )

        # Simula cerrar el navegador y volver a iniciar sesión en una sesión nueva.
        fresh_client = Client()
        fresh_client.force_login(self.usuario)
        home = fresh_client.get(reverse('mobile:codigo'))
        self.assertContains(home, 'Continuar checklist de salida')
        self.assertContains(home, checklist_url)
        self.assertContains(home, operation.vehiculo.placas)

        # Otro conductor vinculado no debe ver esa salida sin guardar.
        otro_conductor = Conductor.objects.create(empresa=self.vehicle.empresa_propietaria, nombre='Otro')
        otro_usuario = User.objects.create_user(username='otro_sin_salida', conductor=otro_conductor)
        otro_client = Client()
        otro_client.force_login(otro_usuario)
        self.assertNotContains(otro_client.get(reverse('mobile:codigo')), 'Continuar checklist de salida')

    def test_completed_departure_code_opens_active_trip_actions(self):
        operation = self.create_operation()
        operation.mobile_checklist_completed_at = timezone.now()
        operation.save()
        response = self.client.post(reverse('mobile:codigo_abrir'), {'codigo': operation.mobile_checklist_code})
        self.assertRedirects(response, reverse('mobile:completado', args=[operation.mobile_checklist_token]))

    def test_linked_account_can_resume_its_open_trip_from_mobile_home(self):
        operation = self.create_operation()
        operation.mobile_checklist_completed_at = timezone.now()
        operation.save(update_fields=['mobile_checklist_completed_at'])
        home = reverse('mobile:codigo')
        trip = reverse('mobile:completado', args=[operation.mobile_checklist_token])
        self.assertContains(self.client.get(home), 'Continuar mi viaje')
        self.assertRedirects(
            self.client.post(reverse('mobile:codigo_abrir'), {'codigo': operation.mobile_checklist_code}),
            trip,
        )
        response = self.client.get(home)
        self.assertContains(response, 'Continuar mi viaje')
        self.assertNotContains(response, 'Tengo una salida abierta')
        self.assertContains(response, trip)
        fuel = reverse('mobile:cargas_combustible', args=[operation.mobile_checklist_token])
        self.assertContains(self.client.get(trip), fuel)
        self.assertNotContains(Client().get(home), 'Continuar mi viaje')

        operation.estado = 'CERRADA'
        operation.save(update_fields=['estado'])
        self.assertNotContains(self.client.get(home), 'Continuar mi viaje')
        self.assertEqual(self.client.get(fuel).status_code, 404)

    def test_account_switch_hides_other_trip_and_blocks_its_return(self):
        primero = self.create_operation()
        primero.mobile_checklist_completed_at = timezone.now()
        primero.save(update_fields=['mobile_checklist_completed_at'])
        conductor = Conductor.objects.create(empresa=self.vehicle.empresa_propietaria, nombre='Otro conductor')
        otro = User.objects.create_user(username='otro_conductor', conductor=conductor)
        auto = Vehiculo.objects.create(empresa_propietaria=self.vehicle.empresa_propietaria, placas='PROPIO-2')
        segundo = OperacionVehicular.objects.create(
            vehiculo=auto, conductor_externo_id=str(conductor.pk), conductor_nombre=conductor.nombre,
            estado='ABIERTA', mobile_checklist_token='viaje-del-otro', mobile_checklist_completed_at=timezone.now(),
        )
        self.client.force_login(otro)
        home = reverse('mobile:codigo')
        pagina = self.client.get(home)
        self.assertContains(pagina, reverse('mobile:completado', args=[segundo.mobile_checklist_token]))
        self.assertNotContains(pagina, primero.vehiculo.placas)
        for url, data in (
            (reverse('mobile:codigo_abrir'), {'codigo': primero.mobile_checklist_code}),
            (reverse('mobile:regreso_guardar', args=[primero.mobile_regreso_token]), {'km_final': '100', 'combustible_final': '75'}),
        ):
            self.assertRedirects(self.client.post(url, data), home)
        self.assertEqual(self.client.get(reverse('mobile:cargas_combustible', args=[primero.mobile_checklist_token])).status_code, 404)
        self.assertEqual(self.client.post(reverse('tablet:entrada_registrar', args=[primero.pk])).status_code, 404)
        primero.refresh_from_db()
        self.assertEqual(primero.estado, 'ABIERTA')

    def test_administrator_can_link_conductor_to_user(self):
        cuenta = User.objects.create_user(
            username='cuenta_mobile', email='mobile@example.test',
            empresa=self.conductor.empresa, rol=User.ROL_CONDUCTOR_MOBILE,
        )
        otro = Conductor.objects.create(empresa=self.conductor.empresa, nombre='Conductor disponible')
        editar = reverse('usuario_edit', args=[cuenta.pk])
        self.assertContains(self.client.get(editar), 'Conductor vinculado')
        respuesta = self.client.post(editar, {
            'username': cuenta.username, 'email': cuenta.email, 'rol': cuenta.rol,
            'empresa': self.conductor.empresa_id, 'conductor': otro.pk, 'is_active': 'on',
            'privilegios': ['MOBILE'],
        })
        self.assertRedirects(respuesta, reverse('usuario_detail', args=[cuenta.pk]))
        cuenta.refresh_from_db()
        self.assertEqual(cuenta.conductor_id, otro.pk)

    def test_fuel_loads_are_recorded_only_during_an_active_trip(self):
        operation = self.create_operation()
        url = reverse('mobile:cargas_combustible', args=[operation.mobile_checklist_token])
        self.assertEqual(self.client.get(url).status_code, 404)
        operation.mobile_checklist_completed_at = timezone.now()
        operation.save()
        primera = {'referencia': str(uuid4()), 'monto': '500.00'}
        self.assertRedirects(self.client.post(url, primera), reverse('mobile:completado', args=[operation.mobile_checklist_token]))
        self.assertRedirects(self.client.post(url, primera), reverse('mobile:completado', args=[operation.mobile_checklist_token]))
        self.assertRedirects(self.client.post(url, {'referencia': str(uuid4()), 'monto': '300.00'}), reverse('mobile:completado', args=[operation.mobile_checklist_token]))
        self.assertEqual(operation.cargas_combustible.count(), 2)
        self.assertEqual(self.client.get(url).context['total'], 800)
        operation.estado = 'CERRADA'
        operation.save()
        self.assertEqual(self.client.post(url, primera).status_code, 404)
        informe = reverse('app_admin:vehiculo_analisis_combustible')
        self.client.force_login(User.objects.create_user(username='combustible_admin'))
        duplicada = self.client.post(informe, {'viaje': operation.pk, 'monto': '500.00', 'referencia': str(uuid4())})
        self.assertContains(duplicada, 'Esta carga ya está registrada.')
        self.assertEqual(operation.cargas_combustible.count(), 2)
        response = self.client.get(informe, {'vehiculo': self.vehicle.pk, 'conductor': operation.conductor_externo_id})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['resumen'], {'total': 800, 'cantidad': 2})
        self.assertIsNotNone(response.context['por_mes'][0]['mes'])
        filtros = {'vehiculo': self.vehicle.pk, 'conductor': operation.conductor_externo_id, 'pagina': 2}
        pdf = self.client.get(reverse('app_admin:vehiculo_analisis_combustible_pdf'), filtros)
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        excel = self.client.get(reverse('app_admin:vehiculo_analisis_combustible_excel'), filtros)
        self.assertEqual(excel.status_code, 200)
        libro = load_workbook(BytesIO(excel.content), read_only=True)
        self.assertEqual(libro['Resumen']['B2'].value, 800)
        self.assertEqual([row[5] for row in libro['Detalle de cargas'].values][1:], [300, 500])
        nueva = {'viaje': operation.pk, 'monto': '500.00', 'referencia': str(uuid4()), 'confirmar_distinta': 'on'}
        self.assertRedirects(self.client.post(informe, nueva), informe)
        self.assertEqual(operation.cargas_combustible.count(), 3)

    def test_mobile_fuel_post_accepts_refreshed_csrf_token(self):
        operation = self.create_operation()
        operation.mobile_checklist_completed_at = timezone.now()
        operation.save(update_fields=['mobile_checklist_completed_at'])
        url = reverse('mobile:cargas_combustible', args=[operation.mobile_checklist_token])
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.usuario)
        self.assertContains(browser.get(url), reverse('login_csrf_token'))
        old_token = browser.cookies['csrftoken'].value
        del browser.cookies['csrftoken']
        token = browser.get(reverse('login_csrf_token')).json()['csrfToken']
        data = {'monto': '123.00', 'referencia': str(uuid4())}
        self.assertEqual(browser.post(url, {**data, 'csrfmiddlewaretoken': old_token}).status_code, 403)
        response = browser.post(url, {**data, 'csrfmiddlewaretoken': token}, HTTP_ACCEPT='application/json')
        destino = reverse('mobile:completado', args=[operation.mobile_checklist_token])
        self.assertEqual(response.json(), {'destino': destino})
        self.assertContains(browser.get(destino), 'Carga de combustible registrada.')
        coincidente = browser.post(
            url, {**data, 'referencia': str(uuid4()), 'csrfmiddlewaretoken': token}, HTTP_ACCEPT='application/json',
        )
        self.assertEqual(coincidente.status_code, 422)
        self.assertTrue(coincidente.json()['confirmar_coincidencia'])
        self.assertEqual(operation.cargas_combustible.count(), 1)

    def test_damage_report_saves_without_photo_on_departure_and_return(self):
        operation = self.create_operation()
        salida_data = {'km_inicial': '10', 'combustible_inicial': '75', 'reporta_danio': '1', 'descripcion_danio': 'Rayon en puerta'}
        salida_checklist = Checklist.objects.filter(tipo='SALIDA', activo=True).order_by('-version').first()
        for item in (salida_checklist.items_json or []):
            salida_data[f"checklist[{item['key']}]"] = '1'
        departure = self.client.post(
            reverse('mobile:checklist_guardar', args=[operation.mobile_checklist_token]),
            salida_data,
        )
        self.assertRedirects(departure, reverse('mobile:completado', args=[operation.mobile_checklist_token]))
        operation.refresh_from_db()
        ev_salida = operation.evidencias.get(etapa='SALIDA')
        self.assertEqual(ev_salida.tipo, 'DANIO')
        self.assertEqual(ev_salida.path, '')
        self.assertEqual(ev_salida.descripcion, 'Rayon en puerta')

        regreso_data = {'km_final': '25', 'combustible_final': '50', 'reporta_danio_regreso': '1', 'descripcion_danio_regreso': 'Golpe en defensa'}
        regreso_checklist = Checklist.objects.filter(tipo='REGRESO', activo=True).order_by('-version').first()
        for item in (regreso_checklist.items_json or []):
            regreso_data[f"checklist[{item['key']}]"] = '1'
        regreso = self.client.post(
            reverse('mobile:regreso_guardar', args=[operation.mobile_regreso_token]),
            regreso_data,
        )
        self.assertRedirects(regreso, reverse('mobile:regreso_completado', args=[operation.mobile_regreso_token]))
        operation.refresh_from_db()
        self.assertEqual(operation.estado, 'CERRADA')
        ev_regreso = operation.evidencias.get(etapa='REGRESO')
        self.assertEqual(ev_regreso.tipo, 'DANIO')
        self.assertEqual(ev_regreso.path, '')
        self.assertEqual(ev_regreso.descripcion, 'Golpe en defensa')
        incidencias = list(IncidenciaVehicular.objects.filter(vehiculo=self.vehicle).order_by('id'))
        self.assertEqual([i.descripcion for i in incidencias], ['[Salida] Rayon en puerta', '[Regreso] Golpe en defensa'])
        self.assertTrue(all(i.registrado_por == self.usuario for i in incidencias))

    def test_mobile_damage_photo_appears_in_vehicle_incidents_admin(self):
        import base64, tempfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
        operation = self.create_operation()
        data = {'km_inicial': '10', 'combustible_inicial': '75', 'reporta_danio': '1', 'descripcion_danio': 'Espejo roto', 'fotos': SimpleUploadedFile('espejo.png', png, content_type='image/png')}
        checklist = Checklist.objects.filter(tipo='SALIDA', activo=True).order_by('-version').first()
        for item in (checklist.items_json or []):
            data[f"checklist[{item['key']}]"] = '1'
        with tempfile.TemporaryDirectory() as media_dir, override_settings(MEDIA_ROOT=media_dir):
            resp = self.client.post(reverse('mobile:checklist_guardar', args=[operation.mobile_checklist_token]), data)
            self.assertRedirects(resp, reverse('mobile:completado', args=[operation.mobile_checklist_token]))
            incidencia = IncidenciaVehicular.objects.get(vehiculo=self.vehicle)
            self.assertEqual(incidencia.descripcion, '[Salida] Espejo roto')
            self.assertEqual(incidencia.fotos.count(), 1)
            foto = incidencia.fotos.first()
            admin = User.objects.create_user(username='admin_inc', rol='ADMIN')
            self.client.force_login(admin)
            detail = self.client.get(reverse('app_admin:incidencia_detail', args=[self.vehicle.pk]))
            self.assertContains(detail, '[Salida] Espejo roto')
            self.assertContains(detail, reverse('app_admin:incidencia_foto', args=[foto.pk]))

    def test_return_checklist_allows_same_km_as_departure(self):
        operation = self.create_operation()
        operation.km_inicial = 1500
        operation.mobile_checklist_completed_at = timezone.now()
        operation.mobile_regreso_token = 'regreso-mismo-km'
        operation.save(update_fields=['km_inicial', 'mobile_checklist_completed_at', 'mobile_regreso_token'])
        regreso_data = {'km_final': '1500', 'combustible_final': '75', 'reporta_danio_regreso': '0'}
        regreso_checklist = Checklist.objects.filter(tipo='REGRESO', activo=True).order_by('-version').first()
        for item in (regreso_checklist.items_json or []):
            regreso_data[f"checklist[{item['key']}]"] = '1'
        response = self.client.post(
            reverse('mobile:regreso_guardar', args=[operation.mobile_regreso_token]),
            regreso_data,
        )
        self.assertRedirects(response, reverse('mobile:regreso_completado', args=[operation.mobile_regreso_token]))
        operation.refresh_from_db()
        self.assertEqual(operation.estado, 'CERRADA')
        self.assertEqual(operation.km_final, 1500)

    def test_closed_operation_is_not_reopened_by_code(self):
        operation = self.create_operation()
        operation.estado = 'CERRADA'
        operation.save()
        response = self.client.post(
            reverse('mobile:codigo_abrir'), {'codigo': operation.mobile_checklist_code},
        )
        self.assertRedirects(response, reverse('mobile:codigo'))
