from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('core', '0010_vehiculo_tipo_combustible')]
    operations = [
        migrations.AddField(model_name='vehiculo', name='anio', field=models.PositiveSmallIntegerField(null=True, blank=True)),
        migrations.AddField(model_name='vehiculo', name='numero_cilindros', field=models.PositiveSmallIntegerField(null=True, blank=True)),
    ]
