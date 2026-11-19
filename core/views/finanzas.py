"""Resumen financiero por período."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Case, DecimalField, F, Q, Sum, When
from django.shortcuts import render
from django.utils import timezone

from core.models import (
    Contenedor, Credito, CuentaEmpresa, MovimientoCaja, MovimientoCredito,
    Pago, Proveedor, SaldoAFavor,
)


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
    proveedor_id = request.GET.get('proveedor', '').strip()
    proveedor_filter_id = None
    if proveedor_id.isdigit() and len(proveedor_id) <= 19:
        parsed_id = int(proveedor_id)
        if 0 < parsed_id <= 9223372036854775807:
            proveedor_filter_id = parsed_id
    pagos_periodo = Pago.objects.filter(
        estado='PAGADO', fecha_pago__gte=desde, fecha_pago__lte=hasta,
    )
    if proveedor_id:
        if proveedor_filter_id:
            pagos_periodo = pagos_periodo.filter(
                contenedor__proveedor_id=proveedor_filter_id,
            )
        else:
            pagos_periodo = pagos_periodo.none()
    compras = pagos_periodo.filter(tipo__in=['DEPOSITO', 'SALDO']).aggregate(
        total=Sum('monto_usd'),
    )['total'] or Decimal('0')
    cerrados = Contenedor.objects.filter(
        estado='CERRADO', archivado=False,
        fecha_actualizacion__date__gte=desde,
        fecha_actualizacion__date__lte=hasta,
    )
    en_transito_qs = Contenedor.objects.filter(archivado=False, estado='TRANSITO')
    en_aduana_qs = Contenedor.objects.filter(
        archivado=False, estado__in=['ARRIBADO', 'MANIFESTADO'],
    )
    nacionalizados_qs = Contenedor.objects.filter(
        archivado=False, estado='NACIONALIZADO',
    )
    por_cobrar_qs = Contenedor.objects.filter(
        archivado=False, estado='CERRADO', pago_completo=False,
    )
    if proveedor_id:
        if proveedor_filter_id:
            cerrados = cerrados.filter(proveedor_id=proveedor_filter_id)
            en_transito_qs = en_transito_qs.filter(proveedor_id=proveedor_filter_id)
            en_aduana_qs = en_aduana_qs.filter(proveedor_id=proveedor_filter_id)
            nacionalizados_qs = nacionalizados_qs.filter(proveedor_id=proveedor_filter_id)
            por_cobrar_qs = por_cobrar_qs.filter(proveedor_id=proveedor_filter_id)
        else:
            cerrados = cerrados.none()
            en_transito_qs = en_transito_qs.none()
            en_aduana_qs = en_aduana_qs.none()
            nacionalizados_qs = nacionalizados_qs.none()
            por_cobrar_qs = por_cobrar_qs.none()
    ingresos_devengados = sum(
        (c.precio_venta_usd or Decimal('0') for c in cerrados), Decimal('0'),
    )
    cobros = pagos_periodo.aggregate(total=Sum('monto_usd'))['total'] or Decimal('0')
    caja_total = sum(
        (cuenta.saldo_actual() for cuenta in CuentaEmpresa.objects.filter(activa=True)),
        Decimal('0'),
    )
    en_transito = en_transito_qs.aggregate(
        total=Sum('valor_factura_usd'),
    )['total'] or Decimal('0')
    en_aduana = en_aduana_qs.aggregate(
        total=Sum('valor_factura_usd'),
    )['total'] or Decimal('0')
    nacionalizados = nacionalizados_qs.aggregate(
        total=Sum('valor_factura_usd'),
    )['total'] or Decimal('0')
    por_cobrar = sum(
        (c.saldo_pendiente() for c in por_cobrar_qs),
        Decimal('0'),
    )

    creditos_activos = Credito.objects.filter(activo=True)
    if proveedor_id:
        creditos_activos = (
            creditos_activos.filter(proveedor_id=proveedor_filter_id)
            if proveedor_filter_id else creditos_activos.none()
        )
    credito_total = creditos_activos.aggregate(
        total=Sum('monto_otorgado'),
    )['total'] or Decimal('0')
    credito_usado = MovimientoCredito.objects.filter(
        credito__in=creditos_activos,
    ).aggregate(
        total=Sum(Case(
            When(tipo='USO', then=F('monto')),
            When(tipo='DEVOLUCION', then=-F('monto')),
            default=Decimal('0'),
            output_field=DecimalField(max_digits=14, decimal_places=2),
        )),
    )['total'] or Decimal('0')
    credito_disponible = credito_total - credito_usado
    credito_porcentaje = (
        credito_usado * Decimal('100') / credito_total
        if credito_total else Decimal('0')
    )
    credito_porcentaje_barra = min(max(credito_porcentaje, Decimal('0')), Decimal('100'))
    saldo_favor = SaldoAFavor.total_disponible()

    tendencia = []
    hoy = timezone.localdate()
    for offset in range(5, -1, -1):
        month_index = hoy.year * 12 + hoy.month - 1 - offset
        year, month_number = divmod(month_index, 12)
        month = hoy.replace(year=year, month=month_number + 1, day=1)
        next_month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
        paid = Pago.objects.filter(
            estado='PAGADO', fecha_pago__gte=month, fecha_pago__lt=next_month,
        )
        if proveedor_id:
            paid = (
                paid.filter(contenedor__proveedor_id=proveedor_filter_id)
                if proveedor_filter_id else paid.none()
            )
        paid = paid.aggregate(total=Sum('monto_usd'))['total'] or Decimal('0')
        caja_mes = MovimientoCaja.objects.filter(
            fecha__gte=month, fecha__lt=next_month,
        )
        if proveedor_id:
            caja_mes = (
                caja_mes.filter(pago__contenedor__proveedor_id=proveedor_filter_id)
                if proveedor_filter_id else caja_mes.none()
            )
        flujo = caja_mes.aggregate(
            ingresos=Sum('monto', filter=Q(tipo='INGRESO')),
            egresos=Sum('monto', filter=Q(tipo='EGRESO')),
        )
        tendencia.append({
            'mes': month.strftime('%b'),
            'valor': float(paid),
            'ingresos': float(flujo['ingresos'] or Decimal('0')),
            'egresos': float(flujo['egresos'] or Decimal('0')),
        })

    top_proveedores = []
    for proveedor in Proveedor.objects.all():
        total = pagos_periodo.filter(
            contenedor__proveedor=proveedor,
        ).aggregate(amount=Sum('monto_usd'))['amount'] or Decimal('0')
        if total > 0:
            top_proveedores.append({'nombre': proveedor.nombre, 'total': total})
    top_proveedores.sort(key=lambda item: item['total'], reverse=True)
    top_costos_qs = Contenedor.objects.filter(archivado=False).select_related(
        'proveedor',
    ).order_by('-valor_factura_usd')
    if proveedor_filter_id:
        top_costos_qs = top_costos_qs.filter(proveedor_id=proveedor_filter_id)
    elif proveedor_id:
        top_costos_qs = top_costos_qs.none()
    top_costos = top_costos_qs[:5]
    chart_dinero = {
        'labels': ['En tránsito', 'En aduana', 'Nacionalizados', 'Por cobrar', 'En caja'],
        'data': [
            max(float(en_transito), 0),
            max(float(en_aduana), 0),
            max(float(nacionalizados), 0),
            max(float(por_cobrar), 0),
            max(float(caja_total), 0),
        ],
    }

    return render(request, 'finanzas/resumen.html', {
        'periodo': periodo,
        'proveedores': Proveedor.objects.filter(activo=True),
        'proveedor_actual': proveedor_id,
        'desde': desde,
        'hasta': hasta,
        'compras': compras,
        'ingresos_devengados': ingresos_devengados,
        'cobros': cobros,
        'brecha': ingresos_devengados - cobros,
        'utilidad': ingresos_devengados - compras,
        'credito_total': credito_total,
        'credito_usado': credito_usado,
        'credito_disponible': credito_disponible,
        'credito_porcentaje': credito_porcentaje,
        'credito_porcentaje_barra': credito_porcentaje_barra,
        'saldo_favor': saldo_favor,
        'caja_total': caja_total,
        'en_transito': en_transito,
        'en_aduana': en_aduana,
        'nacionalizados': nacionalizados,
        'por_cobrar': por_cobrar,
        'tendencia': tendencia,
        'top_proveedores': top_proveedores[:5],
        'top_costos': top_costos,
        'chart_dinero': chart_dinero,
    })
