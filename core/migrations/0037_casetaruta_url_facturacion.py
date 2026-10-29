from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0036_polizasegurohistorial'),
    ]

    operations = [
        migrations.AddField(
            model_name='casetaruta',
            name='url_facturacion',
            field=models.URLField(blank=True, max_length=500, null=True),
        ),
    ]
