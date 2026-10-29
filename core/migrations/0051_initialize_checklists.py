from django.db import migrations


def initialize_checklists(apps, schema_editor):
    Checklist = apps.get_model('core', 'Checklist')
    manager = Checklist.objects.using(schema_editor.connection.alias)
    defaults = {
        'SALIDA': [
            {'key': 'luces', 'label': 'Luces en buen estado', 'tipo': 'boolean'},
            {'key': 'llantas', 'label': 'Llantas en buen estado', 'tipo': 'boolean'},
            {'key': 'combustible', 'label': 'Nivel de combustible verificado', 'tipo': 'boolean'},
            {'key': 'documentos', 'label': 'Documentos del vehículo completos', 'tipo': 'boolean'},
            {'key': 'observacion_salida', 'label': 'Observación general', 'tipo': 'text'},
        ],
        'REGRESO': [
            {'key': 'danos', 'label': 'Vehículo sin daños visibles', 'tipo': 'boolean'},
            {'key': 'herramienta_completa', 'label': 'Herramienta completa', 'tipo': 'boolean'},
            {'key': 'limpieza', 'label': 'Unidad en condiciones aceptables', 'tipo': 'boolean'},
            {'key': 'incidencias_reportadas', 'label': 'Incidencias reportadas', 'tipo': 'boolean'},
            {'key': 'observacion_regreso', 'label': 'Observación general', 'tipo': 'text'},
        ],
    }
    for stage, items in defaults.items():
        if manager.filter(tipo=stage, activo=True).exists():
            continue
        previous = manager.filter(tipo=stage).order_by('-version', '-id').first()
        if previous:
            # Conservar las preguntas de una versión existente al habilitarla.
            manager.filter(pk=previous.pk).update(activo=True)
        else:
            manager.create(tipo=stage, nombre=f'Checklist de {"salida" if stage == "SALIDA" else "regreso"}',
                           version='1', activo=True, items_json=items)


class Migration(migrations.Migration):
    dependencies = [('core', '0050_destinos_guardados')]
    operations = [migrations.RunPython(initialize_checklists, migrations.RunPython.noop)]
