from django.db import migrations


def allow_empty_verification_amounts(apps, schema_editor):
    if schema_editor.connection.vendor == 'mysql':
        schema_editor.execute(
            'ALTER TABLE verificaciones_vehiculares '
            'MODIFY importe_1er_periodo DECIMAL(12,2) NULL, '
            'MODIFY importe_2do_periodo DECIMAL(12,2) NULL'
        )


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ('core', '0018_descartar_realizaciones_incompatibles'),
    ]

    operations = [
        migrations.RunPython(allow_empty_verification_amounts, migrations.RunPython.noop),
    ]
