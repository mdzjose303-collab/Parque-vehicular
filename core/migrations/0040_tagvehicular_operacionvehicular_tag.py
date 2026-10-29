from django.db import migrations, models
import django.db.models.deletion


def crear_tags(apps, schema_editor):
    TagVehicular = apps.get_model('core', 'TagVehicular')
    for numero in range(1, 4):
        TagVehicular.objects.get_or_create(nombre=f'TAG {numero}')


def eliminar_tags(apps, schema_editor):
    TagVehicular = apps.get_model('core', 'TagVehicular')
    TagVehicular.objects.filter(nombre__in=['TAG 1', 'TAG 2', 'TAG 3']).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0039_remove_rutacaseta_alimentos')]

    operations = [
        migrations.CreateModel(
            name='TagVehicular',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre', models.CharField(max_length=50, unique=True)),
                ('estado', models.CharField(choices=[('DISPONIBLE', 'Disponible'), ('EN_USO', 'En uso')], default='DISPONIBLE', max_length=20)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={'db_table': 'tags_vehiculares', 'ordering': ['id']},
        ),
        migrations.AddField(
            model_name='operacionvehicular', name='tag_devuelto',
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='operacionvehicular', name='tag_devuelto_en',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='operacionvehicular', name='tag',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='operaciones', to='core.tagvehicular'),
        ),
        migrations.RunPython(crear_tags, eliminar_tags),
    ]
