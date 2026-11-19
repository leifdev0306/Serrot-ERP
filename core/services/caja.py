"""Servicio de caja — movimientos automáticos."""
from decimal import Decimal

from django.db import transaction

from core.models import CuentaEmpresa, MovimientoCaja, Pago


def registrar_movimiento_pago(pago: Pago, cuenta: CuentaEmpresa | None = None) -> MovimientoCaja | None:
    """
    Sincroniza la caja para un Pago.
    - PAGADO no-crédito no-saldo-favor no-histórico → crea/actualiza EGRESO
    - PENDIENTE, crédito o histórico → no-op
    """
    if (
        pago.estado != 'PAGADO'
        or pago.metodo in ('CREDITO', 'SALDO_FAVOR')
        or pago.es_historico
    ):
        # Asegurar que NO exista movimiento previo
        MovimientoCaja.objects.filter(pago=pago).delete()
        return None

    if cuenta is None:
        cuenta = CuentaEmpresa.objects.filter(activa=True).order_by('id').first()
    if cuenta is None:
        return None

    with transaction.atomic():
        mov, _ = MovimientoCaja.objects.update_or_create(
            pago=pago,
            defaults={
                'cuenta': cuenta,
                'tipo': 'EGRESO',
                'monto': pago.monto_usd,
                'concepto': f'Pago {pago.tipo} · {pago.numero_referencia or "s/n"}',
                'fecha': pago.fecha_pago,
                'creado_por': pago.creado_por,
            },
        )
    return mov


def eliminar_movimiento_pago(pago_id: int) -> None:
    """Elimina el movimiento asociado a un pago (llamado desde pre_delete)."""
    MovimientoCaja.objects.filter(pago_id=pago_id).delete()


def calcular_saldo_global() -> Decimal:
    return sum((c.saldo_actual() for c in CuentaEmpresa.objects.filter(activa=True)), Decimal('0'))
