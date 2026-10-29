from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0004_vehiculo_modelo_3d'),
    ]

    operations = [
        migrations.AddField(
            model_name='operacionevidencia',
            name='estado',
            field=models.CharField(
                choices=[('PENDIENTE', 'Pendiente'), ('ATENDIDA', 'Atendida')],
                default='PENDIENTE',
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name='operacionevidencia',
            name='atendida_en',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='operacionevidencia',
            name='atendida_por',
            field=models.CharField(blank=True, max_length=150, null=True),
        ),
    ]
