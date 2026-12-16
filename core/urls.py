"""URLs de la app core."""
from django.urls import path

from core import views
from core.views import creditos as cred_views
from core.views import excel_import, exports_views, finanzas, incidencias
from core.views import logistica, manifiestos, ordenes, usuarios, webhooks
from core.views.contenedores import eliminar_contenedores
from core.views.fichas_costo import (
    control_onat_editar, ficha_costo_editar, precio_contenedor_editar,
    precios_contenedores,
)

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('usuarios/', usuarios.usuarios_list, name='usuarios_list'),
    path('usuarios/crear/', usuarios.usuario_crear, name='usuario_crear'),
    path('usuarios/<int:pk>/editar/', usuarios.usuario_editar, name='usuario_editar'),
    path('usuarios/<int:pk>/toggle/', usuarios.usuario_toggle_activo, name='usuario_toggle_activo'),
    path('', views.dashboard, name='dashboard'),
    path('contenedores/', views.lista_contenedores, name='contenedores_lista'),
    path('contenedores/nuevo/', views.nuevo_contenedor, name='contenedor_nuevo'),
    path('contenedores/eliminar/', eliminar_contenedores, name='contenedores_eliminar'),
    path('contenedores/<int:pk>/', views.detalle_contenedor, name='contenedor_detalle'),
    path('contenedores/<int:pk>/editar/', views.editar_contenedor, name='contenedor_editar'),
    path('contenedores/precios/', precios_contenedores, name='precios_contenedores'),
    path(
        'contenedores/precios/<int:pk>/',
        precio_contenedor_editar,
        name='precio_contenedor_editar',
    ),
    path('contenedores/<int:pk>/onat/', control_onat_editar, name='control_onat_editar'),
    path('contenedores/<int:pk>/ficha-costo/', ficha_costo_editar, name='ficha_costo_editar'),
    path('contenedores/<int:pk>/archivar/', views.archivar_contenedor, name='contenedor_archivar'),
    path('contenedores/<int:pk>/reactivar/', views.reactivar_contenedor, name='contenedor_reactivar'),
    path(
        'contenedores/<int:pk>/sync-tracking/',
        views.sincronizar_tracking_contenedor,
        name='contenedor_sync_tracking',
    ),
    path('ordenes/', ordenes.ordenes_list, name='ordenes_list'),
    path('ordenes/nueva/', ordenes.orden_crear, name='orden_crear'),
    path('ordenes/<int:pk>/', ordenes.orden_detalle, name='orden_detalle'),
    path('pagos/', views.lista_pagos_pendientes, name='pagos_pendientes'),
    path('pagos/nuevo/', views.nuevo_pago, name='pago_nuevo'),
    path('pagos/catalogo/', views.pago_catalogo_partial, name='pago_catalogo_partial'),
    path('logistica/', logistica.inbox_logistica, name='logistica_inbox'),
    path(
        'logistica/<int:pk>/edit-full/',
        logistica.logistica_edit_full,
        name='logistica_edit_full',
    ),
    path('manifiestos/', manifiestos.manifiestos_list, name='manifiestos_list'),
    path('manifiestos/<int:pk>/registrar/', manifiestos.registrar_manifiesto, name='manifiesto_registrar'),
    path('incidencias/', incidencias.incidencias_list, name='incidencias_list'),
    path('incidencias/<int:pk>/resolver/', incidencias.resolver_incidencia, name='incidencia_resolver'),
    path('contenedores/<int:pk>/detener/', incidencias.detener_contenedor, name='incidencia_detener'),
    path('caja/', views.caja_list, name='caja_lista'),
    path('caja/movimientos/crear/', views.caja_movimiento_crear, name='caja_movimiento_crear'),
    path('caja/cierre/', views.cierre_caja, name='caja_cierres'),
    path('creditos/', cred_views.creditos_list, name='creditos_list'),
    path('creditos/crear/', cred_views.credito_crear, name='credito_crear'),
    path('creditos/<int:pk>/', cred_views.credito_detalle, name='credito_detalle'),
    path('finanzas/', finanzas.resumen, name='finanzas_resumen'),
    path('importar-excel/', excel_import.importar_excel_view, name='excel_importar'),
    path('export/contenedores.xlsx', exports_views.export_contenedores_excel, name='export_contenedores'),
    path('export/pagos.xlsx', exports_views.export_pagos_excel, name='export_pagos'),
    path('export/pago/<int:pk>.pdf', exports_views.export_pago_pdf, name='export_pago_pdf'),
    path('export/finanzas.pdf', exports_views.export_reporte_financiero_pdf, name='export_finanzas_pdf'),
    path(
        'export/facturas-bulk/',
        exports_views.exportar_facturas_bulk,
        name='export_facturas_bulk',
    ),
    path('api/search/', views.command_palette_search, name='api_search'),
    path('api/notificaciones/', views.notificaciones, name='api_notificaciones'),
    path('api/logistica/<int:pk>/autosave/', views.logistica_autosave, name='api_logistica_autosave'),
    path('webhooks/tracking/', webhooks.tracking_webhook, name='tracking_webhook'),
]