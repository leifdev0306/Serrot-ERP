"""Crédito con proveedor y movimientos de la línea."""
from django.db import models
from decimal import Decimal

from ._base import TimeStampedModel
from .proveedores import Proveedor


class Credito(TimeStampedModel):
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name='creditos')
    monto_otorgado = models.DecimalField(max_digits=14, decimal_places=2)
    monto_usado = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    fecha_apertura = models.DateField()
    fecha_vencimiento = models.DateField(null=True, blank=True)
    activo = models.BooleanField(default=True, db_index=True)
    notas = models.TextField(blank=True)

    class Meta:
        ordering = ['-fecha_apertura']
        verbose_name = 'Crédito'
        verbose_name_plural = 'Créditos'

    def __str__(self):
        return f'Crédito {self.proveedor} · {self.monto_otorgado}'

    def monto_disponible(self) -> Decimal:
        return self.monto_otorgado - self.monto_usado

    # Snapshot de la suma real de movimientos (fuente de verdad)
    def monto_usado_real(self) -> Decimal:
        agg = self.movimientos.aggregate(
            total=models.Sum(
                models.Case(
                    models.When(tipo='USO', then='monto'),
                    models.When(tipo='DEVOLUCION', then=-models.F('monto')),
                    default=Decimal('0'),
                    output_field=models.DecimalField(),
                )
            )
        )['total']
        return agg or Decimal('0')


class MovimientoCredito(TimeStampedModel):
    TIPOS = [
        ('USO', 'Uso'),
        ('DEVOLUCION', 'Devolución'),
    ]
    credito = models.ForeignKey(Credito, on_delete=models.CASCADE, related_name='movimientos')
    tipo = models.CharField(max_length=15, choices=TIPOS)
    monto = models.DecimalField(max_digits=14, decimal_places=2)
    saldo_antes = models.DecimalField(max_digits=14, decimal_places=2)
    saldo_despues = models.DecimalField(max_digits=14, decimal_places=2)
    referencia = models.CharField(max_length=100, blank=True)
    notas = models.TextField(blank=True)

    class Meta:
        ordering = ['-fecha_creacion']
