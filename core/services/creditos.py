"""Servicio de créditos — uso y devolución."""
from decimal import Decimal, InvalidOperation

from django.db import transaction

from core.models import Credito, MovimientoCredito


def _normalizar_monto(monto: Decimal) -> Decimal:
    try:
        value = Decimal(str(monto))
        if not value.is_finite() or value <= 0:
            raise ValueError('Monto inválido.')
        rounded = value.quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError) as exc:
        raise ValueError('Monto inválido.') from exc
    if value != rounded:
        raise ValueError('El monto no puede tener fracciones menores a un centavo.')
    return rounded


def usar_credito(
    credito: Credito,
    monto: Decimal,
    *,
    referencia: str = '',
    notas: str = '',
) -> MovimientoCredito:
    amount = _normalizar_monto(monto)
    with transaction.atomic():
        locked_credit = Credito.objects.select_for_update().get(pk=credito.pk)
        disponible = locked_credit.monto_disponible()
        if disponible < amount:
            raise ValueError(
                f'Crédito insuficiente. Disponible: ${disponible}, solicitado: ${amount}'
            )
        saldo_antes = Decimal(locked_credit.monto_usado)
        locked_credit.monto_usado = saldo_antes + amount
        locked_credit.save(update_fields=['monto_usado', 'fecha_actualizacion'])
        credito.monto_usado = locked_credit.monto_usado
        return MovimientoCredito.objects.create(
            credito=locked_credit, tipo='USO', monto=amount,
            saldo_antes=locked_credit.monto_otorgado - saldo_antes,
            saldo_despues=locked_credit.monto_disponible(),
            referencia=referencia, notas=notas,
        )


def devolver_credito(
    credito: Credito,
    monto: Decimal,
    *,
    referencia: str = '',
    notas: str = '',
) -> MovimientoCredito:
    amount = _normalizar_monto(monto)
    with transaction.atomic():
        locked_credit = Credito.objects.select_for_update().get(pk=credito.pk)
        saldo_antes = Decimal(locked_credit.monto_usado)
        locked_credit.monto_usado = max(saldo_antes - amount, Decimal('0'))
        locked_credit.save(update_fields=['monto_usado', 'fecha_actualizacion'])
        credito.monto_usado = locked_credit.monto_usado
        return MovimientoCredito.objects.create(
            credito=locked_credit, tipo='DEVOLUCION', monto=amount,
            saldo_antes=locked_credit.monto_otorgado - saldo_antes,
            saldo_despues=locked_credit.monto_disponible(),
            referencia=referencia, notas=notas,
        )
