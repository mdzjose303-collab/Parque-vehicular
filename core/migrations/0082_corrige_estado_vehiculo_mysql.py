from django.db import migrations


def corregir_estado_mysql(apps, schema_editor):
    if schema_editor.connection.vendor != 'mysql':
        return

    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SHOW COLUMNS FROM vehiculos LIKE 'estado'")
        columna = cursor.fetchone()
        if columna and columna[1].lower().startswith('enum('):
            cursor.execute(
                "ALTER TABLE vehiculos MODIFY COLUMN estado "
                "VARCHAR(20) NOT NULL DEFAULT 'DISPONIBLE'"
            )


class Migration(migrations.Migration):
    atomic = False
    dependencies = [('core', '0081_vehiculo_no_disponible')]
    operations = [
        migrations.RunPython(corregir_estado_mysql, migrations.RunPython.noop),
    ]
