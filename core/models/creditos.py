"""Crédito con proveedor y movimientos de la línea."""
from decimal import Decimal
from django.db import models
from django.db.models import F
from django.utils import timezone

from ._base import TimeStampedModel
from .proveedores import Proveedor


class Credito(TimeStampedModel):
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name='creditos')
    es_principal = models.BooleanField(default=False, db_index=True)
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
        constraints = [
            models.UniqueConstraint(
                fields=['es_principal'],
                condition=models.Q(es_principal=True),
                name='unico_credito_principal',
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(es_principal=False)
                    | models.Q(monto_otorgado=Decimal('200000.00'))
                ),
                name='credito_principal_limite_fijo',
            ),
        ]

    def __str__(self):
        return f'Crédito {self.proveedor} · {self.monto_otorgado}'

    def monto_disponible(self) -> Decimal:
        return self.monto_otorgado - self.monto_usado

    @classmethod
    def obtener_linea_principal(cls):
        proveedor, _ = Proveedor.objects.get_or_create(
            nombre='Línea de crédito principal',
            defaults={'pais': 'General', 'requiere_naviera': False},
        )
        credito, _ = cls.objects.get_or_create(
            es_principal=True,
            defaults={
                'proveedor': proveedor,
                'monto_otorgado': Decimal('200000.00'),
                'fecha_apertura': timezone.localdate(),
                'activo': True,
            },
        )
        return credito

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


class SaldoAFavor(TimeStampedModel):
    """Libro mayor de excedentes y usos de saldo a favor."""
    TIPOS = [
        ('GENERADO', 'Generado (Excedente)'),
        ('USADO', 'Usado en Pago'),
    ]

    tipo = models.CharField(max_length=15, choices=TIPOS)
    monto = models.DecimalField(max_digits=14, decimal_places=2)
    proveedor = models.ForeignKey(
        'Proveedor',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text='Opcional. Si el saldo es específico de un proveedor.',
    )
    pago_origen = models.ForeignKey(
        'Pago',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='saldos_generados',
        help_text='Pago relacionado con la generación o uso de este saldo.',
    )
    notas = models.TextField(blank=True)
    creado_por = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ['-fecha_creacion']
        verbose_name = 'Saldo a Favor'
        verbose_name_plural = 'Saldos a Favor'

    def __str__(self):
        return f'{self.tipo} · ${self.monto}'

    @classmethod
    def total_disponible(cls):
        total = cls.objects.aggregate(
            total=models.Sum(
                models.Case(
                    models.When(tipo='GENERADO', then=F('monto')),
                    models.When(tipo='USADO', then=-F('monto')),
                    default=Decimal('0'),
                    output_field=models.DecimalField(max_digits=14, decimal_places=2),
                )
            )
        )['total']
        return total if total is not None else Decimal('0')
