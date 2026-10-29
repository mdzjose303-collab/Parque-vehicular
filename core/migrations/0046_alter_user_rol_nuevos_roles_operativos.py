from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0045_operacionvehicular_observaciones_operacion'),
    ]

    operations = [
        migrations.AlterField(
            model_name='user',
            name='rol',
            field=models.CharField(
                choices=[
                    ('ADMIN', 'Administrador'),
                    ('ADMIN_SERVICIOS', 'Administrador de servicios'),
                    ('CAPTURA_SERVICIOS', 'Capturista de servicios de taller y casetas'),
                    ('NORMATIVO', 'Normativo'),
                    ('ADMIN_RUTAS', 'Administrador de rutas'),
                    ('ADMIN_TAGS_TARJETAS', 'Administrador de TAGs y tarjetas'),
                ],
                default='ADMIN',
                max_length=24,
            ),
        ),
    ]
