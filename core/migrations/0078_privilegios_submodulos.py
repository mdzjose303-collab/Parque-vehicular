from django.db import migrations


def conservar_accesos(apps, schema_editor):
    User = apps.get_model('core', 'User')
    usuarios = User.objects.using(schema_editor.connection.alias)
    for usuario in usuarios.exclude(privilegios__isnull=True).iterator():
        actuales = usuario.privilegios
        if not isinstance(actuales, list):
            continue

        operativos = usuario.rol in ('CONDUCTOR_MOBILE', 'TECNICO_MOBILE')
        nuevos = []
        if 'SERVICIOS' in actuales and not operativos and usuario.rol != 'CAPTURA_SERVICIOS':
            nuevos.extend(('COTIZACIONES_SERVICIO', 'BAJA_AUTOPARTES', 'ANALISIS_SERVICIOS'))
        if 'VERIFICACIONES' in actuales and not operativos:
            nuevos.extend(('DERECHO_VEHICULAR', 'POLIZAS_SEGURO'))
        if 'VEHICULOS' in actuales or operativos:
            nuevos.append('INCIDENCIAS')
        if 'RECURSOS_VIAJE' in actuales and not operativos:
            nuevos.append('ANALISIS_COMBUSTIBLE')

        agregados = [codigo for codigo in nuevos if codigo not in actuales]
        if agregados:
            usuarios.filter(pk=usuario.pk).update(privilegios=[*actuales, *agregados])


class Migration(migrations.Migration):
    dependencies = [('core', '0077_vincular_cuenta_conductor')]
    operations = [migrations.RunPython(conservar_accesos, migrations.RunPython.noop)]
