from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0041_alter_tagvehicular_id')]

    operations = [
        migrations.AddField(
            model_name='operacionvehicular',
            name='tag_llevado',
            field=models.BooleanField(blank=True, null=True),
        ),
    ]
