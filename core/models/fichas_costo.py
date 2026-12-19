"""Cost sheets for container import methods."""
from decimal import Decimal, ROUND_HALF_UP

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


def _r(value):
    return Decimal(value or 0).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


class ParametroFiscal(models.Model):
    CLAVES = [
        ('TASA_ISV', 'Tasa ISV (%)'),
        ('FODINFA', 'FODINFA (%)'),
        ('TASA_SERVICIOS_ADUANEROS', 'Tasa servicios aduaneros'),
        ('THC_20', 'THC 20 pies'),
        ('THC_40', 'THC 40 pies'),
        ('TARIFA_ALMACENAJE_DIARIA', 'Almacenaje diario'),
        ('TASA_CAMBIO_CUP_USD', 'Tasa de cambio CUP/USD'),
    ]
    clave = models.CharField(max_length=50, choices=CLAVES)
    valor = models.DecimalField(max_digits=14, decimal_places=4)
    moneda = models.CharField(
        max_length=3, choices=[('USD', 'USD'), ('CUP', 'CUP')], default='USD',
    )
    descripcion = models.CharField(max_length=255, blank=True)
    vigente_desde = models.DateField(default=timezone.localdate)
    vigente_hasta = models.DateField(null=True, blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ['-vigente_desde', 'clave']
        indexes = [models.Index(fields=['clave', 'activo', 'vigente_desde'])]
        verbose_name = 'Parámetro fiscal'
        verbose_name_plural = 'Parámetros fiscales'

    def __str__(self):
        return f'{self.get_clave_display()} = {self.valor} {self.moneda}'

    @classmethod
    def valor_vigente(cls, clave, fecha=None):
        fecha = fecha or timezone.localdate()
        return cls.objects.filter(
            clave=clave,
            activo=True,
            vigente_desde__lte=fecha,
        ).filter(
            models.Q(vigente_hasta__isnull=True)
            | models.Q(vigente_hasta__gte=fecha)
        ).order_by('-vigente_desde').values_list('valor', flat=True).first() or Decimal('0')


class ControlFiscalONAT(models.Model):
    contenedor = models.OneToOneField(
        'core.Contenedor', on_delete=models.CASCADE, related_name='control_onat',
    )
    registro_onat_vigente = models.BooleanField(default=False)
    certificado_no_adeudo_vigente = models.BooleanField(default=False)
    fecha_emision_certificado = models.DateField(null=True, blank=True)
    fecha_vencimiento_certificado = models.DateField(null=True, blank=True)
    observaciones = models.TextField(blank=True)
    actualizado_por = models.CharField(max_length=150, blank=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Control fiscal ONAT'
        verbose_name_plural = 'Controles fiscales ONAT'

    def __str__(self):
        return f'ONAT · {self.contenedor.numero_contenedor}'

    @property
    def cumple_requisitos(self):
        if not (self.registro_onat_vigente and self.certificado_no_adeudo_vigente):
            return False
        return not (
            self.fecha_vencimiento_certificado
            and self.fecha_vencimiento_certificado < timezone.localdate()
        )

    @property
    def motivo_bloqueo(self):
        if not self.registro_onat_vigente:
            return 'Registro ONAT no vigente.'
        if not self.certificado_no_adeudo_vigente:
            return 'Certificado de no adeudo no vigente.'
        if (
            self.fecha_vencimiento_certificado
            and self.fecha_vencimiento_certificado < timezone.localdate()
        ):
            return 'Certificado de no adeudo vencido.'
        return ''


class FichaCosto(models.Model):
    METODOS = [
        ('AGENCIA_ESTATAL', 'Agencia Estatal'),
        ('MIPYME_DIRECTA', 'MIPYME Directa'),
    ]
    contenedor = models.OneToOneField(
        'core.Contenedor', on_delete=models.CASCADE, related_name='ficha_costo',
    )
    actor_economico = models.CharField(
        max_length=20,
        choices=[('ESTATAL', 'Estatal'), ('MIPYME', 'MIPYME'), ('PRIVADO', 'Privado')],
        default='MIPYME',
    )
    puerto_entrada = models.CharField(
        max_length=20,
        choices=[('MARIEL', 'Mariel'), ('HABANA', 'La Habana'), ('SANTIAGO', 'Santiago')],
        default='MARIEL',
    )
    tasa_cambio_cup_usd = models.DecimalField(
        max_digits=12, decimal_places=4, default=Decimal('1'),
    )
    valor_fob_usd = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    # Segunda factura: importe facturado por la importadora. El arancel se calcula
    # sobre la factura en USD, no sobre el CIF ni sobre la factura del contenedor.
    factura_importadora_usd = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0'),
        verbose_name='Factura de la importadora (USD)',
        help_text='Base sobre la que se calcula el arancel aduanero.',
    )
    factura_importadora_eur = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0'),
        verbose_name='Factura de la importadora (EUR)',
    )
    flete_internacional_usd = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    seguro_internacional_usd = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    porcentaje_arancel = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('0'),
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))],
    )
    tasa_isv = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('15'),
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))],
    )
    tasa_servicios_aduaneros_usd = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    gastos_portuarios_thc_usd = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    dias_almacenaje = models.PositiveIntegerField(default=0)
    tarifa_almacenaje_diaria_usd = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    transporte_interno_usd = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    otros_gastos_operativos_usd = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    observaciones = models.TextField(blank=True)
    editado_manualmente = models.BooleanField(default=False)
    creado_por = models.CharField(max_length=150, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    @property
    def valor_cif_usd(self):
        return _r(
            self.valor_fob_usd
            + self.flete_internacional_usd
            + self.seguro_internacional_usd
        )

    @property
    def arancel_usd(self):
        return _r(
            self.factura_importadora_usd
            * self.porcentaje_arancel / Decimal('100')
        )

    @property
    def base_impuesto_ventas_usd(self):
        return _r(self.valor_cif_usd + self.arancel_usd)

    @property
    def impuesto_ventas_isv_usd(self):
        return _r(self.base_impuesto_ventas_usd * self.tasa_isv / Decimal('100'))

    @property
    def total_tributos_aduaneros_usd(self):
        return _r(
            self.arancel_usd
            + self.impuesto_ventas_isv_usd
            + self.tasa_servicios_aduaneros_usd
        )

    @property
    def costo_total_almacenaje_usd(self):
        return _r(Decimal(self.dias_almacenaje) * self.tarifa_almacenaje_diaria_usd)

    # Método Agencia Estatal
    agencia_importadora = models.CharField(max_length=150, blank=True, default='')
    numero_resolucion_agencia = models.CharField(max_length=100, blank=True, default='')
    comision_agencia_estatal_usd = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    moneda_original_comision = models.CharField(
        max_length=3, choices=[('USD', 'USD'), ('CUP', 'CUP')], default='USD',
    )

    # Método MIPYME Directa
    numero_facultad_mincex = models.CharField(max_length=100, blank=True, default='')
    fecha_vigencia_facultad = models.DateField(null=True, blank=True)
    costo_obtencion_facultad_usd = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    honorarios_agente_aduanal_usd = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    costos_onat_usd = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0'),
        verbose_name='Costos ONAT (USD)',
        help_text='Costos ONAT asociados a la importación MIPYME.',
    )
    moneda_original_honorarios = models.CharField(
        max_length=3, choices=[('USD', 'USD'), ('CUP', 'CUP')], default='USD',
    )

    class Meta:
        verbose_name = 'Ficha de costo'
        verbose_name_plural = 'Fichas de costo'

    def __str__(self):
        num = self.contenedor.numero_contenedor if self.contenedor_id else 's/n'
        return f'Ficha · {num} · {self.metodo_display}'

    @property
    def metodo(self):
        return self.contenedor.metodo_importacion if self.contenedor_id else None

    @property
    def metodo_display(self):
        return dict(self.METODOS).get(self.metodo, self.metodo or '—')

    @property
    def es_agencia_estatal(self):
        return self.metodo == 'AGENCIA_ESTATAL'

    @property
    def es_mipyme_directa(self):
        return self.metodo == 'MIPYME_DIRECTA'

    @property
    def costos_operativos_base_usd(self):
        return _r(
            self.gastos_portuarios_thc_usd
            + self.costo_total_almacenaje_usd
            + self.transporte_interno_usd
            + self.otros_gastos_operativos_usd
        )

    @property
    def costos_metodo_especificos_usd(self):
        if self.es_agencia_estatal:
            return _r(self.comision_agencia_estatal_usd)
        if self.es_mipyme_directa:
            return _r(
                self.costo_obtencion_facultad_usd
                + self.honorarios_agente_aduanal_usd
                + self.costos_onat_usd
            )
        return Decimal('0.00')

    @property
    def total_costos_operativos_usd(self):
        return _r(
            self.costos_operativos_base_usd + self.costos_metodo_especificos_usd
        )

    @property
    def costo_total_sin_arancel_usd(self):
        return _r(
            self.valor_cif_usd
            + self.impuesto_ventas_isv_usd
            + self.tasa_servicios_aduaneros_usd
            + self.total_costos_operativos_usd
        )

    @property
    def costo_total_nacionalizacion_usd(self):
        return _r(self.costo_total_sin_arancel_usd + self.arancel_usd)

    @property
    def ficha_completa(self):
        if self.es_agencia_estatal:
            return bool(self.agencia_importadora)
        if self.es_mipyme_directa:
            return bool(self.numero_facultad_mincex)
        return False

    @property
    def facultad_vigente(self):
        return not self.fecha_vigencia_facultad or self.fecha_vigencia_facultad >= timezone.localdate()
