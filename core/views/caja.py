"""Vistas de caja y cierre."""
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import urlencode

from core.decorators import role_required
from core.models import CierreCaja, CuentaEmpresa, MovimientoCaja
from core.services import calcular_saldo_global


@role_required('ADMIN', 'OPERADOR', 'CONTADOR')
def caja_movimiento_crear(request):
    if request.method != 'POST':
        return redirect('caja_lista')

    try:
        cuenta_id = int(request.POST.get('cuenta_id', ''))
        cuenta = CuentaEmpresa.objects.filter(pk=cuenta_id, activa=True).first()
        if cuenta is None:
            raise ValueError('Selecciona una cuenta activa.')

        tipo = request.POST.get('tipo', '')
        if tipo not in dict(MovimientoCaja.TIPOS):
            raise ValueError('Selecciona un tipo de movimiento válido.')

        monto = MovimientoCaja._meta.get_field('monto').clean(
            request.POST.get('monto', ''),
            None,
        )
        if not monto.is_finite() or monto == 0:
            raise ValueError('El monto no puede ser cero.')
        if tipo in ('INGRESO', 'EGRESO') and monto < 0:
            raise ValueError('Ingresos y egresos deben tener un monto positivo.')

        fecha_raw = request.POST.get('fecha', '').strip()
        fecha = parse_date(fecha_raw) if fecha_raw else timezone.localdate()
        if fecha is None:
            raise ValueError('La fecha ingresada no es válida.')

        concepto = request.POST.get('concepto', '').strip()
        if len(concepto) > 255:
            raise ValueError('El concepto no puede superar 255 caracteres.')

        MovimientoCaja.objects.create(
            cuenta=cuenta,
            tipo=tipo,
            monto=monto,
            concepto=concepto,
            fecha=fecha,
            creado_por=request.user.get_username(),
        )
    except (ValueError, InvalidOperation, ValidationError) as exc:
        messages.error(request, f'No se pudo registrar el movimiento: {exc}')
    except DatabaseError as exc:
        messages.error(request, f'No se pudo guardar el movimiento: {exc}')
    else:
        messages.success(request, 'Movimiento registrado.')
    return redirect('caja_lista')


@login_required
def caja_list(request):
    cuentas = CuentaEmpresa.objects.filter(activa=True)
    qs = MovimientoCaja.objects.select_related('cuenta').order_by('-fecha', '-fecha_creacion')
    paginator = Paginator(qs, 30)
    page_obj = paginator.get_page(request.GET.get('page'))
    extra_qs = urlencode({k: v for k, v in request.GET.items() if k != 'page'})
    extra_qs = (extra_qs + '&') if extra_qs else ''

    hoy = timezone.localdate()
    primer_dia = hoy.replace(day=1)
    ingresos_mes = MovimientoCaja.objects.filter(
        tipo='INGRESO', fecha__gte=primer_dia,
    ).aggregate(t=__import__('django.db.models', fromlist=['Sum']).Sum('monto'))['t'] or Decimal('0')
    egresos_mes = MovimientoCaja.objects.filter(
        tipo='EGRESO', fecha__gte=primer_dia,
    ).aggregate(t=__import__('django.db.models', fromlist=['Sum']).Sum('monto'))['t'] or Decimal('0')

    return render(request, 'caja/list.html', {
        'cuentas': cuentas,
        'page_obj': page_obj,
        'extra_qs': extra_qs,
        'total_caja': calcular_saldo_global(),
        'ingresos_mes': ingresos_mes,
        'egresos_mes': egresos_mes,
    })


@role_required('ADMIN', 'OPERADOR', 'CONTADOR')
def cierre_caja(request):
    hoy = timezone.localdate()
    existente = CierreCaja.objects.filter(fecha=hoy).first()
    if request.method == 'POST' and not existente:
        try:
            saldo_banco = Decimal(request.POST.get('saldo_banco', '0'))
            CierreCaja.objects.create(
                fecha=hoy,
                saldo_sistema=calcular_saldo_global(),
                saldo_banco=saldo_banco,
                notas=request.POST.get('notas', ''),
                cerrado_por=request.user.username,
            )
            messages.success(request, 'Cierre registrado.')
        except Exception as e:
            messages.error(request, f'Error: {e}')
        return redirect('caja_cierres')

    historial = CierreCaja.objects.order_by('-fecha')[:30]
    return render(request, 'caja/cierres/list.html', {
        'hoy': hoy, 'existente': existente, 'historial': historial,
        'saldo_sistema': calcular_saldo_global(),
    })
