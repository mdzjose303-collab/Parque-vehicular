from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0030_vehiculo_creditos_modelo_3d'),
    ]

    operations = [
        migrations.AlterField(
            model_name='user',
            name='rol',
            field=models.CharField(
                choices=[
                    ('ADMIN', 'Administrador'),
                    ('ADMIN_SERVICIOS', 'Administrador de servicios'),
                    ('NORMATIVO', 'Normativo'),
                ],
                default='ADMIN',
                max_length=24,
            ),
        ),
    ]
