from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


User = get_user_model()


class UsernameLoginTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='administrador',
            email='administrador@empresa.com',
            password='password-123',
            rol='ADMIN',
        )

    def test_login_uses_username_and_password(self):
        response = self.client.post(reverse('login'), {
            'username': 'administrador',
            'password': 'password-123',
        })
        self.assertRedirects(response, reverse('dashboard'))
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)

    def test_email_is_not_accepted_as_username(self):
        response = self.client.post(reverse('login'), {
            'username': 'administrador@empresa.com',
            'password': 'password-123',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Las credenciales proporcionadas son incorrectas.')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_legacy_driver_and_technician_accounts_cannot_log_in(self):
        for role in ('CONDUCTOR', 'INSTALADOR'):
            user = User.objects.create_user(
                username=f'legacy-{role.lower()}',
                password='password-123',
                rol=role,
            )

            response = self.client.post(reverse('login'), {
                'username': user.username,
                'password': 'password-123',
            })

            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'Las credenciales proporcionadas son incorrectas.')
            self.assertNotIn('_auth_user_id', self.client.session)
