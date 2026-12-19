"""CRUD y vistas de contenedores."""
import logging
from decimal import Decimal

import requests
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from core.decorators import role_required
from core.forms import ContenedorForm
from core.models import (
    Contenedor, Incidencia, Naviera, Orden, Pago, PrecioHistorial,
    Producto, Proveedor, SaldoAFavor,
)
from core.services.tracking import actualizar_contenedor

log = logging.getLogger(__name__)


def _es_admin(user):
    """Devuelve True si el usuario es administrador (rol ADMIN o superuser/staff)."""
    if not user.is_authenticated:
        return False
    if user.is_superuser or user.is_staff:
        return True
    if hasattr(user, 'perfil'):
        rol = getattr(user.perfil, 'rol', None)
        if rol == 'ADMIN':
            return True
    if getattr(user, 'rol', None) == 'ADMIN':
        return True
    return user.groups.filter(name='ADMIN').exists()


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
        'puede_eliminar_contenedores': _es_admin(request.user),
        **filter_counts,
    })


@login_required
def detalle_contenedor(request, pk):
    c = get_object_or_404(
        Contenedor.objects.select_related(
            'orden', 'proveedor', 'naviera', 'producto', 'cliente_final',
        ),
        pk=pk,
    )
    pagos = c.pagos.order_by('-fecha_creacion')
    incidencias = c.incidencias.order_by('-fecha_creacion')
    historial_precios = c.precios_historial.order_by('-fecha_creacion')[:20]
    tracking_result = request.session.pop(f'tracking_result_{pk}', None)
    datos_excel = c.datos_excel or {}
    columnas_excel = [
        item for item in datos_excel.get('columnas_originales', [])
        if isinstance(item, dict) and str(item.get('valor', '')).strip()
    ]

    return render(request, 'contenedores/detail.html', {
        'contenedor': c,
        'pagos': pagos,
        'incidencias': incidencias,
        'historial_precios': historial_precios,
        'tracking_result': tracking_result,
        'es_admin': _es_admin(request.user),
        'columnas_excel': columnas_excel,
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


@require_POST
@login_required
def eliminar_contenedores(request):
    """Elimina contenedores y sus pagos/órdenes asociados. Solo administradores."""
    if not _es_admin(request.user):
        messages.error(request, 'Solo los administradores pueden eliminar contenedores.')
        return redirect('contenedores_lista')

    ids = [i for i in request.POST.getlist('contenedores') if str(i).isdigit()]
    next_url = request.POST.get('next', '')
    if next_url.startswith('/') and not next_url.startswith('//'):
        redirect_target = next_url
    else:
        redirect_target = 'contenedores_lista'

    if not ids:
        messages.warning(request, 'No seleccionaste ningún contenedor para eliminar.')
        return redirect(redirect_target)

    pagos_count = 0
    ordenes_count = 0

    try:
        with transaction.atomic():
            qs = Contenedor.objects.filter(pk__in=ids, archivado=False)
            count = qs.count()
            if count == 0:
                messages.warning(
                    request,
                    'Los contenedores seleccionados ya no existen o están archivados.',
                )
                return redirect(redirect_target)

            numeros = list(qs.values_list('numero_contenedor', flat=True)[:5])

            # Guardar IDs de órdenes antes de eliminar los contenedores
            orden_ids = list(
                qs.exclude(orden_id__isnull=True)
                .values_list('orden_id', flat=True)
                .distinct()
            )

            # ── Eliminar pagos asociados ──
            # Pago.contenedor tiene SET_NULL, por lo que hay que borrarlos explícitamente.
            pagos_qs = Pago.objects.filter(contenedor_id__in=ids)
            pagos_count = pagos_qs.count()

            if pagos_count:
                # Desvincular SaldoAFavor que apunte a estos pagos
                try:
                    SaldoAFavor.objects.filter(
                        pago_origen__in=pagos_qs,
                    ).update(pago_origen=None)
                except Exception:
                    # Si no admite NULL, borrar los SaldoAFavor que los referencian
                    SaldoAFavor.objects.filter(pago_origen__in=pagos_qs).delete()

                # Desvincular MovimientoCaja (import inline por si no existe en tu modelo)
                try:
                    from core.models import MovimientoCaja
                    MovimientoCaja.objects.filter(pago__in=pagos_qs).update(pago=None)
                except Exception:
                    pass

                pagos_qs.delete()

            # ── Eliminar contenedores ──
            qs.delete()

            # ── Eliminar órdenes que quedaron sin contenedores ──
            for orden in Orden.objects.filter(pk__in=orden_ids):
                if not orden.contenedores.exists():
                    orden.delete()
                    ordenes_count += 1

    except ProtectedError as exc:
        messages.error(
            request,
            f'No se pudieron eliminar los contenedores porque tienen registros '
            f'asociados protegidos: {exc}',
        )
        return redirect(redirect_target)

    parts = [f'{count} contenedor(es)']
    if pagos_count:
        parts.append(f'{pagos_count} pago(s)')
    if ordenes_count:
        parts.append(f'{ordenes_count} orden(es)')

    extra = f" ({', '.join(numeros)}{'...' if count > 5 else ''})"
    messages.success(request, f'Se eliminaron {", ".join(parts)}{extra}.')
    return redirect(redirect_target)