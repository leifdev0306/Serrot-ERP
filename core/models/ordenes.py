"""Orden de importación (Brasil o externa)."""
from django.db import models
from ._base import TimeStampedModel
from .proveedores import Proveedor


class Orden(TimeStampedModel):
    ESTADOS = [
        ('ABIERTA', 'Abierta'),
        ('EN_CURSO', 'En curso'),
        ('CERRADA', 'Cerrada'),
    ]
    TIPOS = [
        ('BRASIL', 'Brasil'),
        ('EXTERNA', 'Externa'),
    ]
    numero = models.CharField(max_length=60, unique=True, db_index=True)
    tipo = models.CharField(max_length=10, choices=TIPOS, default='BRASIL')
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name='ordenes')
    fecha = models.DateField()
    estado = models.CharField(max_length=15, choices=ESTADOS, default='ABIERTA', db_index=True)
    notas = models.TextField(blank=True)

    class Meta:
        ordering = ['-fecha', '-id']
        verbose_name = 'Orden'
        verbose_name_plural = 'Órdenes'

    def __str__(self):
        return f'Orden {self.numero}'

    def total_contenedores(self):
        return self.contenedores.filter(archivado=False).count()

    def total_valor_factura(self):
        return self.contenedores.filter(archivado=False).aggregate(
            t=models.Sum('valor_factura_usd')
        )['t'] or 0
