from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0044_operacionvehicular_acompanantes'),
    ]

    operations = [
        migrations.AddField(
            model_name='operacionvehicular',
            name='observaciones_operacion',
            field=models.TextField(blank=True, null=True),
        ),
    ]
