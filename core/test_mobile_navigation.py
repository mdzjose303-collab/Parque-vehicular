from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, RequestFactory
from django.urls import reverse
from core.views import mobile_views


class CompletedNavigationTests(SimpleTestCase):
    def test_completed_forms_and_repeated_posts_return_to_mobile_home(self):
        operation = SimpleNamespace(mobile_checklist_completed_at=True,
                                    mobile_regreso_completed_at=True, estado='ABIERTA')
        cases = [
            ('_operacion_por_token_simple', mobile_views.checklist_token, 'get'),
            ('_operacion_por_token_simple', mobile_views.guardar_checklist, 'post'),
            ('_operacion_regreso_por_token', mobile_views.regreso, 'get'),
            ('_operacion_regreso_por_token', mobile_views.guardar_regreso, 'post'),
        ]
        for helper, view, method in cases:
            with self.subTest(view=view.__name__), patch.object(mobile_views, helper, return_value=operation):
                request = getattr(RequestFactory(), method)('/mobile/')
                request.user = SimpleNamespace(is_authenticated=True)
                response = view(request, 'test-token')
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, reverse('mobile:codigo'))

    def test_pending_forms_still_render(self):
        operation = SimpleNamespace(mobile_checklist_completed_at=None,
                                    mobile_regreso_completed_at=None, estado='ABIERTA',
                                    cargas_combustible=SimpleNamespace(aggregate=lambda **kwargs: {'total': 0}))
        for helper, view, template in [
            ('_operacion_por_token_simple', mobile_views.checklist_token, 'mobile/checklist.html'),
            ('_operacion_regreso_por_token', mobile_views.regreso, 'mobile/regreso.html'),
        ]:
            with self.subTest(view=view.__name__), patch.object(mobile_views, helper, return_value=operation), patch('core.models.Checklist.objects') as manager, patch.object(mobile_views, 'render') as render:
                manager.filter.return_value.order_by.return_value.first.return_value = SimpleNamespace(items_json=[])
                request = RequestFactory().get('/mobile/')
                request.user = SimpleNamespace(is_authenticated=True)
                view(request, 'test-token')
                self.assertEqual(render.call_args.args[1], template)
