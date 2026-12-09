from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from core.models import Empresa


User = get_user_model()


class UserRoleTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='admin-role', email='admin@test.local', password='test-pass', rol='ADMIN')

    def test_operational_module_selection_is_respected_on_create_and_edit(self):
        empresa = Empresa.objects.create(nombre='Empresa de prueba')
        self.client.force_login(self.admin)
        for rol in User.ROLES_OPERATIVOS_MOBILE:
            with self.subTest(rol=rol):
                datos = {
                    'username': rol.lower(), 'email': f'{rol.lower()}@test.local',
                    'empresa': empresa.pk, 'rol': rol, 'is_active': 'on',
                }
                respuesta = self.client.post(reverse('usuario_create'), {
                    **datos, 'password': 'prueba-usuario-123',
                    'password_confirmation': 'prueba-usuario-123',
                    'privilegios': ['RECURSOS_VIAJE', 'VEHICULOS'],
                })
                usuario = User.objects.get(username=datos['username'])
                self.assertRedirects(respuesta, reverse('usuario_detail', args=[usuario.pk]))
                self.assertEqual(usuario.privilegios, ['MOBILE', 'RECURSOS_VIAJE'])
                self.assertEqual(usuario.modulos_asignados, ('MOBILE', 'RECURSOS_VIAJE'))

                respuesta = self.client.post(reverse('usuario_edit', args=[usuario.pk]), {
                    **datos, 'privilegios': ['TABLET'],
                })
                self.assertRedirects(respuesta, reverse('usuario_detail', args=[usuario.pk]))
                usuario.refresh_from_db()
                self.assertEqual(usuario.modulos_asignados, ('MOBILE', 'TABLET'))
                self.client.force_login(usuario)
                self.assertEqual(self.client.get(reverse('app_admin:recursos_viaje')).status_code, 403)
                self.assertEqual(self.client.get(reverse('app_admin:rutas_casetas_list')).status_code, 403)
                self.client.force_login(self.admin)

    def test_admin_can_create_user_and_assigned_functions_are_visible(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse('usuario_create'), {
            'username': 'servicios-user', 'email': 'servicios@test.local',
            'password': 'password-123', 'password_confirmation': 'password-123',
            'first_name': 'Usuario', 'last_name': 'Servicios', 'rol': 'ADMIN_SERVICIOS',
            'privilegios': ['VEHICULOS', 'SERVICIOS'],
        })
        usuario = User.objects.get(username='servicios-user')
        self.assertEqual(usuario.name, 'Usuario Servicios')
        self.assertRedirects(response, reverse('usuario_detail', args=[usuario.id]))
        response = self.client.get(reverse('usuario_detail', args=[usuario.id]))
        self.assertContains(response, 'Administrador de servicios')
        self.assertContains(response, 'Servicios vehiculares')

    def test_custom_module_privileges_are_saved_and_enforced(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse('usuario_create'), {
            'username': 'custom-user', 'email': 'custom@test.local',
            'password': 'password-123', 'password_confirmation': 'password-123',
            'first_name': 'Usuario', 'last_name': 'Personalizado', 'rol': 'ADMIN_SERVICIOS',
            'privilegios': ['EMPRESAS', 'SERVICIOS', 'TABLET'],
        })
        usuario = User.objects.get(username='custom-user')
        self.assertRedirects(response, reverse('usuario_detail', args=[usuario.id]))
        self.assertEqual(usuario.modulos_asignados, ('EMPRESAS', 'SERVICIOS', 'TABLET'))

        self.client.force_login(usuario)
        self.assertEqual(self.client.get(reverse('app_admin:empresas_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('app_admin:servicios_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('tablet:vehiculos')).status_code, 200)
        self.assertEqual(self.client.get(reverse('app_admin:vehiculos_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 403)

    def test_non_admin_cannot_manage_users(self):
        user = User.objects.create_user(username='driver-role', password='test-pass', rol='CONDUCTOR')
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse('usuarios_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('usuario_create')).status_code, 403)
        self.assertEqual(self.client.get(reverse('usuario_detail', args=[self.admin.id])).status_code, 403)
        self.assertEqual(self.client.get(reverse('usuario_detail', args=[user.id])).status_code, 200)

    def test_driver_and_technician_roles_are_not_offered(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse('usuario_create'))

        self.assertNotContains(response, '<option value="CONDUCTOR"', html=False)
        self.assertNotContains(response, '<option value="INSTALADOR"', html=False)
        self.assertContains(response, 'data-password-toggle')

    def test_driver_and_technician_accounts_cannot_be_created_from_panel(self):
        self.client.force_login(self.admin)
        base_data = {
            'email': 'operativo@test.local',
            'password': 'password-123',
            'password_confirmation': 'password-123',
            'privilegios': ['MOBILE'],
        }

        for role in ('CONDUCTOR', 'INSTALADOR'):
            response = self.client.post(reverse('usuario_create'), {
                **base_data,
                'username': f'operativo-{role.lower()}',
                'rol': role,
            })
            self.assertEqual(response.status_code, 200)
            self.assertFalse(User.objects.filter(username=f'operativo-{role.lower()}').exists())

    def test_admin_can_edit_existing_user_privileges(self):
        user = User.objects.create_user(
            username='editable-role', password='test-pass', rol='CONDUCTOR',
            privilegios=['MOBILE'],
        )
        self.client.force_login(self.admin)

        response = self.client.post(reverse('usuario_privilegios_edit', args=[user.id]), {
            'privilegios': ['VEHICULOS', 'TABLET'],
        })

        user.refresh_from_db()
        self.assertRedirects(response, reverse('usuario_detail', args=[user.id]))
        self.assertEqual(user.modulos_asignados, ('VEHICULOS', 'TABLET'))

    def test_non_admin_cannot_edit_user_privileges(self):
        user = User.objects.create_user(username='restricted-editor', password='test-pass', rol='CONDUCTOR')
        self.client.force_login(user)

        response = self.client.get(reverse('usuario_privilegios_edit', args=[self.admin.id]))

        self.assertEqual(response.status_code, 403)

    def test_admin_cannot_remove_own_user_management_privilege(self):
        self.client.force_login(self.admin)

        response = self.client.post(reverse('usuario_privilegios_edit', args=[self.admin.id]), {
            'privilegios': ['DASHBOARD'],
        })

        self.admin.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertIn('USUARIOS', self.admin.modulos_asignados)

    def test_roles_are_restricted_to_their_modules(self):
        services = User.objects.create_user(username='services-role', password='test-pass', rol='ADMIN_SERVICIOS')
        self.client.force_login(services)
        self.assertEqual(self.client.get(reverse('app_admin:servicios_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('app_admin:verificaciones_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 403)

    def test_new_operational_roles_have_expected_default_modules(self):
        normativo = User.objects.create_user(username='normativo-default', password='test-pass', rol=User.ROL_NORMATIVO)
        capturista = User.objects.create_user(username='captura-casetas', password='test-pass', rol=User.ROL_CAPTURA_SERVICIOS)
        rutas = User.objects.create_user(username='admin-rutas', password='test-pass', rol=User.ROL_ADMIN_RUTAS)
        recursos = User.objects.create_user(username='admin-recursos', password='test-pass', rol=User.ROL_ADMIN_TAGS_TARJETAS)

        self.assertEqual(normativo.modulos_asignados, ('VEHICULOS', 'CONDUCTORES'))
        self.assertEqual(capturista.modulos_asignados, ('SERVICIOS', 'RUTAS_CASETAS'))
        self.assertEqual(rutas.modulos_asignados, ('DASHBOARD', 'TABLET'))
        self.assertEqual(recursos.modulos_asignados, ('DASHBOARD', 'RECURSOS_VIAJE'))

        self.client.force_login(rutas)
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 200)
        self.assertEqual(self.client.get(reverse('tablet:vehiculos')).status_code, 200)
        self.assertEqual(self.client.get(reverse('app_admin:recursos_viaje')).status_code, 403)

        self.client.force_login(recursos)
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 200)
        self.assertEqual(self.client.get(reverse('app_admin:recursos_viaje')).status_code, 200)
        self.assertEqual(self.client.get(reverse('app_admin:rutas_casetas_list')).status_code, 403)

    def test_existing_default_role_is_admin(self):
        user = User.objects.create_user(username='default-role', password='test-pass')
        self.assertEqual(user.rol, 'ADMIN')
        self.assertIn('Administración de usuarios', user.funciones_asignadas)

    def test_admin_can_replace_user_and_change_role(self):
        user = User.objects.create_user(
            username='persona-anterior', email='anterior@test.local', password='old-password',
            first_name='Persona', last_name='Anterior', rol='ADMIN_SERVICIOS',
            privilegios=['SERVICIOS'],
        )
        self.client.force_login(self.admin)
        response = self.client.post(reverse('usuario_edit', args=[user.id]), {
            'username': 'persona-nueva', 'email': 'nueva@test.local',
            'first_name': 'Persona', 'last_name': 'Nueva', 'rol': 'NORMATIVO',
            'is_active': 'on', 'privilegios': ['VERIFICACIONES', 'RUTAS_CASETAS'],
            'password': 'new-password-123', 'password_confirmation': 'new-password-123',
        })
        user.refresh_from_db()
        self.assertRedirects(response, reverse('usuario_detail', args=[user.id]))
        self.assertEqual(user.username, 'persona-nueva')
        self.assertEqual(user.rol, 'NORMATIVO')
        self.assertEqual(user.modulos_asignados, ('VERIFICACIONES', 'RUTAS_CASETAS'))
        self.assertTrue(user.check_password('new-password-123'))

    def test_admin_edit_form_can_reveal_new_password_fields(self):
        user = User.objects.create_user(username='password-editable', password='test-pass')
        self.client.force_login(self.admin)
        response = self.client.get(reverse('usuario_edit', args=[user.id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-password-toggle')
        self.assertNotContains(response, user.password)

    def test_admin_sees_protected_password_and_reset_action_in_user_detail(self):
        user = User.objects.create_user(username='password-detail', password='secret-pass-123')
        self.client.force_login(self.admin)
        response = self.client.get(reverse('usuario_detail', args=[user.id]))
        self.assertContains(response, '¿Olvidó su contraseña?')
        self.assertContains(response, 'Restablecer contraseña')
        self.assertNotContains(response, 'secret-pass-123')
        self.assertNotContains(response, user.password)

    def test_editing_service_capture_role_keeps_services_and_custom_modules(self):
        user = User.objects.create_user(username='captura-editable', email='captura@test.local', password='test-pass')
        self.client.force_login(self.admin)
        self.client.post(reverse('usuario_edit', args=[user.id]), {
            'username': user.username, 'email': user.email, 'rol': 'CAPTURA_SERVICIOS',
            'is_active': 'on', 'privilegios': ['SERVICIOS', 'MOBILE'],
        })
        user.refresh_from_db()
        self.assertEqual(user.privilegios, ['SERVICIOS', 'MOBILE'])
        self.assertEqual(user.modulos_asignados, ('SERVICIOS', 'MOBILE'))

    def test_admin_can_delete_another_user(self):
        user = User.objects.create_user(username='delete-me', password='test-pass', rol='ADMIN_SERVICIOS')
        self.client.force_login(self.admin)
        response = self.client.post(reverse('usuario_delete', args=[user.id]))
        self.assertRedirects(response, reverse('usuarios_list'))
        self.assertFalse(User.objects.filter(pk=user.id).exists())

    def test_admin_cannot_delete_own_account(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('usuario_delete', args=[self.admin.id]))
        self.assertTrue(User.objects.filter(pk=self.admin.id).exists())

    def test_non_admin_cannot_edit_or_delete_users(self):
        user = User.objects.create_user(username='limited', password='test-pass', rol='ADMIN_SERVICIOS')
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse('usuario_edit', args=[self.admin.id])).status_code, 403)
        self.assertEqual(self.client.post(reverse('usuario_delete', args=[self.admin.id])).status_code, 403)

    def test_last_active_admin_cannot_be_changed_to_another_role(self):
        manager = User.objects.create_user(
            username='user-manager', email='manager@test.local', password='test-pass',
            rol='ADMIN_SERVICIOS', privilegios=['USUARIOS'],
        )
        self.client.force_login(manager)
        response = self.client.post(reverse('usuario_edit', args=[self.admin.id]), {
            'username': self.admin.username, 'email': self.admin.email,
            'rol': 'NORMATIVO', 'is_active': 'on', 'privilegios': ['VERIFICACIONES'],
        })
        self.admin.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.admin.rol, 'ADMIN')
