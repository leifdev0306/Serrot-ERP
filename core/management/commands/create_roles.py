"""Crea los cinco grupos de roles de forma idempotente."""
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand


ROLES = ('ADMIN', 'OPERADOR', 'GESTOR_ADUANAL', 'CONTADOR', 'LOGISTICA')


class Command(BaseCommand):
    help = 'Crea los grupos de roles (idempotente)'

    def handle(self, *args, **options):
        for role in ROLES:
            group, created = Group.objects.get_or_create(name=role)
            message = f'Grupo creado: {role}' if created else f'Grupo ya existe: {role}'
            self.stdout.write(self.style.SUCCESS(message) if created else message)
        self.stdout.write(self.style.SUCCESS('Roles listos.'))
