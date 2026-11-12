"""CuentaEmpresa, MovimientoCaja y CierreCaja."""
from decimal import Decimal

from django.db import models

from ._base import TimeStampedModel
from .pagos import Pago


class CuentaEmpresa(TimeStampedModel):
    nombre = models.CharField(max_length=100, unique=True)
    banco = models.CharField(max_length=100, blank=True)
    numero_cuenta = models.CharField(max_length=60, blank=True)
    moneda = models.CharField(max_length=10, default='USD')
    saldo_inicial = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    activa = models.BooleanField(default=True)

    class Meta:
        ordering = ['nombre']

    def __str__(self):
        return self.nombre

    def saldo_actual(self) -> Decimal:
        agg = self.movimientos.aggregate(
            ingresos=models.Sum(
                models.Case(
                    models.When(tipo='INGRESO', then='monto'),
                    default=Decimal('0'),
                    output_field=models.DecimalField(),
                )
            ),
            egresos=models.Sum(
                models.Case(
                    models.When(tipo='EGRESO', then='monto'),
                    default=Decimal('0'),
                    output_field=models.DecimalField(),
                )
            ),
            ajustes=models.Sum(
                models.Case(
                    models.When(tipo='AJUSTE', then='monto'),
                    default=Decimal('0'),
                    output_field=models.DecimalField(),
                )
            ),
        )
        return (
            self.saldo_inicial
            + (agg['ingresos'] or Decimal('0'))
            - (agg['egresos'] or Decimal('0'))
            + (agg['ajustes'] or Decimal('0'))
        )


class MovimientoCaja(TimeStampedModel):
    TIPOS = [
        ('INGRESO', 'Ingreso'),
        ('EGRESO', 'Egreso'),
        ('AJUSTE', 'Ajuste'),
    ]
    cuenta = models.ForeignKey(CuentaEmpresa, on_delete=models.CASCADE, related_name='movimientos')
    tipo = models.CharField(max_length=15, choices=TIPOS)
    monto = models.DecimalField(max_digits=14, decimal_places=2)
    concepto = models.CharField(max_length=255, blank=True)
    fecha = models.DateField()
    pago = models.ForeignKey(
        Pago, on_delete=models.SET_NULL, null=True, blank=True, related_name='movimientos_caja',
        help_text='Movimiento generado automáticamente por un Pago.',
    )
    creado_por = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ['-fecha', '-fecha_creacion']
        indexes = [
            models.Index(fields=['cuenta', 'fecha']),
            models.Index(fields=['pago']),
        ]


class CierreCaja(TimeStampedModel):
    fecha = models.DateField(unique=True, db_index=True)
    saldo_sistema = models.DecimalField(max_digits=14, decimal_places=2)
    saldo_banco = models.DecimalField(max_digits=14, decimal_places=2)
    diferencia = models.DecimalField(max_digits=14, decimal_places=2)
    notas = models.TextField(blank=True)
    cerrado_por = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ['-fecha']
        verbose_name = 'Cierre de caja'
        verbose_name_plural = 'Cierres de caja'

    def save(self, *args, **kwargs):
        self.diferencia = self.saldo_banco - self.saldo_sistema
        super().save(*args, **kwargs)
