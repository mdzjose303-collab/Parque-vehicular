from django.db import migrations


def enable_route_tolls_for_existing_users(apps, schema_editor):
    User = apps.get_model('core', 'User')
    for user in User.objects.exclude(privilegios__isnull=True):
        privileges = list(user.privilegios or [])
        if 'RUTAS_CASETAS' not in privileges and (
            'VEHICULOS' in privileges or user.rol in ('ADMIN', 'ADMIN_SERVICIOS', 'NORMATIVO')
        ):
            privileges.append('RUTAS_CASETAS')
            User.objects.filter(pk=user.pk).update(privilegios=privileges)


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0025_rutacaseta_casetaruta'),
    ]

    operations = [
        migrations.RunPython(enable_route_tolls_for_existing_users, migrations.RunPython.noop),
    ]
