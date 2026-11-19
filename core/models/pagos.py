"""Pago, PagoOrden y PagoAuditoria."""
from decimal import Decimal

from django.db import models

from ._base import TimeStampedModel
from .contenedores import Contenedor
from .ordenes import Orden
from .creditos import Credito


class Pago(TimeStampedModel):
    ESTADOS = [
        ('PENDIENTE', 'Pendiente'),
        ('PARCIAL', 'Parcial'),
        ('PAGADO', 'Pagado'),
        ('VENCIDO', 'Vencido'),
    ]
    TIPOS = [
        ('DEPOSITO', 'Depósito'),
        ('SALDO', 'Saldo'),
        ('AJUSTE', 'Ajuste'),
        ('GASTO_EXTRA', 'Gasto extra'),
    ]
    METODOS = [
        ('TRANSFERENCIA', 'Transferencia'),
        ('EFECTIVO', 'Efectivo'),
        ('CREDITO', 'Crédito'),
        ('CHEQUE', 'Cheque'),
        ('SALDO_FAVOR', 'Saldo a favor'),
    ]

    contenedor = models.ForeignKey(
        Contenedor, on_delete=models.CASCADE, related_name='pagos',
        null=True, blank=True,
    )
    tipo = models.CharField(max_length=20, choices=TIPOS)
    estado = models.CharField(max_length=15, choices=ESTADOS, default='PENDIENTE', db_index=True)

    monto_usd = models.DecimalField(max_digits=14, decimal_places=2)
    tasa_cambio = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    monto_cup = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    metodo = models.CharField(max_length=20, choices=METODOS, default='TRANSFERENCIA')
    credito = models.ForeignKey(
        Credito, on_delete=models.SET_NULL, null=True, blank=True, related_name='pagos',
    )

    fecha_pago = models.DateField(null=True, blank=True)
    fecha_vencimiento = models.DateField(null=True, blank=True, db_index=True)
    numero_referencia = models.CharField(max_length=100, blank=True, db_index=True)
    notas = models.TextField(blank=True)
    archivo_comprobante = models.FileField(
        upload_to='comprobantes/%Y/%m/', null=True, blank=True,
    )

    creado_por = models.CharField(max_length=150, blank=True)
    es_historico = models.BooleanField(
        default=False,
        db_index=True,
        help_text='Importado desde Excel. No genera MovimientoCaja.',
    )

    class Meta:
        ordering = ['-fecha_creacion']
        indexes = [
            models.Index(fields=['estado', 'tipo']),
            models.Index(fields=['contenedor', 'estado']),
        ]
        verbose_name = 'Pago'
        verbose_name_plural = 'Pagos'

    def __str__(self):
        return f'Pago {self.tipo} · {self.monto_usd} USD ({self.estado})'

    def marcar_pagado(self):
        self.estado = 'PAGADO'
        if not self.fecha_pago:
            from django.utils import timezone
            self.fecha_pago = timezone.localdate()
        self.save(update_fields=['estado', 'fecha_pago', 'fecha_actualizacion'])


class PagoOrden(TimeStampedModel):
    """
    Asignación de un pago a una orden que tiene N contenedores.
    La distribución es virtual (no crea N filas): se calcula dividiendo
    monto_asignado / N en Contenedor.total_pagado().
    """
    pago = models.ForeignKey(Pago, on_delete=models.CASCADE, related_name='asignaciones_orden')
    orden = models.ForeignKey(Orden, on_delete=models.CASCADE, related_name='pagos_asignados')
    monto_asignado = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        verbose_name = 'Asignación a orden'
        verbose_name_plural = 'Asignaciones a orden'


class PagoAuditoria(TimeStampedModel):
    ACCIONES = [
        ('CREADO', 'Creado'),
        ('MODIFICADO', 'Modificado'),
        ('ELIMINADO', 'Eliminado'),
    ]
    pago_id = models.IntegerField(db_index=True)
    accion = models.CharField(max_length=15, choices=ACCIONES)
    usuario = models.CharField(max_length=150, blank=True)
    datos_anteriores = models.JSONField(default=dict, blank=True)
    datos_nuevos = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['-fecha_creacion']
        verbose_name = 'Auditoría de pago'
        verbose_name_plural = 'Auditorías de pagos'
