"""Servicios transaccionales para aplicar pagos a contenedores y órdenes."""
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from core.models import Contenedor, Orden, Pago, PagoOrden, TasaCambio


CENT = Decimal('0.01')


def _normalizar_monto(monto: Decimal) -> Decimal:
    try:
        value = Decimal(str(monto))
        if not value.is_finite() or value <= 0:
            raise ValueError('El monto debe ser un valor positivo.')
        rounded = value.quantize(CENT)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError('El monto debe ser un valor decimal válido.') from exc
    if value != rounded:
        raise ValueError('El monto no puede tener fracciones menores a un centavo.')
    return rounded


def _pendiente_por_tipo(contenedor: Contenedor, tipo: str) -> Decimal:
    total = contenedor.pagos.filter(
        tipo=tipo,
        estado='PENDIENTE',
    ).aggregate(total=Sum('monto_usd'))['total']
    return Decimal(total or 0)


def _pendientes_bloqueados(contenedor: Contenedor, tipo: str) -> list[Pago]:
    return list(
        Pago.objects.select_for_update()
        .filter(contenedor=contenedor, tipo=tipo, estado='PENDIENTE')
        .order_by('fecha_creacion', 'pk')
    )


def _registrar_pago_en_pendiente(
    pendiente: Pago,
    monto: Decimal,
    *,
    metodo: str,
    credito,
    fecha_pago,
    numero_referencia: str,
    notas: str,
    tasa: TasaCambio | None,
    usuario: str,
    archivo,
) -> None:
    pendiente.estado = 'PAGADO'
    pendiente.monto_usd = monto
    pendiente.fecha_pago = fecha_pago
    pendiente.metodo = metodo
    pendiente.credito = credito
    pendiente.numero_referencia = numero_referencia or pendiente.numero_referencia
    pendiente.notas = (pendiente.notas + '\n' + notas).strip() if notas else pendiente.notas
    pendiente.tasa_cambio = tasa.eur_usd if tasa else pendiente.tasa_cambio
    pendiente.creado_por = usuario or pendiente.creado_por
    if archivo and not pendiente.archivo_comprobante:
        pendiente.archivo_comprobante = archivo
    pendiente.save()


def _crear_pago_directo(
    contenedor: Contenedor,
    tipo: str,
    monto: Decimal,
    *,
    metodo: str,
    credito,
    fecha_pago,
    numero_referencia: str,
    notas: str,
    tasa: TasaCambio | None,
    usuario: str,
    archivo,
) -> Pago:
    return Pago.objects.create(
        contenedor=contenedor,
        tipo=tipo,
        estado='PAGADO',
        monto_usd=monto,
        metodo=metodo,
        credito=credito,
        fecha_pago=fecha_pago,
        numero_referencia=numero_referencia,
        notas=notas,
        tasa_cambio=tasa.eur_usd if tasa else None,
        creado_por=usuario,
        archivo_comprobante=archivo,
    )


def aplicar_pago_a_contenedor(
    contenedor: Contenedor,
    tipo: str,
    monto: Decimal,
    *,
    metodo: str = 'TRANSFERENCIA',
    credito=None,
    fecha_pago=None,
    numero_referencia: str = '',
    notas: str = '',
    tasa: TasaCambio | None = None,
    usuario: str = '',
    archivo=None,
    nota_contexto: str = '',
) -> list[Pago]:
    """Aplica un pago reutilizando y reduciendo los pendientes bajo bloqueo."""
    amount = _normalizar_monto(monto)
    if tipo not in dict(Pago.TIPOS):
        raise ValueError(f'Tipo de pago no válido: {tipo}.')
    fecha_pago = fecha_pago or timezone.localdate()

    with transaction.atomic():
        locked_container = Contenedor.objects.select_for_update().get(pk=contenedor.pk)
        pending_rows = _pendientes_bloqueados(locked_container, tipo)
        pending_total = sum(
            (Decimal(row.monto_usd) for row in pending_rows),
            Decimal('0'),
        )

        if tipo in ('DEPOSITO', 'SALDO'):
            if pending_total <= 0:
                raise ValueError(
                    f'El contenedor {locked_container.numero_contenedor} no tiene '
                    f'{tipo.lower()} pendiente.'
                )
            if amount > pending_total:
                raise ValueError(
                    f'El monto (${amount}) excede el pendiente de {tipo.lower()} '
                    f'(${pending_total}) del contenedor {locked_container.numero_contenedor}.'
                )
        elif tipo == 'AJUSTE':
            balance = locked_container.saldo_pendiente()
            if amount > balance:
                raise ValueError(
                    f'El monto (${amount}) excede el saldo pendiente (${balance}) '
                    f'del contenedor {locked_container.numero_contenedor}.'
                )

        remaining = amount
        applied: list[Pago] = []
        for pending in pending_rows:
            if remaining <= 0:
                break

            pending_amount = Decimal(pending.monto_usd)
            part = min(remaining, pending_amount)
            _registrar_pago_en_pendiente(
                pending,
                part,
                metodo=metodo,
                credito=credito,
                fecha_pago=fecha_pago,
                numero_referencia=numero_referencia,
                notas=notas,
                tasa=tasa,
                usuario=usuario,
                archivo=archivo,
            )
            applied.append(pending)
            remaining -= part

            residual = pending_amount - part
            if residual > 0:
                context = f' · {nota_contexto}' if nota_contexto else ''
                applied.append(Pago.objects.create(
                    contenedor=locked_container,
                    tipo=tipo,
                    estado='PENDIENTE',
                    monto_usd=residual,
                    fecha_vencimiento=pending.fecha_vencimiento,
                    creado_por=usuario or pending.creado_por,
                    notas=f'Residual de pago parcial{context}',
                ))
                break

        if remaining > 0:
            if tipo not in ('AJUSTE', 'GASTO_EXTRA'):
                raise ValueError('El pago no pudo asignarse a los pendientes disponibles.')
            applied.append(_crear_pago_directo(
                locked_container,
                tipo,
                remaining,
                metodo=metodo,
                credito=credito,
                fecha_pago=fecha_pago,
                numero_referencia=numero_referencia,
                notas=notas,
                tasa=tasa,
                usuario=usuario,
                archivo=archivo,
            ))

        return applied


def aplicar_pago_auto(
    contenedor: Contenedor,
    monto: Decimal,
    **kwargs,
) -> list[Pago]:
    """Distribuye el pago entre depósito y saldo pendientes, en ese orden."""
    amount = _normalizar_monto(monto)
    with transaction.atomic():
        locked_container = Contenedor.objects.select_for_update().get(pk=contenedor.pk)
        deposits = _pendientes_bloqueados(locked_container, 'DEPOSITO')
        balances = _pendientes_bloqueados(locked_container, 'SALDO')
        deposit_total = sum((Decimal(row.monto_usd) for row in deposits), Decimal('0'))
        balance_total = sum((Decimal(row.monto_usd) for row in balances), Decimal('0'))
        available = deposit_total + balance_total

        if available <= 0:
            raise ValueError(
                f'El contenedor {locked_container.numero_contenedor} no tiene '
                'depósito ni saldo pendientes.'
            )
        if amount > available:
            raise ValueError(
                f'El monto (${amount}) excede el saldo pendiente (${available}) '
                f'del contenedor {locked_container.numero_contenedor}.'
            )

        remaining = amount
        applied: list[Pago] = []
        for tipo, pending_total in (
            ('DEPOSITO', deposit_total),
            ('SALDO', balance_total),
        ):
            part = min(remaining, pending_total)
            if part > 0:
                applied.extend(
                    aplicar_pago_a_contenedor(
                        locked_container, tipo, part, **kwargs,
                    )
                )
                remaining -= part
            if remaining == 0:
                break
        if remaining:
            raise ValueError('No se pudo distribuir el monto entre los pendientes.')
        return applied


def aplicar_pago_a_orden(
    orden: Orden,
    monto: Decimal,
    *,
    metodo: str = 'TRANSFERENCIA',
    credito=None,
    fecha_pago=None,
    numero_referencia: str = '',
    notas: str = '',
    usuario: str = '',
) -> Pago:
    """Crea un pago asociado a una orden con distribución proporcional virtual."""
    amount = _normalizar_monto(monto)
    with transaction.atomic():
        pago = Pago.objects.create(
            tipo='DEPOSITO',
            estado='PAGADO',
            monto_usd=amount,
            metodo=metodo,
            credito=credito,
            fecha_pago=fecha_pago or timezone.localdate(),
            numero_referencia=numero_referencia,
            notas=notas,
            creado_por=usuario,
        )
        PagoOrden.objects.create(pago=pago, orden=orden, monto_asignado=amount)
    return pago
