"""Contexto global del navbar (tasa, saldo caja, saldo crédito)."""
from decimal import Decimal

from core.models import CuentaEmpresa, Credito, PerfilUsuario, TasaCambio


def navbar_context(request):
    if not request.user.is_authenticated:
        return {}
    try:
        rol = request.user.perfil.rol
    except PerfilUsuario.DoesNotExist:
        rol = ''

    caja_total = sum(
        (c.saldo_actual() for c in CuentaEmpresa.objects.filter(activa=True)),
        Decimal('0'),
    )
    credito_total = Credito.obtener_linea_principal().monto_disponible()
    tasa = TasaCambio.actual()
    return {
        'caja_total': caja_total,
        'credito_total': credito_total,
        'tasa_actual': tasa,
        'user_rol': rol,
        'es_admin': rol == 'ADMIN',
        'es_operador': rol in ('ADMIN', 'OPERADOR'),
        'es_contador': rol in ('ADMIN', 'CONTADOR'),
        'es_logistica': rol in ('ADMIN', 'LOGISTICA', 'GESTOR_ADUANAL'),
        'es_gestor': rol in ('ADMIN', 'GESTOR_ADUANAL'),
        'puede_ver_usuarios': rol == 'ADMIN',
        'puede_crear_contenedor': rol in ('ADMIN', 'OPERADOR'),
        'puede_importar_excel': rol in ('ADMIN', 'OPERADOR'),
        'puede_registrar_pago': rol in ('ADMIN', 'OPERADOR', 'CONTADOR'),
        'puede_gestionar_caja': rol in ('ADMIN', 'OPERADOR', 'CONTADOR'),
        'puede_gestionar_logistica': rol in (
            'ADMIN', 'LOGISTICA', 'GESTOR_ADUANAL', 'OPERADOR',
        ),
    }
