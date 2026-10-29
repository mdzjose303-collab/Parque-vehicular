from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0020_verificacion_unica_por_vehiculo_anio'),
    ]

    operations = [
        migrations.AddField(
            model_name='verificacionvehicular',
            name='eliminada',
            field=models.BooleanField(default=False),
        ),
    ]
