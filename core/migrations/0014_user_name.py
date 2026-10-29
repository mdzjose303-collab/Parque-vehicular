from django.db import migrations, models


def ensure_legacy_name_column(apps, schema_editor):
    table_name = 'users'
    with schema_editor.connection.cursor() as cursor:
        columns = {
            column.name
            for column in schema_editor.connection.introspection.get_table_description(cursor, table_name)
        }
    if 'name' not in columns:
        quoted_table = schema_editor.quote_name(table_name)
        quoted_column = schema_editor.quote_name('name')
        schema_editor.execute(
            f"ALTER TABLE {quoted_table} ADD COLUMN {quoted_column} varchar(255) NOT NULL DEFAULT ''"
        )


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0013_user_rol'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(ensure_legacy_name_column, migrations.RunPython.noop),
            ],
            state_operations=[
                migrations.AddField(
                    model_name='user',
                    name='name',
                    field=models.CharField(default='', max_length=255),
                ),
            ],
        ),
    ]
