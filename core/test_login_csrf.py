from unittest.mock import patch

from django.conf import settings
from django.test import Client, SimpleTestCase
from django.urls import reverse


class LoginCsrfTests(SimpleTestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    def test_rotated_cookie_requires_refreshed_token(self):
        old_token = self.client.get(reverse('login_csrf_token')).json()['csrfToken']
        other_browser = Client(enforce_csrf_checks=True)
        other_browser.get(reverse('login_csrf_token'))
        self.client.cookies[settings.CSRF_COOKIE_NAME] = other_browser.cookies[settings.CSRF_COOKIE_NAME].value
        with patch('core.views.auth_views.authenticate') as authenticate:
            rejected = self.client.post(reverse('login'), {
                'csrfmiddlewaretoken': old_token, 'username': 'example', 'password': 'test',
            })
            self.assertEqual(rejected.status_code, 403)
            self.assertContains(rejected, 'El formulario de acceso venció', status_code=403)
            self.assertNotContains(rejected, 'Reason given for failure', status_code=403)
            authenticate.assert_not_called()

        fresh = self.client.get(reverse('login_csrf_token'))
        self.assertIn('no-store', fresh['Cache-Control'])
        with patch('core.views.auth_views.authenticate', return_value=None) as authenticate:
            accepted = self.client.post(reverse('login'), {
                'csrfmiddlewaretoken': fresh.json()['csrfToken'],
                'username': 'example', 'password': 'test',
            })
            self.assertEqual(accepted.status_code, 200)
            authenticate.assert_called_once()

    def test_missing_token_is_still_rejected(self):
        with patch('core.views.auth_views.authenticate') as authenticate:
            self.assertEqual(self.client.post(reverse('login'), {}).status_code, 403)
            authenticate.assert_not_called()

    def test_untrusted_origin_is_still_rejected(self):
        token = self.client.get(reverse('login_csrf_token')).json()['csrfToken']
        with patch('core.views.auth_views.authenticate') as authenticate:
            response = self.client.post(reverse('login'), {
                'csrfmiddlewaretoken': token,
            }, HTTP_ORIGIN='https://untrusted.invalid')
            self.assertEqual(response.status_code, 403)
            authenticate.assert_not_called()

    def test_login_is_not_cached_and_uses_refresh_endpoint(self):
        response = self.client.get(reverse('login'))
        self.assertIn('no-store', response['Cache-Control'])
        self.assertContains(response, 'data-csrf-url="/login/csrf/"')
