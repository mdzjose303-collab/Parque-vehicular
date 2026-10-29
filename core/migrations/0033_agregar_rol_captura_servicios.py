from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0032_conductorregistrolink'),
    ]

    operations = [
        migrations.AlterField(
            model_name='user',
            name='rol',
            field=models.CharField(
                choices=[
                    ('ADMIN', 'Administrador'),
                    ('ADMIN_SERVICIOS', 'Administrador de servicios'),
                    ('CAPTURA_SERVICIOS', 'Capturista de servicios de taller'),
                    ('NORMATIVO', 'Normativo'),
                ],
                default='ADMIN',
                max_length=24,
            ),
        ),
    ]
