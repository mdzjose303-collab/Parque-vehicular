from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0003_operacionvehicular_mobile_regreso_code_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='vehiculo',
            name='modelo_3d',
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
    ]
