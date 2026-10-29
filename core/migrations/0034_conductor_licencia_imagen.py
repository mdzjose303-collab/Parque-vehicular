from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0033_agregar_rol_captura_servicios'),
    ]

    operations = [
        migrations.AddField(
            model_name='conductor',
            name='licencia_imagen',
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
    ]
