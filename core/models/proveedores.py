"""Proveedor y Naviera."""
from django.db import models
from ._base import TimeStampedModel


class Proveedor(TimeStampedModel):
    nombre = models.CharField(max_length=150, unique=True)
    pais = models.CharField(max_length=80, default='Brasil')
    contacto = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    telefono = models.CharField(max_length=50, blank=True)
    requiere_naviera = models.BooleanField(
        default=True,
        help_text='Si es False, los contenedores de este proveedor pueden crearse sin naviera.',
    )
    notas = models.TextField(blank=True)
    activo = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Proveedor'
        verbose_name_plural = 'Proveedores'

    def __str__(self):
        return self.nombre


class Naviera(TimeStampedModel):
    nombre = models.CharField(max_length=100, unique=True)
    codigo = models.CharField(
        max_length=20, blank=True,
        help_text='Código usado por el adapter de tracking (CMA, HAPAG, MAERSK).',
    )
    activa = models.BooleanField(default=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Naviera'
        verbose_name_plural = 'Navieras'

    def __str__(self):
        return self.nombre
