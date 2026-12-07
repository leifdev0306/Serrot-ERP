"""Crea los cinco grupos de roles y asegura perfiles para usuarios existentes."""
from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand

from core.models import PerfilUsuario

ROLES = ('ADMIN', 'OPERADOR', 'GESTOR_ADUANAL', 'CONTADOR', 'LOGISTICA')


class Command(BaseCommand):
    help = 'Crea los grupos de roles y asegura perfiles para todos los usuarios'

    def handle(self, *args, **options):
        for role in ROLES:
            group, created = Group.objects.get_or_create(name=role)
            message = f'Grupo creado: {role}' if created else f'Grupo ya existe: {role}'
            self.stdout.write(self.style.SUCCESS(message) if created else message)

        creados = 0
        for user in User.objects.all().iterator():
            _, created = PerfilUsuario.objects.get_or_create(
                usuario=user,
                defaults={'rol': 'ADMIN' if user.is_superuser else 'OPERADOR'},
            )
            creados += int(created)
        self.stdout.write(self.style.SUCCESS(f'{creados} perfiles creados para usuarios existentes.'))
        self.stdout.write(self.style.SUCCESS('Roles listos.'))
