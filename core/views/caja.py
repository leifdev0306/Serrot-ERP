from decimal import Decimal
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Sum
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import urlencode

from core.decorators import role_required
from core.models import CierreCaja, CuentaEmpresa, MovimientoCaja, Credito, MovimientoCredito
from core.services import calcular_saldo_global
from core.services.creditos import reponer_credito


@login_required
def caja_list(request):
    # 1. Manejo de la Reposición de Crédito (POST)
    if request.method == 'POST' and request.POST.get('action') == 'reponer_credito':
        try:
            credito_id = int(request.POST.get('credito_id'))
            monto = Decimal(request.POST.get('monto', '0'))
            credito = Credito.objects.get(
                pk=credito_id, es_principal=True, activo=True,
            )
            
            reponer_credito(
                credito, monto, 
                referencia=request.POST.get('referencia', ''), 
                notas=request.POST.get('notas', '')
            )
            messages.success(request, f'Se han repuesto €{monto} a la línea de crédito.')
        except Exception as e:
            messages.error(request, f'Error al reponer crédito: {e}')
        return redirect('caja_lista')

    # 2. Datos de Caja
    cuentas = CuentaEmpresa.objects.filter(activa=True)
    qs = MovimientoCaja.objects.select_related('cuenta').order_by('-fecha', '-fecha_creacion')
    
    paginator = Paginator(qs, 30)
    page_obj = paginator.get_page(request.GET.get('page'))
    extra_qs = urlencode({k: v for k, v in request.GET.items() if k != 'page'})
    extra_qs = (extra_qs + '&') if extra_qs else ''

    hoy = timezone.localdate()
    primer_dia = hoy.replace(day=1)
    ingresos_mes = MovimientoCaja.objects.filter(tipo='INGRESO', fecha__gte=primer_dia).aggregate(t=Sum('monto'))['t'] or Decimal('0')
    egresos_mes = MovimientoCaja.objects.filter(tipo='EGRESO', fecha__gte=primer_dia).aggregate(t=Sum('monto'))['t'] or Decimal('0')

    # 3. Datos de la Línea de Crédito (Fija de 200,000 EUR)
    credito = Credito.obtener_linea_principal()
    creditos_activos = Credito.objects.filter(pk=credito.pk, activo=True)
    credito_total = credito.monto_otorgado
    credito_usado = credito.monto_usado
    credito_disponible = credito.monto_disponible()
    
    # Trazas de los últimos movimientos de crédito
    trazas_credito = MovimientoCredito.objects.select_related('credito', 'credito__proveedor').order_by('-fecha_creacion')[:15]

    return render(request, 'caja/list.html', {
        'cuentas': cuentas,
        'page_obj': page_obj,
        'extra_qs': extra_qs,
        'total_caja': calcular_saldo_global(),
        'ingresos_mes': ingresos_mes,
        'egresos_mes': egresos_mes,
        
        # Variables de Crédito
        'creditos': creditos_activos,
        'credito_total': credito_total,
        'credito_usado': credito_usado,
        'credito_disponible': credito_disponible,
        'trazas_credito': trazas_credito,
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


@role_required('ADMIN', 'OPERADOR', 'CONTADOR')
def caja_movimiento_crear(request):
    from datetime import date
    if request.method == 'POST':
        try:
            cuenta_id = int(request.POST['cuenta_id'])
            tipo = request.POST['tipo']
            monto = Decimal(request.POST['monto'])
            concepto = request.POST.get('concepto', '')
            fecha = request.POST.get('fecha') or date.today()

            MovimientoCaja.objects.create(
                cuenta_id=cuenta_id,
                tipo=tipo,
                monto=monto,
                concepto=concepto,
                fecha=fecha,
                creado_por=request.user.username,
            )
            messages.success(request, 'Movimiento registrado.')
        except Exception as e:
            messages.error(request, f'Error: {e}')
    return redirect('caja_lista')