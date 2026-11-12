"""Contexto global del navbar (tasa, saldo caja, saldo crédito)."""
from decimal import Decimal

from core.models import CuentaEmpresa, Credito, TasaCambio


def navbar_context(request):
    if not request.user.is_authenticated:
        return {}
    try:
        caja_total = sum(
            (c.saldo_actual() for c in CuentaEmpresa.objects.filter(activa=True)),
            Decimal('0'),
        )
        credito_total = sum(
            (c.monto_disponible() for c in Credito.objects.filter(activo=True)),
            Decimal('0'),
        )
        tasa = TasaCambio.actual()
        return {
            'caja_total': caja_total,
            'credito_total': credito_total,
            'tasa_actual': tasa,
            'user_rol': getattr(getattr(request.user, 'perfil', None), 'rol', ''),
        }
    except Exception:
        return {}
