"""Contenedor + PrecioHistorial + Incidencia."""
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from ._base import TimeStampedModel, SoftDeleteModel
from .proveedores import Naviera
from .productos import Producto
from .ordenes import Orden
from .clientes import Cliente


class Contenedor(SoftDeleteModel):
    ESTADOS = settings.ESTADOS_CONTENEDOR

    # Identificación
    numero_contenedor = models.CharField(max_length=50, unique=True, db_index=True)
    orden = models.ForeignKey(Orden, on_delete=models.PROTECT, related_name='contenedores')
    proveedor = models.ForeignKey('Proveedor', on_delete=models.PROTECT)
    naviera = models.ForeignKey(
        Naviera, on_delete=models.SET_NULL, null=True, blank=True,
        help_text='Puede ser nulo si el proveedor no usa naviera.',
    )
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT)

    # Datos logísticos
    bl = models.CharField(max_length=60, blank=True)
    swb = models.CharField(max_length=60, blank=True)
    precinto = models.CharField(max_length=60, blank=True)
    numero_manifiesto = models.CharField(max_length=60, blank=True)
    barco = models.CharField(max_length=100, blank=True, verbose_name='Buque')
    ship_period = models.CharField(max_length=50, blank=True, verbose_name='Periodo de embarque')
    ets = models.DateField(null=True, blank=True, verbose_name='ETS')
    consignatario = models.CharField(max_length=200, blank=True)
    notify = models.CharField(max_length=200, blank=True, verbose_name='Notify party')
    responsable = models.CharField(max_length=10, blank=True)
    estado_documental = models.CharField(max_length=50, blank=True)
    telex_release = models.CharField(max_length=20, blank=True)
    courier_number = models.CharField(max_length=100, blank=True)
    documentos_completos = models.BooleanField(
        default=False, db_index=True, help_text='¿Están todos los documentos?',
    )
    documentos_faltantes_nota = models.TextField(
        blank=True, help_text='Especificar qué documento falta',
    )

    # Datos de la foto del Excel
    formato_cajas = models.CharField(max_length=100, blank=True)
    cantidad_cajas = models.IntegerField(null=True, blank=True)
    peso = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    fact_act = models.CharField(max_length=50, blank=True)
    deposito_a_pagar = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    pagado_excel = models.DecimalField(
        max_digits=14, decimal_places=2, default=0,
        help_text='Valor pagado histórico de la foto',
    )
    pago_liquidar = models.DecimalField(
        max_digits=14, decimal_places=2, default=0,
        verbose_name='Pago para liquidar saldo (ya pagado)',
        help_text='Importe que ya fue pagado para liquidar el saldo.',
    )
    pendiente_arribo = models.DecimalField(
        max_digits=14, decimal_places=2, default=0,
        verbose_name='Pendiente de arribo',
        help_text='Importe que todavía falta pagar.',
    )
    editado_manualmente = models.BooleanField(
        default=False,
        help_text='Si es True, el Excel no sobrescribirá este contenedor',
    )

    # Fechas
    fecha_zarpe = models.DateField(null=True, blank=True)
    eta_actual = models.DateField(null=True, blank=True, db_index=True)

    # Valores (todo en USD salvo indicado)
    valor_factura_usd = models.DecimalField(max_digits=14, decimal_places=2)
    valor_factura_eur = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    precio_venta_eur = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    tasa_cambio_cierre = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    flete_usd = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    seguro_usd = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    gastos_extra_usd = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    METODOS_IMPORTACION = [
        ('AGENCIA_ESTATAL', 'Agencia Estatal'),
        ('MIPYME_DIRECTA', 'MIPYME Directa'),
    ]
    metodo_importacion = models.CharField(
        max_length=20, choices=METODOS_IMPORTACION, default='AGENCIA_ESTATAL',
    )
    porcentaje_arancel = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('6.00'),
        help_text='Arancel aduanero. Se aplica al valor de factura si está nacionalizado.',
    )

    # Comercialización
    cliente_final = models.ForeignKey(
        Cliente, on_delete=models.SET_NULL, null=True, blank=True, related_name='contenedores'
    )
    precio_venta_usd = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        help_text='Precio al que se vendió el contenedor al cliente final.',
    )
    destino = models.CharField(max_length=150, blank=True)

    # Estado
    estado = models.CharField(max_length=20, choices=ESTADOS, default='TRANSITO', db_index=True)
    estado_al_momento = models.CharField(
        max_length=20, blank=True,
        help_text='Estado guardado al momento de pasar a DETENIDO.',
    )

    # Flags
    pago_completo = models.BooleanField(default=False, db_index=True)

    # Tracking
    tracking_raw = models.JSONField(default=dict, blank=True)
    tracking_actualizado = models.DateTimeField(null=True, blank=True)

    # Excel original (para reimportación segura)
    datos_excel = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['-id']
        indexes = [
            models.Index(fields=['estado', 'archivado']),
            models.Index(fields=['fecha_vencimiento_saldo'] if False else ['eta_actual']),
        ]
        verbose_name = 'Contenedor'
        verbose_name_plural = 'Contenedores'

    def __str__(self):
        return f'{self.numero_contenedor} · {self.numero_orden_completa}'

    @property
    def numero_orden_completa(self):
        return (self.datos_excel or {}).get('orden_full') or self.orden.numero

    def save(self, *args, **kwargs):
        # El método de importación (AGENCIA_ESTATAL/MIPYME_DIRECTA) no es
        # el estado aduanero. No se debe comparar con NACIONALIZADO aquí.
        return super().save(*args, **kwargs)

    # ------------------------------------------------------------------
    # Cálculos de negocio (siempre en Decimal)
    # ------------------------------------------------------------------
    def total_pagado(self) -> Decimal:
        """
        Suma de pagos PAGADOS directos + porción proporcional de PagoOrden
        de órdenes con N contenedores.
        """
        from .pagos import Pago, PagoOrden

        directo = self.pagos.filter(estado='PAGADO').aggregate(
            t=models.Sum('monto_usd')
        )['t'] or Decimal('0')

        # Distribución proporcional de pagos por orden
        n = self.orden.contenedores.filter(archivado=False).count()
        if n == 0:
            return Decimal(directo)
        orden_total = PagoOrden.objects.filter(
            pago__estado='PAGADO', orden=self.orden
        ).aggregate(t=models.Sum('monto_asignado'))['t'] or Decimal('0')
        proporcional = (Decimal(orden_total) / Decimal(n)).quantize(Decimal('0.01'))

        return Decimal(directo) + proporcional

    def saldo_pendiente(self) -> Decimal:
        return max(self.valor_factura_usd - self.total_pagado(), Decimal('0'))

    @property
    def costo_arancel(self) -> Decimal:
        ficha = self.ficha_costo_obj
        if ficha is not None:
            return ficha.arancel_usd
        base_importadora = Decimal(
            (self.datos_excel or {}).get('factura_importadora_usd') or '0'
        )
        return (
            base_importadora * self.porcentaje_arancel / Decimal('100')
        ).quantize(Decimal('0.01'))

    def calcular_costo_total_sin_arancel(self) -> Decimal:
        ficha = self.ficha_costo_obj
        if ficha is not None:
            return ficha.costo_total_sin_arancel_usd
        return (
            self.valor_factura_usd + self.flete_usd + self.seguro_usd
            + self.gastos_extra_usd
        ).quantize(Decimal('0.01'))

    def calcular_costo_total(self) -> Decimal:
        ficha = self.ficha_costo_obj
        if ficha is not None:
            return ficha.costo_total_nacionalizacion_usd
        return (
            self.calcular_costo_total_sin_arancel() + self.costo_arancel
        ).quantize(Decimal('0.01'))

    def calcular_margen(self) -> Decimal:
        if not self.precio_venta_usd:
            return Decimal('0')
        return self.precio_venta_usd - self.calcular_costo_total()

    @property
    def ficha_costo_obj(self):
        return getattr(self, 'ficha_costo', None)

    @property
    def tiene_ficha_costo(self):
        return self.ficha_costo_obj is not None

    def tiene_incidencia_activa(self) -> bool:
        return self.incidencias.filter(resuelta=False).exists()

    # ------------------------------------------------------------------
    # Transiciones de estado (máquina de estados)
    # ------------------------------------------------------------------
    TRANSICIONES = {
        'TRANSITO': ['ARRIBADO'],
        'ARRIBADO': ['MANIFESTADO'],
        'MANIFESTADO': ['NACIONALIZADO'],
        'NACIONALIZADO': ['CERRADO'],
        'CERRADO': [],
    }

    def puede_transicionar_a(self, nuevo_estado: str) -> bool:
        if nuevo_estado == 'DETENIDO':
            return self.estado != 'DETENIDO'
        if self.estado == 'DETENIDO':
            return nuevo_estado == self.estado_al_momento
        return nuevo_estado in self.TRANSICIONES.get(self.estado, [])

    def transicionar_a(self, nuevo_estado: str, usuario: str = ''):
        if not self.puede_transicionar_a(nuevo_estado):
            raise ValueError(
                f'Transición no permitida: {self.estado} → {nuevo_estado}'
            )
        if nuevo_estado == 'CERRADO' and self.precio_venta_eur is not None:
            from .tasas import TasaCambio

            tasa = TasaCambio.actual()
            if not tasa or tasa.eur_usd <= 0:
                raise ValueError(
                    'No se puede cerrar el contenedor con precio de venta en EUR '
                    'sin una tasa EUR/USD válida.'
                )
            self.tasa_cambio_cierre = tasa.eur_usd
            self.precio_venta_usd = (
                self.precio_venta_eur * tasa.eur_usd
            ).quantize(Decimal('0.01'))
            self.save(update_fields=[
                'precio_venta_usd', 'tasa_cambio_cierre', 'fecha_actualizacion',
            ])
        if nuevo_estado == 'DETENIDO':
            self.estado_al_momento = self.estado
        elif self.estado == 'DETENIDO':
            self.estado_al_momento = ''
        self.estado = nuevo_estado
        self.save(update_fields=[
            'estado', 'estado_al_momento', 'fecha_actualizacion',
        ])

    def fecha_vencimiento_saldo(self):
        """ETA - N días (configurable)."""
        if not self.eta_actual:
            return None
        return self.eta_actual - timedelta(days=settings.DIAS_ANTES_ETA_VENCIMIENTO)


class PrecioHistorial(TimeStampedModel):
    """Auditoría de cambios de precio_venta_usd."""
    contenedor = models.ForeignKey(Contenedor, on_delete=models.CASCADE, related_name='precios_historial')
    precio_anterior = models.DecimalField(max_digits=14, decimal_places=2, null=True)
    precio_nuevo = models.DecimalField(max_digits=14, decimal_places=2, null=True)
    usuario = models.CharField(max_length=150, blank=True)
    motivo = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['-fecha_creacion']


class Incidencia(TimeStampedModel):
    contenedor = models.ForeignKey(Contenedor, on_delete=models.CASCADE, related_name='incidencias')
    descripcion = models.TextField()
    resuelta = models.BooleanField(default=False, db_index=True)
    fecha_resolucion = models.DateTimeField(null=True, blank=True)
    resuelta_por = models.CharField(max_length=150, blank=True)
    notas_resolucion = models.TextField(blank=True)

    class Meta:
        ordering = ['-fecha_creacion']
