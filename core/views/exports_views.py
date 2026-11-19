"""Descargas de informes Excel y PDF."""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone

from core.exports import (
    exportar_contenedores, exportar_pagos,
    facturas_bulk_pdf, informe_pago_pdf, reporte_financiero_pdf,
)
from core.models import Contenedor, Pago


@login_required
def export_contenedores_excel(request):
    qs = Contenedor.objects.filter(archivado=False).select_related(
        'orden', 'proveedor', 'naviera', 'producto',
    )
    estado = request.GET.get('estado')
    if estado:
        qs = qs.filter(estado=estado)
    response = HttpResponse(
        exportar_contenedores(qs).getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = (
        f'attachment; filename="contenedores_{timezone.localdate()}.xlsx"'
    )
    return response


@login_required
def export_pagos_excel(request):
    qs = Pago.objects.select_related('contenedor').order_by('-fecha_creacion')[:5000]
    response = HttpResponse(
        exportar_pagos(qs).getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="pagos_{timezone.localdate()}.xlsx"'
    return response


@login_required
def export_pago_pdf(request, pk):
    contenedor = get_object_or_404(Contenedor, pk=pk)
    try:
        output = informe_pago_pdf(
            contenedor, contenedor.pagos.order_by('fecha_creacion'),
        )
    except RuntimeError as exc:
        return HttpResponse(str(exc), status=503)
    response = HttpResponse(output.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = (
        f'inline; filename="informe_{contenedor.numero_contenedor}.pdf"'
    )
    return response


@login_required
def export_reporte_financiero_pdf(request):
    today = timezone.localdate()
    start = today.replace(day=1)
    payments = Pago.objects.filter(
        estado='PAGADO', fecha_pago__gte=start, fecha_pago__lte=today,
    ).select_related('contenedor')
    total = sum((pago.monto_usd for pago in payments), 0)
    try:
        output = reporte_financiero_pdf({
            'desde': start, 'hasta': today, 'pagos': payments, 'total': total,
        })
    except RuntimeError as exc:
        return HttpResponse(str(exc), status=503)
    response = HttpResponse(output.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="finanzas_{today}.pdf"'
    return response


@login_required
def exportar_facturas_bulk(request):
    ids = request.GET.getlist('ids')
    if not ids:
        return HttpResponse('No seleccionó contenedores.', status=400)
    if any(not value.isdigit() for value in ids):
        return HttpResponse('Identificador de contenedor inválido.', status=400)

    encontrados = Contenedor.objects.filter(
        pk__in=ids, archivado=False,
    ).select_related('cliente_final', 'producto', 'proveedor', 'naviera', 'orden')
    por_id = {str(contenedor.pk): contenedor for contenedor in encontrados}
    if len(por_id) != len(set(ids)):
        return HttpResponse('Uno o más contenedores no existen.', status=404)
    contenedores = [por_id[pk] for pk in dict.fromkeys(ids)]
    try:
        output = facturas_bulk_pdf(contenedores)
    except RuntimeError as exc:
        return HttpResponse(str(exc), status=503)
    response = HttpResponse(output.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = 'inline; filename="facturas_lote.pdf"'
    return response
