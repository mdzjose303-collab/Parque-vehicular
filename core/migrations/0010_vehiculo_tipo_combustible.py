from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('core', '0009_verificacion_realizado_periodos')]
    operations = [migrations.AddField(
        model_name='vehiculo', name='tipo_combustible',
        field=models.CharField(max_length=10, choices=[('MAGNA', 'Magna'), ('PREMIUM', 'Premium'), ('DIESEL', 'Diésel')], null=True, blank=True),
    )]
