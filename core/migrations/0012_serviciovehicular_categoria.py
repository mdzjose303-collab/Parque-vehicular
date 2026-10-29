from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0011_vehiculo_anio_cilindros')]
    operations = [
        migrations.AddField(
            model_name='serviciovehicular',
            name='categoria',
            field=models.CharField(
                choices=[
                    ('ELECTRICO', 'Eléctrico'), ('AFINACION', 'Afinación'),
                    ('LLANTAS', 'Llantas'), ('FRENOS', 'Frenos'),
                    ('SUSPENSION', 'Suspensión'), ('MOTOR', 'Motor'),
                    ('TRANSMISION', 'Transmisión'),
                    ('HOJALATERIA_PINTURA', 'Hojalatería y pintura'),
                    ('LUBRICACION', 'Lubricación'), ('OTROS', 'Otros'),
                ],
                default='OTROS', max_length=30,
            ),
        ),
    ]
