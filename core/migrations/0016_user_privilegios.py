from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0015_vehiculo_modelo_3d_tablet'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='privilegios',
            field=models.JSONField(blank=True, default=None, null=True),
        ),
    ]
