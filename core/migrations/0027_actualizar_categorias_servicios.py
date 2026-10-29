from django.db import migrations, models


def migrate_service_categories(apps, schema_editor):
    Service = apps.get_model('core', 'ServicioVehicular')
    mappings = {
        'AFINACION': 'MOTOR_AFINACION',
        'MOTOR': 'MOTOR_AFINACION',
        'TRANSMISION': 'MOTOR_AFINACION',
        'LUBRICACION': 'MOTOR_AFINACION',
        'HOJALATERIA_PINTURA': 'CARROCERIA',
        'OTROS': 'ACCESORIOS',
    }
    for previous, current in mappings.items():
        Service.objects.filter(categoria=previous).update(categoria=current)


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0026_habilitar_rutas_casetas_usuarios'),
    ]

    operations = [
        migrations.RunPython(migrate_service_categories, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='serviciovehicular',
            name='categoria',
            field=models.CharField(
                choices=[
                    ('MOTOR_AFINACION', 'Motor/Afinación'),
                    ('CARROCERIA', 'Carrocería'),
                    ('LLANTAS', 'Llantas'),
                    ('SUSPENSION', 'Suspensión'),
                    ('FRENOS', 'Frenos'),
                    ('ELECTRICO', 'Eléctrico'),
                    ('ACCESORIOS', 'Accesorios'),
                ],
                default='ACCESORIOS',
                max_length=30,
            ),
        ),
    ]
