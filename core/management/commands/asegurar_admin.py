from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Crea o actualiza el administrador principal usando hash nativo de Django.'

    def add_arguments(self, parser):
        parser.add_argument('--email', default='admin@parquevehicular.com')
        parser.add_argument('--username', default='admin')
        parser.add_argument('--password', default='Admin12345')

    def handle(self, *args, **options):
        User = get_user_model()
        email = options['email']
        username = options['username']
        password = options['password']

        user = User.objects.filter(email=email).first()
        created = False

        if user is None:
            user = User(email=email, username=username)
            created = True
        else:
            user.username = user.username or username

        user.is_active = True
        user.is_staff = True
        user.is_superuser = True
        user.set_password(password)
        user.save()

        action = 'creado' if created else 'actualizado'
        self.stdout.write(self.style.SUCCESS(f'Administrador Django {action}: {email} / {password}'))
