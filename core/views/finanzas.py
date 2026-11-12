"""Resumen financiero por período."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.shortcuts import render
from django.utils import timezone

from core.models import Contenedor, CuentaEmpresa, Pago, Proveedor


def _periodo_range(periodo: str):
    hoy = timezone.localdate()
    if periodo == 'hoy':
        return hoy, hoy
    if periodo == 'semana':
        return hoy - timedelta(days=hoy.weekday()), hoy
    if periodo == 'trimestre':
        mes_inicio = ((hoy.month - 1) // 3) * 3 + 1
        return hoy.replace(month=mes_inicio, day=1), hoy
    if periodo == 'año':
        return hoy.replace(month=1, day=1), hoy
    return hoy.replace(day=1), hoy


@login_required
def resumen(request):
    periodo = request.GET.get('periodo', 'mes')
    desde, hasta = _periodo_range(periodo)
    pagos_periodo = Pago.objects.filter(
        estado='PAGADO', fecha_pago__gte=desde, fecha_pago__lte=hasta,
    )
    compras = pagos_periodo.filter(tipo__in=['DEPOSITO', 'SALDO']).aggregate(
        total=Sum('monto_usd'),
    )['total'] or Decimal('0')
    cerrados = Contenedor.objects.filter(
        estado='CERRADO', archivado=False,
        fecha_actualizacion__date__gte=desde,
        fecha_actualizacion__date__lte=hasta,
    )
    ingresos_devengados = sum(
        (c.precio_venta_usd or Decimal('0') for c in cerrados), Decimal('0'),
    )
    cobros = pagos_periodo.aggregate(total=Sum('monto_usd'))['total'] or Decimal('0')
    caja_total = sum(
        (cuenta.saldo_actual() for cuenta in CuentaEmpresa.objects.filter(activa=True)),
        Decimal('0'),
    )
    en_transito = Contenedor.objects.filter(
        archivado=False, estado='TRANSITO',
    ).aggregate(total=Sum('valor_factura_usd'))['total'] or Decimal('0')
    en_aduana = Contenedor.objects.filter(
        archivado=False, estado__in=['ARRIBADO', 'MANIFESTADO', 'NACIONALIZADO'],
    ).aggregate(total=Sum('valor_factura_usd'))['total'] or Decimal('0')
    por_cobrar = sum(
        (c.saldo_pendiente() for c in Contenedor.objects.filter(
            archivado=False, estado='CERRADO', pago_completo=False,
        )),
        Decimal('0'),
    )

    tendencia = []
    hoy = timezone.localdate()
    for offset in range(5, -1, -1):
        month_index = hoy.year * 12 + hoy.month - 1 - offset
        year, month_number = divmod(month_index, 12)
        month = hoy.replace(year=year, month=month_number + 1, day=1)
        next_month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
        paid = Pago.objects.filter(
            estado='PAGADO', fecha_pago__gte=month, fecha_pago__lt=next_month,
        ).aggregate(total=Sum('monto_usd'))['total'] or Decimal('0')
        tendencia.append({'mes': month.strftime('%b'), 'valor': float(paid)})

    top_proveedores = []
    for proveedor in Proveedor.objects.all():
        total = pagos_periodo.filter(
            contenedor__proveedor=proveedor,
        ).aggregate(amount=Sum('monto_usd'))['amount'] or Decimal('0')
        if total > 0:
            top_proveedores.append({'nombre': proveedor.nombre, 'total': total})
    top_proveedores.sort(key=lambda item: item['total'], reverse=True)

    return render(request, 'finanzas/resumen.html', {
        'periodo': periodo,
        'desde': desde,
        'hasta': hasta,
        'compras': compras,
        'ingresos_devengados': ingresos_devengados,
        'cobros': cobros,
        'brecha': ingresos_devengados - cobros,
        'utilidad': ingresos_devengados - compras,
        'caja_total': caja_total,
        'en_transito': en_transito,
        'en_aduana': en_aduana,
        'por_cobrar': por_cobrar,
        'tendencia': tendencia,
        'top_proveedores': top_proveedores[:5],
    })
