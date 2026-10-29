from types import SimpleNamespace
from django.test import SimpleTestCase, RequestFactory
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.backends.signed_cookies import SessionStore
from django.http import HttpResponse
from core.middlewares import PreventBackHistoryMiddleware
from core.views import auth_views, main_views


class SessionHistoryTests(SimpleTestCase):
    def test_logout_flushes_session_and_dashboard_requires_login(self):
        request = RequestFactory().post('/logout/')
        request.session = SessionStore()
        request.session['_auth_user_id'] = '123'
        request.user = SimpleNamespace(is_authenticated=True)
        response = auth_views.logout_view(request)
        self.assertEqual(response.url, '/login/')
        self.assertEqual(dict(request.session), {})
        self.assertFalse(request.user.is_authenticated)
        request.path = '/dashboard/'
        response = main_views.dashboard(request)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith('/login/'))

    def test_auth_and_profile_responses_cannot_be_cached(self):
        for path in ['/login/', '/logout/', '/profile/', '/dashboard/']:
            with self.subTest(path=path):
                request = RequestFactory().get(path)
                request.user = AnonymousUser()
                response = PreventBackHistoryMiddleware(lambda r: HttpResponse())(request)
                self.assertIn('no-store', response['Cache-Control'])

    def test_all_authenticated_pages_cannot_be_cached(self):
        request = RequestFactory().get('/other-protected-page/')
        request.user = SimpleNamespace(is_authenticated=True)
        response = PreventBackHistoryMiddleware(lambda r: HttpResponse())(request)
        self.assertIn('no-store', response['Cache-Control'])
