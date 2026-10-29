from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0043_tarjetagasolina_operacionvehicular_tarjeta_gasolina')]

    operations = [
        migrations.AddField(
            model_name='operacionvehicular',
            name='acompanantes',
            field=models.ManyToManyField(blank=True, related_name='operaciones_como_acompanante', to='core.conductor'),
        ),
    ]
