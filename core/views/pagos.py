"""Vistas para catálogo, pago único y consulta de pendientes."""
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.db.models import DecimalField, Q, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import urlencode

from core.decorators import role_required
from core.forms import PagoCatalogoForm
from core.models import Contenedor, Credito, Pago, SaldoAFavor, TasaCambio
from core.services import aplicar_pago_a_contenedor, aplicar_pago_auto, usar_credito, usd_a_eur


MODOS_VALIDOS = ('AUTO', 'DEPOSITO', 'SALDO', 'TOTAL', 'GASTO_EXTRA')
PAGE_SIZE = 20
MAX_MONTO = Decimal('999999999999.99')


def _catalogo_qs(modo: str, search: str):
    amount_field = DecimalField(max_digits=14, decimal_places=2)
    qs = Contenedor.objects.filter(
        archivado=False,
        eta_actual__gt=settings.ETA_MINIMA_CONTENEDORES,
    ).annotate(
        pendiente_deposito=Coalesce(
            Sum('pagos__monto_usd', filter=Q(
                pagos__estado='PENDIENTE',
                pagos__tipo='DEPOSITO',
            )),
            Decimal('0'),
            output_field=amount_field,
        ),
        pendiente_saldo=Coalesce(
            Sum('pagos__monto_usd', filter=Q(
                pagos__estado='PENDIENTE',
                pagos__tipo='SALDO',
            )),
            Decimal('0'),
            output_field=amount_field,
        ),
        pendiente_total=Coalesce(
            Sum('pagos__monto_usd', filter=Q(
                pagos__estado='PENDIENTE',
                pagos__tipo__in=('DEPOSITO', 'SALDO'),
            )),
            Decimal('0'),
            output_field=amount_field,
        ),
    ).select_related('orden', 'proveedor', 'naviera', 'producto')

    if modo == 'DEPOSITO':
        qs = qs.filter(pendiente_deposito__gt=0)
    elif modo == 'SALDO':
        qs = qs.filter(pendiente_saldo__gt=0)
    elif modo in ('AUTO', 'TOTAL'):
        qs = qs.filter(pendiente_total__gt=0)

    if search:
        qs = qs.filter(
            Q(numero_contenedor__icontains=search)
            | Q(orden__numero__icontains=search)
            | Q(proveedor__nombre__icontains=search)
            | Q(bl__icontains=search)
            | Q(swb__icontains=search)
        )
    return qs.order_by('eta_actual', '-id')


def _monto_disponible(contenedor, modo: str) -> Decimal:
    if modo == 'DEPOSITO':
        return Decimal(contenedor.pendiente_deposito)
    if modo == 'SALDO':
        return Decimal(contenedor.pendiente_saldo)
    if modo == 'GASTO_EXTRA':
        return MAX_MONTO
    return Decimal(contenedor.pendiente_total)


def _preparar_catalogo(page_obj, modo: str):
    for contenedor in page_obj:
        contenedor.disponible_modo = _monto_disponible(contenedor, modo)
    return page_obj


def _restaurar_asignaciones(asignaciones, modo: str):
    if not asignaciones:
        return []

    ids = [item['id'] for item in asignaciones]
    containers = Contenedor.objects.filter(
        pk__in=ids,
        archivado=False,
        eta_actual__gt=settings.ETA_MINIMA_CONTENEDORES,
    ).in_bulk()
    pending = {}
    rows = Pago.objects.filter(
        contenedor_id__in=ids,
        estado='PENDIENTE',
        tipo__in=('DEPOSITO', 'SALDO'),
    ).values('contenedor_id', 'tipo').annotate(total=Sum('monto_usd'))
    for row in rows:
        pending[(row['contenedor_id'], row['tipo'])] = Decimal(row['total'] or 0)

    restored = []
    for item in asignaciones:
        contenedor = containers.get(item['id'])
        dep = pending.get((item['id'], 'DEPOSITO'), Decimal('0'))
        saldo = pending.get((item['id'], 'SALDO'), Decimal('0'))
        maxima = {
            'DEPOSITO': dep,
            'SALDO': saldo,
            'AUTO': dep + saldo,
            'TOTAL': dep + saldo,
            'GASTO_EXTRA': MAX_MONTO if contenedor else Decimal('0'),
        }
        restored.append({
            'id': item['id'],
            'label': contenedor.numero_contenedor if contenedor else f'Contenedor #{item["id"]}',
            'amount': str(item['monto']),
            'maximum': str(maxima[modo] if contenedor else Decimal('0')),
            'maximums': {key: str(value) for key, value in maxima.items()},
        })
    return restored


def _catalogo_context(modo: str, search: str, page_number):
    paginator = Paginator(_catalogo_qs(modo, search), PAGE_SIZE)
    page_obj = _preparar_catalogo(paginator.get_page(page_number), modo)
    extra_qs = urlencode({'modo': modo, 'q': search} if search else {'modo': modo})
    return {
        'page_obj': page_obj,
        'modo': modo,
        'search': search,
        'total_resultados': paginator.count,
        'extra_qs': f'{extra_qs}&' if extra_qs else '',
    }


@role_required('ADMIN', 'OPERADOR', 'CONTADOR')
def nuevo_pago(request):
    initial_container_id = None
    if request.method == 'POST':
        form = PagoCatalogoForm(request.POST, request.FILES)
        if form.is_valid():
            data = form.cleaned_data
            modo = data['tipo_pago']
            try:
                with transaction.atomic():
                    tasa = (
                        TasaCambio.objects.filter(pk=data['tasa_id']).first()
                        if data.get('tasa_id') else TasaCambio.actual()
                    )
                    credito = None
                    if data['metodo_pago'] == 'CREDITO':
                        credito = Credito.objects.select_for_update().get(
                            pk=data['credito_id'],
                            activo=True,
                        )
                        usar_credito(
                            credito,
                            usd_a_eur(
                                max(data['monto_presupuesto'], data['_suma']),
                                tasa.eur_usd,
                            ),
                            referencia=data.get('numero_referencia', ''),
                            notas=data.get('notas', ''),
                        )

                    payment_options = {
                        'metodo': data['metodo_pago'],
                        'credito': credito,
                        'fecha_pago': data.get('fecha_pago'),
                        'numero_referencia': data.get('numero_referencia', ''),
                        'notas': data.get('notas', ''),
                        'tasa': tasa,
                        'usuario': request.user.get_username(),
                        'archivo': data.get('archivo_comprobante'),
                    }
                    created = []
                    for assignment in sorted(
                        form.get_asignaciones(),
                        key=lambda item: item['id'],
                    ):
                        contenedor = Contenedor.objects.get(
                            pk=assignment['id'],
                            archivado=False,
                            eta_actual__gt=settings.ETA_MINIMA_CONTENEDORES,
                        )
                        if modo in ('AUTO', 'TOTAL'):
                            created.extend(aplicar_pago_auto(
                                contenedor,
                                assignment['monto'],
                                **payment_options,
                            ))
                        else:
                            created.extend(aplicar_pago_a_contenedor(
                                contenedor,
                                modo,
                                assignment['monto'],
                                **payment_options,
                            ))

                    assigned = data['_suma']
                    budget = data['monto_presupuesto']
                    if data['metodo_pago'] == 'SALDO_FAVOR':
                        list(
                            SaldoAFavor.objects.select_for_update()
                            .order_by('pk')
                            .values_list('pk', flat=True)
                        )
                        available = SaldoAFavor.total_disponible()
                        if available < assigned:
                            raise ValueError(
                                f'Saldo a favor insuficiente. Disponible: ${available}, '
                                f'requerido: ${assigned}.'
                            )
                        SaldoAFavor.objects.create(
                            tipo='USADO',
                            monto=assigned,
                            pago_origen=created[0],
                            notas='Saldo a favor aplicado a los contenedores seleccionados.',
                            creado_por=request.user.get_username(),
                        )
                    elif budget > assigned + Decimal('0.02'):
                        excedente = budget - assigned
                        SaldoAFavor.objects.create(
                            tipo='GENERADO',
                            monto=excedente,
                            pago_origen=created[0],
                            notas=(
                                'Excedente del presupuesto del pago. '
                                f'Presupuesto: {budget}; asignado: {assigned}.'
                            ),
                            creado_por=request.user.get_username(),
                        )

                messages.success(
                    request,
                    f'Pago registrado: {len(created)} movimiento(s).',
                )
                return redirect('pagos_pendientes')
            except (
                ValueError,
                OSError,
                ObjectDoesNotExist,
                ValidationError,
                DatabaseError,
            ) as exc:
                messages.error(request, f'No se pudo registrar el pago: {exc}')
        else:
            for errors in form.errors.values():
                for error in errors:
                    messages.error(request, error)

        mode = request.POST.get('tipo_pago', 'AUTO').upper()
        search = request.POST.get('q', '').strip()[:100]
    else:
        mode = request.GET.get('modo', 'AUTO').upper()
        search = request.GET.get('q', '').strip()[:100]
        container_id = request.GET.get('contenedor', '')
        if container_id:
            try:
                selected = Contenedor.objects.filter(
                    pk=int(container_id),
                    archivado=False,
                    eta_actual__gt=settings.ETA_MINIMA_CONTENEDORES,
                ).only('pk', 'numero_contenedor').first()
            except (TypeError, ValueError):
                selected = None
            if selected:
                initial_container_id = selected.pk
                search = selected.numero_contenedor
        form = PagoCatalogoForm()

    if mode not in MODOS_VALIDOS:
        mode = 'AUTO'
    context = _catalogo_context(mode, search, request.GET.get('page', 1))
    context.update({
        'form': form,
        'creditos': Credito.objects.filter(
            es_principal=True, activo=True,
        ).select_related('proveedor'),
        'tasa': TasaCambio.actual(),
        'initial_container_id': initial_container_id,
        'initial_budget': request.POST.get('monto_presupuesto', '') if request.method == 'POST' else '',
        'initial_assignments': _restaurar_asignaciones(form.get_asignaciones(), mode),
        'draft_key': f'serrot_payment_draft_{request.user.pk}',
        'restore_draft': request.method == 'GET',
        'saldo_favor': SaldoAFavor.total_disponible(),
    })
    return render(request, 'pagos/wizard.html', context)


@role_required('ADMIN', 'OPERADOR', 'CONTADOR')
def pago_catalogo_partial(request):
    mode = request.GET.get('modo', 'AUTO').upper()
    if mode not in MODOS_VALIDOS:
        mode = 'AUTO'
    search = request.GET.get('q', '').strip()[:100]
    context = _catalogo_context(mode, search, request.GET.get('page', 1))
    return render(request, 'pagos/_catalogo_partial.html', context)


@role_required('ADMIN', 'OPERADOR', 'CONTADOR')
def lista_pagos_pendientes(request):
    qs = Pago.objects.filter(
        estado='PENDIENTE',
        contenedor__archivado=False,
        contenedor__eta_actual__gt=settings.ETA_MINIMA_CONTENEDORES,
    ).select_related(
        'contenedor', 'contenedor__orden', 'contenedor__proveedor', 'contenedor__naviera',
    ).order_by('fecha_vencimiento')
    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    extra_qs = urlencode({key: value for key, value in request.GET.items() if key != 'page'})
    return render(request, 'pagos/list.html', {
        'page_obj': page_obj,
        'extra_qs': f'{extra_qs}&' if extra_qs else '',
        'today_date': timezone.localdate(),
    })
