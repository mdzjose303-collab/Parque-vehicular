from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0029_polizaseguro'),
    ]

    operations = [
        migrations.AddField(
            model_name='vehiculo',
            name='credito_autor_3d_url',
            field=models.URLField(blank=True, max_length=500, null=True),
        ),
        migrations.AddField(
            model_name='vehiculo',
            name='credito_licencia_3d',
            field=models.CharField(blank=True, max_length=150, null=True),
        ),
        migrations.AddField(
            model_name='vehiculo',
            name='credito_modelo_3d_url',
            field=models.URLField(blank=True, max_length=500, null=True),
        ),
        migrations.AddField(
            model_name='vehiculo',
            name='credito_modificaciones_3d',
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='vehiculo',
            name='credito_plataforma_3d_url',
            field=models.URLField(blank=True, max_length=500, null=True),
        ),
    ]
