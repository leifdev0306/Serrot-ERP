# core/models/clientes.py
from django.db import models
from ._base import TimeStampedModel


class Cliente(TimeStampedModel):
    nombre = models.CharField(max_length=150, unique=True)
    nit = models.CharField(max_length=40, blank=True)
    contacto = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    telefono = models.CharField(max_length=50, blank=True)
    direccion = models.TextField(blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ['nombre']

    def __str__(self):
        return self.nombre
