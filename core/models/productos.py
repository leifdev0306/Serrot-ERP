# core/models/productos.py
from django.db import models
from ._base import TimeStampedModel


class Producto(TimeStampedModel):
    nombre = models.CharField(max_length=150, unique=True)
    codigo = models.CharField(max_length=50, blank=True)
    unidad = models.CharField(max_length=20, default='Caja')
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ['nombre']

    def __str__(self):
        return self.nombre
