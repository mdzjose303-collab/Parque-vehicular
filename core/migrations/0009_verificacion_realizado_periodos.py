from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0008_verificacionperiodohistorial'),
    ]

    operations = [
        migrations.AddField(
            model_name='verificacionvehicular',
            name='realizado_1er_periodo_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='verificacionvehicular',
            name='realizado_2do_periodo_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
