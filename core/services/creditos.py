from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from django.db import transaction
from core.models import Credito, MovimientoCredito


def usd_a_eur(monto_usd: Decimal, eur_usd: Decimal) -> Decimal:
    """Convierte USD a EUR usando la tasa expresada como 1 EUR = X USD."""
    try:
        rate = Decimal(str(eur_usd))
        amount = Decimal(str(monto_usd))
        if not rate.is_finite() or rate <= 0 or not amount.is_finite() or amount < 0:
            raise ValueError('La tasa y el monto deben ser válidos.')
        return (amount / rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError('La tasa EUR/USD o el monto no son válidos.') from exc


def usar_credito(credito: Credito, monto: Decimal, *, referencia: str = '', notas: str = '') -> MovimientoCredito:
    monto = Decimal(monto).quantize(Decimal('0.01'))
    if monto <= 0:
        raise ValueError('Monto inválido')
    if credito.monto_disponible() < monto:
        raise ValueError(
            f'Crédito insuficiente. Disponible: €{credito.monto_disponible()}, '
            f'solicitado: €{monto}'
        )
    with transaction.atomic():
        saldo_antes = Decimal(credito.monto_usado)
        credito.monto_usado = saldo_antes + monto
        credito.save(update_fields=['monto_usado', 'fecha_actualizacion'])
        return MovimientoCredito.objects.create(
            credito=credito, tipo='USO', monto=monto,
            saldo_antes=credito.monto_otorgado - saldo_antes,
            saldo_despues=credito.monto_disponible(),
            referencia=referencia, notas=notas or 'Uso de crédito para pago.'
        )


def reponer_credito(credito: Credito, monto: Decimal, *, referencia: str = '', notas: str = '') -> MovimientoCredito:
    """
    Repone el saldo a una línea de crédito (pago de la deuda).
    Disminuye el `monto_usado` y deja traza en el historial.
    """
    monto = Decimal(monto).quantize(Decimal('0.01'))
    if monto <= 0:
        raise ValueError('El monto a reponer debe ser mayor a cero.')
    
    if monto > credito.monto_usado:
        monto = credito.monto_usado  # No puede reponer más de lo que debe

    with transaction.atomic():
        saldo_antes = Decimal(credito.monto_usado)
        credito.monto_usado = saldo_antes - monto
        credito.save(update_fields=['monto_usado', 'fecha_actualizacion'])
        
        return MovimientoCredito.objects.create(
            credito=credito, 
            tipo='DEVOLUCION',
            monto=monto,
            saldo_antes=credito.monto_otorgado - saldo_antes,
            saldo_despues=credito.monto_disponible(),
            referencia=referencia or 'Reposición manual',
            notas=notas or 'Reposición de línea de crédito desde Caja.'
        )


# Alias para compatibilidad con versiones anteriores
def devolver_credito(credito: Credito, monto: Decimal, *, referencia: str = '', notas: str = '') -> MovimientoCredito:
    return reponer_credito(credito, monto, referencia=referencia, notas=notas)