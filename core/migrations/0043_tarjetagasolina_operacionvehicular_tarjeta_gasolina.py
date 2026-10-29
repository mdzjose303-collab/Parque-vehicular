from django.db import migrations, models
import django.db.models.deletion
import core.models


class Migration(migrations.Migration):
    dependencies = [('core', '0042_operacionvehicular_tag_llevado')]

    operations = [
        migrations.CreateModel(
            name='TarjetaGasolina',
            fields=[
                ('id', core.models.UnsignedBigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre', models.CharField(max_length=80, unique=True)),
                ('estado', models.CharField(choices=[('DISPONIBLE', 'Disponible'), ('EN_USO', 'En uso')], default='DISPONIBLE', max_length=20)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={'db_table': 'tarjetas_gasolina', 'ordering': ['id']},
        ),
        migrations.AddField(
            model_name='operacionvehicular', name='tarjeta_gasolina_llevada',
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='operacionvehicular', name='tarjeta_gasolina_devuelta',
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='operacionvehicular', name='tarjeta_gasolina_devuelta_en',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='operacionvehicular', name='tarjeta_gasolina',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='operaciones', to='core.tarjetagasolina'),
        ),
    ]
