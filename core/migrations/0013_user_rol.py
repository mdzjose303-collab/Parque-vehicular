from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0012_serviciovehicular_categoria')]
    operations = [
        migrations.AddField(
            model_name='user', name='rol',
            field=models.CharField(choices=[('ADMIN', 'Administrador'), ('CONDUCTOR', 'Conductor'), ('INSTALADOR', 'Instalador'), ('ADMIN_SERVICIOS', 'Administrador de servicios'), ('NORMATIVO', 'Normativo')], default='ADMIN', max_length=24),
        ),
    ]
