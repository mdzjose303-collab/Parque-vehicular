from django.db import migrations


def remove_unused_defaults(apps, schema_editor):
    Tag = apps.get_model('core', 'TagVehicular')
    Tag.objects.using(schema_editor.connection.alias).filter(
        nombre__in=['TAG 1', 'TAG 2', 'TAG 3'],
        estado='DISPONIBLE', operaciones__isnull=True,
    ).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0048_web_push_notifications')]
    operations = [migrations.RunPython(remove_unused_defaults, migrations.RunPython.noop)]
