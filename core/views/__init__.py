# Re-exporta las vistas por conveniencia
from .auth import login_view, logout_view
from .dashboard import dashboard
from .contenedores import (
    lista_contenedores, detalle_contenedor,
    nuevo_contenedor, editar_contenedor,
    archivar_contenedor, reactivar_contenedor,
    sincronizar_tracking_contenedor,
)
from .pagos import lista_pagos_pendientes, nuevo_pago, pago_catalogo_partial
from .caja import caja_list, caja_movimiento_crear, cierre_caja
from .api import (
    command_palette_search, notificaciones, logistica_autosave,
)
from . import usuarios

__all__ = [
    'login_view', 'logout_view',
    'dashboard',
    'lista_contenedores', 'detalle_contenedor',
    'nuevo_contenedor', 'editar_contenedor',
    'archivar_contenedor', 'reactivar_contenedor',
    'sincronizar_tracking_contenedor',
    'lista_pagos_pendientes', 'nuevo_pago', 'pago_catalogo_partial',
    'caja_list', 'caja_movimiento_crear', 'cierre_caja',
    'command_palette_search', 'notificaciones', 'logistica_autosave',
    'usuarios',
]
