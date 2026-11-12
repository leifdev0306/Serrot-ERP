"""Perfil de usuario con rol."""
from django.contrib.auth.models import User
from django.db import models


class PerfilUsuario(models.Model):
    ROLES = [
        ('ADMIN', 'Administrador'),
        ('OPERADOR', 'Operador'),
        ('GESTOR_ADUANAL', 'Gestor aduanal'),
        ('CONTADOR', 'Contador'),
        ('LOGISTICA', 'Logística'),
    ]
    usuario = models.OneToOneField(User, on_delete=models.CASCADE, related_name='perfil')
    rol = models.CharField(max_length=20, choices=ROLES, default='OPERADOR')

    def __str__(self):
        return f'{self.usuario.username} ({self.get_rol_display()})'

    @property
    def puede_gestionar_usuarios(self):
        return self.rol == 'ADMIN'

    @property
    def puede_crear_contenedor(self):
        return self.rol in ('ADMIN', 'OPERADOR')

    @property
    def puede_registrar_pago(self):
        return self.rol in ('ADMIN', 'OPERADOR', 'CONTADOR')

    @property
    def puede_gestionar_caja(self):
        return self.rol in ('ADMIN', 'OPERADOR', 'CONTADOR')

    @property
    def puede_gestionar_logistica(self):
        return self.rol in ('ADMIN', 'OPERADOR', 'GESTOR_ADUANAL', 'LOGISTICA')
