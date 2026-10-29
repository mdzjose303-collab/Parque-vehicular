from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, SimpleTestCase

from core.views import tablet_views


class TabletIncidentPermissionTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_anonymous_user_cannot_mark_incident_as_resolved(self):
        request = self.factory.post('/tablet/incidencias/5/atender/')
        request.user = AnonymousUser()

        with patch.object(tablet_views, 'get_object_or_404') as get_object:
            response = tablet_views.atender_incidencia_mobile(request, 5)

        self.assertEqual(response.status_code, 403)
        get_object.assert_not_called()

    def test_driver_cannot_mark_incident_as_resolved(self):
        request = self.factory.post('/tablet/incidencias/5/atender/')
        request.user = SimpleNamespace(
            is_authenticated=True,
            is_superuser=False,
            rol='CONDUCTOR',
        )

        with patch.object(tablet_views, 'get_object_or_404') as get_object:
            response = tablet_views.atender_incidencia_mobile(request, 5)

        self.assertEqual(response.status_code, 403)
        get_object.assert_not_called()

    def test_admin_can_mark_incident_as_resolved(self):
        request = self.factory.post(
            '/tablet/incidencias/5/atender/',
            {'next': '/tablet/vehiculos/'},
        )
        request.user = SimpleNamespace(
            is_authenticated=True,
            is_superuser=False,
            rol='ADMIN',
            get_username=lambda: 'administrador',
        )
        evidence = Mock()

        with patch.object(tablet_views, 'get_object_or_404', return_value=evidence):
            response = tablet_views.atender_incidencia_mobile(request, 5)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, '/tablet/vehiculos/')
        self.assertEqual(evidence.estado, 'ATENDIDA')
        self.assertEqual(evidence.atendida_por, 'administrador')
        evidence.save.assert_called_once()

