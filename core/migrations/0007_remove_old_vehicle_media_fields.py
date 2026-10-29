from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0006_vehiculo_funciones_multiples'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='vehiculo',
            name='en_carrusel',
        ),
        migrations.RemoveField(
            model_name='vehiculo',
            name='imagen_banner',
        ),
        migrations.RemoveField(
            model_name='vehiculo',
            name='vista_360_activo',
        ),
        migrations.RemoveField(
            model_name='vehiculo',
            name='vista_360_frames',
        ),
        migrations.RemoveField(
            model_name='vehiculo',
            name='vista_360_ext',
        ),
    ]
