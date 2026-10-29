from django.db import migrations


def create_missing_user_permission_tables(apps, schema_editor):
    """Repair legacy databases where the user M2M tables were never created."""
    User = apps.get_model('core', 'User')
    existing_tables = set(schema_editor.connection.introspection.table_names())

    for field_name in ('groups', 'user_permissions'):
        through_model = User._meta.get_field(field_name).remote_field.through
        table_name = through_model._meta.db_table
        if table_name not in existing_tables:
            schema_editor.create_model(through_model)
            existing_tables.add(table_name)


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ('core', '0046_alter_user_rol_nuevos_roles_operativos'),
    ]

    operations = [
        migrations.RunPython(
            create_missing_user_permission_tables,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
