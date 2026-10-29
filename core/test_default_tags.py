from importlib import import_module
from types import SimpleNamespace
from django.apps import apps
from django.test import TestCase
from core.models import Empresa, Vehiculo, OperacionVehicular, TagVehicular


class DefaultTagTests(TestCase):
    def test_cleanup_only_removes_unused_available_defaults(self):
        tags = [TagVehicular.objects.create(nombre=f'TAG {n}') for n in (1, 2, 3)]
        custom = TagVehicular.objects.create(nombre='TAG propio')
        tags[1].estado = 'EN_USO'
        tags[1].save()
        company = Empresa.objects.create(nombre='Empresa')
        vehicle = Vehiculo.objects.create(empresa_propietaria=company, placas='TEST-1')
        OperacionVehicular.objects.create(vehiculo=vehicle, tag=tags[2], tipo_movimiento='MANUAL', estado='CERRADA')
        cleanup = import_module('core.migrations.0049_remove_default_tags').remove_unused_defaults
        cleanup(apps, SimpleNamespace(connection=SimpleNamespace(alias='default')))
        self.assertFalse(TagVehicular.objects.filter(pk=tags[0].pk).exists())
        self.assertEqual(set(TagVehicular.objects.values_list('pk', flat=True)), {tags[1].pk, tags[2].pk, custom.pk})
        cleanup(apps, SimpleNamespace(connection=SimpleNamespace(alias='default')))
        self.assertEqual(TagVehicular.objects.count(), 3)

    def test_initial_migration_does_not_seed_tags(self):
        migration = import_module('core.migrations.0040_tagvehicular_operacionvehicular_tag').Migration
        from django.db.migrations import RunPython
        self.assertFalse(any(isinstance(operation, RunPython) for operation in migration.operations))
