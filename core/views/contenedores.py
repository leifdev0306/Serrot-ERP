"""CRUD y vistas de contenedores."""
import logging
from decimal import Decimal

import requests
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from core.decorators import role_required
from core.forms import ContenedorForm
from core.models import Contenedor, Naviera, Orden, Pago, Producto, Proveedor
from core.services.tracking import actualizar_contenedor

log = logging.getLogger(__name__)


@login_required
def lista_contenedores(request):
    orden_eta = request.GET.get('orden_eta', 'asc').strip().lower()
    if orden_eta not in ('asc', 'desc'):
        orden_eta = 'asc'
    eta_order = (
        F('eta_actual').desc(nulls_last=True)
        if orden_eta == 'desc'
        else F('eta_actual').asc(nulls_last=True)
    )
    qs = Contenedor.objects.filter(archivado=False).select_related(
        'orden', 'orden__proveedor', 'naviera', 'producto', 'cliente_final',
    ).order_by(eta_order, '-id')
    estado = request.GET.get('estado', '').strip()
    if request.GET.get('pago') == 'pendiente':
        qs = qs.filter(pago_completo=False)
    proveedor_id = request.GET.get('proveedor', '').strip()
    if proveedor_id:
        if proveedor_id.isdigit() and len(proveedor_id) <= 19:
            proveedor_pk = int(proveedor_id)
            if 0 < proveedor_pk <= 9223372036854775807:
                qs = qs.filter(proveedor_id=proveedor_pk)
            else:
                qs = qs.none()
        else:
            qs = qs.none()
    query = request.GET.get('q', '').strip()
    if query:
        qs = qs.filter(
            Q(numero_contenedor__icontains=query)
            | Q(bl__icontains=query)
            | Q(swb__icontains=query)
        )
    filter_counts = qs.aggregate(
        total_todos=Count('pk'),
        total_transito=Count('pk', filter=Q(estado='TRANSITO')),
        total_arribado=Count('pk', filter=Q(estado='ARRIBADO')),
        total_manifestado=Count('pk', filter=Q(estado='MANIFESTADO')),
        total_nacionalizado=Count('pk', filter=Q(estado='NACIONALIZADO')),
        total_cerrado=Count('pk', filter=Q(estado='CERRADO')),
        total_detenido=Count('pk', filter=Q(estado='DETENIDO')),
    )
    if estado and estado in dict(Contenedor.ESTADOS):
        qs = qs.filter(estado=estado)
    page_obj = Paginator(qs, 100).get_page(request.GET.get('page'))
    extra_qs = urlencode({key: value for key, value in request.GET.items() if key != 'page'})
    if extra_qs:
        extra_qs += '&'
    return render(request, 'contenedores/list.html', {
        'page_obj': page_obj,
        'extra_qs': extra_qs,
        'estado_actual': estado,
        'orden_eta_actual': orden_eta,
        'navieras': Naviera.objects.filter(activa=True),
        'proveedores': Proveedor.objects.filter(activo=True),
        'proveedor_actual': proveedor_id,
        'ordenes': Orden.objects.order_by('-fecha')[:50],
        'productos': Producto.objects.filter(activo=True),
        **filter_counts,
    })


from core.models import Contenedor, Pago, Incidencia, PrecioHistorial
# ... (importaciones anteriores)

@login_required
def detalle_contenedor(request, pk):
    c = get_object_or_404(
        Contenedor.objects.select_related('orden', 'proveedor', 'naviera', 'producto', 'cliente_final'),
        pk=pk,
    )
    
    # Obtener pagos, incidencias y tracking
    pagos = c.pagos.order_by('-fecha_creacion')
    incidencias = c.incidencias.order_by('-fecha_creacion')
    historial_precios = c.precios_historial.order_by('-fecha_creacion')[:20]
    
    # Recuperar resultado del tracking si viene de la sincronización
    tracking_result = request.session.pop('tracking_result', None)

    return render(request, 'contenedores/detail.html', {
        'contenedor': c,
        'pagos': pagos,
        'incidencias': incidencias,
        'historial_precios': historial_precios,
        'tracking_result': tracking_result,
    })


@require_POST
@role_required('ADMIN', 'OPERADOR', 'GESTOR_ADUANAL', 'LOGISTICA')
def sincronizar_tracking_contenedor(request, pk):
    contenedor = get_object_or_404(Contenedor, pk=pk, archivado=False)
    session_key = f'tracking_result_{pk}'
    request.session.pop(session_key, None)
    try:
        resultado = actualizar_contenedor(contenedor)
    except requests.RequestException:
        log.exception('Error de red sincronizando tracking para %s.', contenedor.numero_contenedor)
        messages.error(request, 'No se pudo conectar con el proveedor de tracking.')
        return redirect('contenedor_detalle', pk=pk)

    if resultado.get('ok'):
        request.session[session_key] = resultado
    else:
        reason = resultado.get('reason')
        error_messages = {
            'adapter_not_configured': 'El token de Terminal49 no está configurado.',
            'rate_limited': 'Espera un minuto antes de volver a sincronizar este contenedor.',
            'provider_error': 'Terminal49 no pudo completar la consulta. Revisa los logs.',
            'persistence_or_notification_error': (
                'No se pudo guardar la actualización o procesar la notificación. Revisa los logs.'
            ),
        }
        messages.error(
            request,
            error_messages.get(reason, 'No se pudo consultar el tracking. Revisa los logs.'),
        )
    return redirect('contenedor_detalle', pk=pk)


@role_required('ADMIN', 'OPERADOR')
def nuevo_contenedor(request):
    form = ContenedorForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            contenedor = form.save(commit=False)
            contenedor.estado = 'TRANSITO'
            contenedor.save()
            fecha_vencimiento = contenedor.fecha_vencimiento_saldo()
            deposito = (contenedor.valor_factura_usd * Decimal('0.3')).quantize(
                Decimal('0.01'),
            )
            for tipo, monto in (
                ('DEPOSITO', deposito),
                ('SALDO', contenedor.valor_factura_usd - deposito),
            ):
                Pago.objects.create(
                    contenedor=contenedor,
                    tipo=tipo,
                    estado='PENDIENTE',
                    monto_usd=monto,
                    fecha_vencimiento=fecha_vencimiento,
                    creado_por=request.user.username,
                )
        messages.success(
            request,
            f'Contenedor {contenedor.numero_contenedor} creado con 2 pagos pendientes.',
        )
        return redirect('contenedor_detalle', pk=contenedor.pk)
    return render(request, 'contenedores/edit.html', {'form': form, 'es_nuevo': True})


@role_required('ADMIN', 'OPERADOR')
def editar_contenedor(request, pk):
    contenedor = get_object_or_404(Contenedor, pk=pk)
    form = ContenedorForm(request.POST or None, instance=contenedor)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Contenedor actualizado.')
        return redirect('contenedor_detalle', pk=contenedor.pk)
    return render(request, 'contenedores/edit.html', {
        'form': form, 'contenedor': contenedor,
    })


@role_required('ADMIN', 'OPERADOR')
def archivar_contenedor(request, pk):
    contenedor = get_object_or_404(Contenedor, pk=pk)
    contenedor.archivado = True
    contenedor.save(update_fields=['archivado', 'fecha_actualizacion'])
    messages.success(request, f'Contenedor {contenedor.numero_contenedor} archivado.')
    return redirect('contenedores_lista')


@role_required('ADMIN', 'OPERADOR')
def reactivar_contenedor(request, pk):
    contenedor = get_object_or_404(Contenedor, pk=pk)
    contenedor.archivado = False
    contenedor.save(update_fields=['archivado', 'fecha_actualizacion'])
    messages.success(request, f'Contenedor {contenedor.numero_contenedor} reactivado.')
    return redirect('contenedores_lista')
