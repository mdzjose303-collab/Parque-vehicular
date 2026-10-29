from django.db import migrations, models


def assign_frontier_optimized_model(apps, schema_editor):
    Vehiculo = apps.get_model('core', 'Vehiculo')
    Vehiculo.objects.filter(
        modelo_3d='vehiculos/modelos_3d/c50ba20266366be17b256339bffafbb5.glb'
    ).update(modelo_3d_tablet='vehiculos/modelos_3d/frontier-se-tablet-v1.glb')


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0014_user_name'),
    ]

    operations = [
        migrations.AddField(
            model_name='vehiculo',
            name='modelo_3d_tablet',
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
        migrations.RunPython(assign_frontier_optimized_model, migrations.RunPython.noop),
    ]
