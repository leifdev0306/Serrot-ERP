"""Admin — útil para operaciones y debugging."""
from django.contrib import admin

from core.models import (
    Cliente, Contenedor, Credito, CuentaEmpresa, Incidencia, MovimientoCaja,
    MovimientoCredito, Naviera, Orden, Pago, PagoAuditoria, PagoOrden,
    PerfilUsuario, PrecioHistorial, Producto, Proveedor, SaldoAFavor, TasaCambio,
    ControlFiscalONAT, FichaCosto, ParametroFiscal,
)


@admin.register(Proveedor)
class ProveedorAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'pais', 'requiere_naviera', 'activo')
    list_filter = ('pais', 'activo', 'requiere_naviera')
    search_fields = ('nombre',)


@admin.register(Contenedor)
class ContenedorAdmin(admin.ModelAdmin):
    list_display = (
        'numero_contenedor', 'orden', 'proveedor', 'estado',
        'valor_factura_usd', 'pago_completo', 'eta_actual',
        'tracking_actualizado', 'archivado',
    )
    list_filter = ('estado', 'archivado', 'pago_completo', 'naviera')
    search_fields = ('numero_contenedor', 'bl', 'swb')
    readonly_fields = (
        'fecha_creacion', 'fecha_actualizacion', 'tracking_raw',
        'tracking_actualizado', 'datos_excel',
    )
    fieldsets = (
        ('Identificación', {
            'fields': ('numero_contenedor', 'orden', 'proveedor', 'naviera', 'producto'),
        }),
        ('Logística', {
            'fields': (
                'bl', 'swb', 'precinto', 'numero_manifiesto',
                'barco', 'ship_period', 'ets', 'consignatario', 'notify',
                'responsable', 'estado_documental', 'telex_release', 'courier_number',
                'fecha_zarpe', 'eta_actual', 'cliente_final', 'destino',
            ),
        }),
        ('Valores', {
            'fields': (
                'valor_factura_usd', 'valor_factura_eur', 'precio_venta_eur',
                'tasa_cambio_cierre', 'flete_usd', 'seguro_usd', 'gastos_extra_usd',
                'metodo_importacion', 'porcentaje_arancel', 'precio_venta_usd',
            ),
        }),
        ('Estado', {
            'fields': (
                'estado', 'estado_al_momento', 'pago_completo',
                'archivado', 'fecha_archivado',
            ),
        }),
        ('Tracking (solo lectura)', {
            'fields': ('tracking_actualizado', 'tracking_raw'),
            'classes': ('collapse',),
        }),
        ('Auditoría', {
            'fields': ('fecha_creacion', 'fecha_actualizacion', 'datos_excel'),
            'classes': ('collapse',),
        }),
    )

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        try:
            es_admin = request.user.perfil.rol == 'ADMIN'
        except AttributeError:
            es_admin = False
        if not es_admin:
            readonly.extend(('precio_venta_usd', 'precio_venta_eur', 'tasa_cambio_cierre'))
        return readonly


@admin.register(Pago)
class PagoAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'contenedor', 'tipo', 'estado', 'monto_usd',
        'metodo', 'fecha_pago', 'fecha_vencimiento',
    )
    list_filter = ('estado', 'tipo', 'metodo')
    search_fields = ('numero_referencia', 'contenedor__numero_contenedor')


@admin.register(PagoAuditoria)
class PagoAuditoriaAdmin(admin.ModelAdmin):
    list_display = ('pago_id', 'accion', 'usuario', 'fecha_creacion')
    list_filter = ('accion',)


@admin.register(SaldoAFavor)
class SaldoAFavorAdmin(admin.ModelAdmin):
    list_display = ('tipo', 'monto', 'proveedor', 'pago_origen', 'creado_por', 'fecha_creacion')
    list_filter = ('tipo', 'proveedor')
    search_fields = ('notas', 'creado_por', 'pago_origen__contenedor__numero_contenedor')
    readonly_fields = (
        'tipo', 'monto', 'proveedor', 'pago_origen', 'notas',
        'creado_por', 'fecha_creacion', 'fecha_actualizacion',
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register([
    Naviera, Producto, Cliente, Orden, TasaCambio,
    MovimientoCredito, PagoOrden, PrecioHistorial, Incidencia,
    CuentaEmpresa, MovimientoCaja, PerfilUsuario,
])


_FICHA_COMPUTED = (
    'valor_cif_usd', 'arancel_usd', 'base_impuesto_ventas_usd',
    'impuesto_ventas_isv_usd', 'total_tributos_aduaneros_usd',
    'costo_total_almacenaje_usd', 'costos_operativos_base_usd',
    'costos_metodo_especificos_usd', 'total_costos_operativos_usd',
    'costo_total_nacionalizacion_usd', 'ficha_completa', 'metodo_display',
)


@admin.register(FichaCosto)
class FichaCostoAdmin(admin.ModelAdmin):
    list_display = (
        'contenedor', 'metodo_display', 'valor_cif_usd',
        'arancel_usd', 'impuesto_ventas_isv_usd',
        'costo_total_nacionalizacion_usd', 'ficha_completa',
    )
    readonly_fields = _FICHA_COMPUTED + ('fecha_creacion', 'fecha_actualizacion')
    list_filter = ('actor_economico', 'puerto_entrada')
    search_fields = (
        'contenedor__numero_contenedor', 'agencia_importadora',
        'numero_facultad_mincex',
    )


@admin.register(ControlFiscalONAT)
class ControlFiscalONATAdmin(admin.ModelAdmin):
    list_display = (
        'contenedor', 'registro_onat_vigente',
        'certificado_no_adeudo_vigente', 'cumple_requisitos',
    )
    readonly_fields = ('cumple_requisitos', 'motivo_bloqueo', 'fecha_actualizacion')


@admin.register(ParametroFiscal)
class ParametroFiscalAdmin(admin.ModelAdmin):
    list_display = ('clave', 'valor', 'moneda', 'vigente_desde', 'vigente_hasta', 'activo')
    list_filter = ('clave', 'activo', 'moneda')
    ordering = ('-vigente_desde', 'clave')


@admin.register(Credito)
class CreditoAdmin(admin.ModelAdmin):
    list_display = ('es_principal', 'monto_otorgado', 'monto_usado', 'activo', 'fecha_apertura')
    readonly_fields = (
        'proveedor', 'es_principal', 'monto_otorgado', 'monto_usado',
        'fecha_apertura', 'fecha_vencimiento', 'activo', 'notas',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
