from django.test import TestCase, Client
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from core.models import User, Empresa, Vehiculo, ArticuloCochera, UsoCochera


class CocheraTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='admin', password='test', rol='ADMIN')
        self.client.force_login(self.user)
        self.url = reverse('app_admin:cochera')
        empresa = Empresa.objects.create(nombre='Empresa')
        self.vehicle = Vehiculo.objects.create(empresa_propietaria=empresa, placas='TEST-1')
        self.article = ArticuloCochera.objects.create(nombre='Aspiradora', tipo='HERRAMIENTA')

    def post(self, action, **kwargs):
        data = {'accion': action, 'articulo_id': self.article.pk, **kwargs}
        if action == 'usar' and 'imagen_salida' not in data:
            data['imagen_salida'] = self.image('salida.jpg')
        if action in ('devolver', 'devolver_consumible') and 'imagen_entrada' not in data:
            data['imagen_entrada'] = self.image('entrada.jpg')
        return self.client.post(self.url, data)

    @staticmethod
    def image(name):
        return SimpleUploadedFile(name, b'imagen-de-prueba', content_type='image/jpeg')

    def test_use_return_and_double_return(self):
        self.post('usar', vehiculo=self.vehicle.pk, cantidad=1)
        use = UsoCochera.objects.get()
        self.assertContains(self.client.get(self.url), 'Ocupado')
        self.post('usar', vehiculo=self.vehicle.pk, cantidad=1)
        self.assertEqual(UsoCochera.objects.count(), 1)
        self.post('baja')
        self.article.refresh_from_db()
        self.assertTrue(self.article.activo)
        self.post('devolver', uso_id=use.pk)
        self.post('devolver', uso_id=use.pk)
        use.refresh_from_db()
        self.assertIsNotNone(use.devuelto_en)
        self.assertTrue(use.imagen_salida.name)
        self.assertTrue(use.imagen_entrada.name)
        self.post('baja')
        self.article.refresh_from_db()
        self.assertFalse(self.article.activo)
        self.post('activar')
        self.article.refresh_from_db()
        self.assertTrue(self.article.activo)

    def test_consumable_stock(self):
        self.article.tipo = 'CONSUMIBLE'
        self.article.existencias = 3
        self.article.save()
        self.post('usar', vehiculo=self.vehicle.pk, cantidad=2)
        self.article.refresh_from_db()
        self.assertEqual(self.article.existencias, 1)
        self.post('usar', vehiculo=self.vehicle.pk, cantidad=2)
        self.assertEqual(UsoCochera.objects.count(), 1)
        self.post('devolver', uso_id=UsoCochera.objects.get().pk)
        self.article.refresh_from_db()
        self.assertEqual(self.article.existencias, 1)

    def test_consumable_partial_return_restores_decimal_stock(self):
        self.article.tipo = 'CONSUMIBLE'
        self.article.unidad = 'litro'
        self.article.existencias = 5
        self.article.save(update_fields=['tipo', 'unidad', 'existencias'])
        self.post('usar', vehiculo=self.vehicle.pk, cantidad='2.50')
        use = UsoCochera.objects.get()
        self.article.refresh_from_db()
        self.assertEqual(self.article.existencias, 2.5)

        self.post('devolver_consumible', uso_id=use.pk, cantidad_devuelta='0.75')

        self.article.refresh_from_db()
        use.refresh_from_db()
        self.assertEqual(self.article.existencias, 3.25)
        self.assertEqual(use.cantidad_devuelta, 0.75)
        self.assertEqual(use.cantidad_consumida, 1.75)
        self.assertIsNotNone(use.devuelto_en)
        self.assertTrue(use.imagen_entrada.name)
        response = self.client.get(self.url)
        self.assertContains(response, 'Devuelto parcialmente')
        self.assertContains(response, 'Consumido: 1.75')

    def test_consumable_accepts_fractions(self):
        self.article.tipo = 'CONSUMIBLE'
        self.article.unidad = 'litro'
        self.article.existencias = 2
        self.article.save(update_fields=['tipo', 'unidad', 'existencias'])
        self.post('usar', vehiculo=self.vehicle.pk, cantidad='1 1/2')
        use = UsoCochera.objects.get()
        self.assertEqual(use.cantidad, 1.5)

        self.post('devolver_consumible', uso_id=use.pk, cantidad_devuelta='1/2')

        self.article.refresh_from_db()
        use.refresh_from_db()
        self.assertEqual(self.article.existencias, 1)
        self.assertEqual(use.cantidad_devuelta, 0.5)
        self.assertEqual(use.cantidad_consumida, 1)

    def test_tool_rejects_fractional_quantities(self):
        response = self.post('usar', vehiculo=self.vehicle.pk, cantidad='1/2')
        self.assertContains(response, 'solo pueden salir en cantidades completas')
        self.assertFalse(UsoCochera.objects.exists())
        response = self.post('usar', vehiculo=self.vehicle.pk, cantidad='0.5')
        self.assertContains(response, 'solo pueden salir en cantidades completas')
        self.assertFalse(UsoCochera.objects.exists())
        page = self.client.get(self.url)
        self.assertContains(page, 'Solo piezas completas')
        self.assertNotContains(page, 'placeholder="Ej. 0.5, 1/2 o 1 1/2"')

    def test_tool_stock_rejects_decimals(self):
        response = self.post(
            'guardar', nombre='Aspiradora', tipo='HERRAMIENTA',
            unidad='pieza', existencias='1.5',
        )
        self.assertContains(response, 'piezas completas')
        self.article.refresh_from_db()
        self.assertEqual(self.article.existencias, 1)

    def test_zero_return_marks_consumable_as_fully_consumed_with_image(self):
        self.article.tipo = 'CONSUMIBLE'
        self.article.existencias = 2
        self.article.save(update_fields=['tipo', 'existencias'])
        self.post('usar', vehiculo=self.vehicle.pk, cantidad=1)
        use = UsoCochera.objects.get()

        response = self.post('devolver_consumible', uso_id=use.pk, cantidad_devuelta='0')

        self.assertEqual(response.status_code, 302)
        self.article.refresh_from_db()
        use.refresh_from_db()
        self.assertEqual(self.article.existencias, 1)
        self.assertEqual(use.cantidad_devuelta, 0)
        self.assertEqual(use.cantidad_consumida, 1)
        self.assertIsNotNone(use.devuelto_en)
        self.assertTrue(use.imagen_entrada.name)

    def test_zero_return_without_image_is_rejected(self):
        self.article.tipo = 'CONSUMIBLE'
        self.article.existencias = 2
        self.article.save(update_fields=['tipo', 'existencias'])
        self.post('usar', vehiculo=self.vehicle.pk, cantidad=1)
        use = UsoCochera.objects.get()
        response = self.client.post(self.url, {
            'accion': 'devolver_consumible', 'articulo_id': self.article.pk,
            'uso_id': use.pk, 'cantidad_devuelta': '0',
        })
        self.assertContains(response, 'Agrega la imagen de entrada')
        use.refresh_from_db()
        self.assertIsNone(use.devuelto_en)

    def test_create_edit_validation(self):
        response = self.client.post(self.url, {'accion':'guardar', 'nombre':'Gato hidráulico', 'tipo':'HERRAMIENTA', 'unidad':'pieza', 'existencias':2})
        self.assertEqual(response.status_code, 302)
        article = ArticuloCochera.objects.get(nombre='Gato hidráulico')
        self.post('usar', vehiculo=self.vehicle.pk, cantidad=1)
        self.post('guardar', nombre='Aspiradora', tipo='HERRAMIENTA', unidad='pieza', existencias=0)
        self.article.refresh_from_db()
        self.assertEqual(self.article.existencias, 1)
        self.assertContains(self.client.get(self.url+'?editar='+str(article.pk)), 'Editar Gato hidráulico')

    def test_new_vehicles_appear_and_retired_rejected(self):
        self.vehicle.placas='NUEVO-2'
        self.vehicle.save()
        self.assertContains(self.client.get(self.url), 'NUEVO-2')
        self.vehicle.estado='BAJA'
        self.vehicle.save()
        self.post('usar', vehiculo=self.vehicle.pk, cantidad=1)
        self.assertFalse(UsoCochera.objects.exists())

    def test_permissions_and_csrf(self):
        user = User.objects.create_user(username='restricted', rol='ADMIN_TAGS_TARJETAS')
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.post('baja').status_code, 403)
        client=Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.url, {'accion':'baja','articulo_id':self.article.pk}).status_code,403)

    def test_modal_create_save_and_validation(self):
        url = self.url + '?crear=1&modal=1'
        response = self.client.get(url)
        self.assertTemplateUsed(response, 'admin/cochera/form.html')
        self.assertFalse(response.context['is_detail'])
        response = self.client.post(url, {'accion':'guardar', 'nombre':'', 'tipo':'HERRAMIENTA', 'unidad':'pieza', 'existencias':1})
        self.assertTemplateUsed(response, 'admin/cochera/form.html')
        self.assertTrue(response.context['form'].errors)
        response = self.client.post(url, {'accion':'guardar', 'nombre':'Gato', 'tipo':'HERRAMIENTA', 'unidad':'pieza', 'existencias':1})
        self.assertContains(response, 'admin-modal-saved')
        self.assertTrue(ArticuloCochera.objects.filter(nombre='Gato').exists())

    def test_inventory_card_displays_unit_for_available_quantity(self):
        self.article.tipo = 'CONSUMIBLE'
        self.article.unidad = 'litros'
        self.article.existencias = '3.75'
        self.article.save(update_fields=['tipo', 'unidad', 'existencias'])
        response = self.client.get(self.url)
        self.assertContains(response, '3.75 litros')
        form_response = self.client.get(self.url + '?crear=1')
        self.assertContains(form_response, 'unidades-cochera')
        self.assertContains(form_response, 'value="litros"')
        self.assertContains(form_response, 'value="ml"')

    def test_l_prefix_is_only_added_to_bottle_and_gallon_units(self):
        self.article.tipo = 'CONSUMIBLE'
        self.article.existencias = '1.75'
        for unit in ('Botella', 'Galón'):
            self.article.unidad = unit
            self.article.save(update_fields=['tipo', 'existencias', 'unidad'])
            self.assertContains(self.client.get(self.url), f'1.75 L {unit}')
        self.article.unidad = 'ml'
        self.article.save(update_fields=['unidad'])
        response = self.client.get(self.url)
        self.assertContains(response, '1.75 ml')
        self.assertNotContains(response, '1.75 L ml')

    def test_delete_unused_but_preserve_used_article(self):
        article_id = self.article.pk
        self.post('eliminar')
        self.assertFalse(ArticuloCochera.objects.filter(pk=article_id).exists())
        self.article = ArticuloCochera.objects.create(nombre='Gato', tipo='HERRAMIENTA')
        self.post('usar', vehiculo=self.vehicle.pk, cantidad=1)
        self.post('eliminar')
        self.assertTrue(ArticuloCochera.objects.filter(pk=self.article.pk).exists())
        self.assertEqual(UsoCochera.objects.count(), 1)

    def test_retire_used_article_preserves_history(self):
        self.post('usar', vehiculo=self.vehicle.pk, cantidad=1)
        use = UsoCochera.objects.get()
        self.post('devolver', uso_id=use.pk)
        self.post('eliminar')
        self.article.refresh_from_db()
        self.assertFalse(self.article.activo)
        self.assertEqual(UsoCochera.objects.count(), 1)
        self.assertEqual(len(self.client.get(self.url).context['articulos']), 0)

    def test_empty_consumable_cannot_edit_but_can_retire(self):
        self.article.tipo = 'CONSUMIBLE'
        self.article.existencias = 0
        self.article.save()
        self.assertEqual(self.client.get(self.url+'?editar='+str(self.article.pk)).status_code, 302)
        self.post('guardar', nombre='Cambio', tipo='CONSUMIBLE', unidad='botella', existencias=5)
        self.article.refresh_from_db()
        self.assertEqual(self.article.existencias, 0)
        self.assertEqual(self.article.nombre, 'Aspiradora')
        self.post('eliminar')
        self.assertFalse(ArticuloCochera.objects.filter(pk=self.article.pk).exists())

    def test_independent_cochera_permission(self):
        user = User.objects.create_user(username='cochera', rol='NORMATIVO', privilegios=['JAULA_COCHERA'])
        self.client.force_login(user)
        self.assertEqual(user.pagina_inicial(), 'app_admin:cochera')
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertFalse(user.tiene_modulo('VEHICULOS'))
        user.privilegios = ['VEHICULOS']
        user.save()
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_images_are_required_at_exit_and_return(self):
        response = self.client.post(self.url, {
            'accion': 'usar', 'articulo_id': self.article.pk,
            'vehiculo': self.vehicle.pk, 'cantidad': 1,
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Agrega la imagen de salida')
        self.assertFalse(UsoCochera.objects.exists())

        self.post('usar', vehiculo=self.vehicle.pk, cantidad=1)
        use = UsoCochera.objects.get()
        response = self.client.post(self.url, {
            'accion': 'devolver', 'articulo_id': self.article.pk,
            'uso_id': use.pk,
        })
        self.assertContains(response, 'Agrega la imagen de entrada')
        use.refresh_from_db()
        self.assertIsNone(use.devuelto_en)
        self.assertFalse(use.imagen_entrada.name)
