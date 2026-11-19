"""Admin — útil para operaciones y debugging."""
from django.contrib import admin

from core.models import (
    Cliente, Contenedor, Credito, CuentaEmpresa, Incidencia, MovimientoCaja,
    MovimientoCredito, Naviera, Orden, Pago, PagoAuditoria, PagoOrden,
    PerfilUsuario, PrecioHistorial, Producto, Proveedor, SaldoAFavor, TasaCambio,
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
                'fecha_zarpe', 'eta_actual', 'cliente_final', 'destino',
            ),
        }),
        ('Valores', {
            'fields': (
                'valor_factura_usd', 'valor_factura_eur', 'flete_usd',
                'seguro_usd', 'gastos_extra_usd', 'precio_venta_usd',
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
    Credito, MovimientoCredito, PagoOrden, PrecioHistorial, Incidencia,
    CuentaEmpresa, MovimientoCaja, PerfilUsuario,
])
