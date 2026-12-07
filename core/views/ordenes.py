"""Vistas para listar, crear y ver órdenes."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import urlencode

from core.decorators import role_required
from core.models import Orden, Proveedor


@login_required
def ordenes_list(request):
    qs = Orden.objects.select_related('proveedor').order_by('-fecha', '-id')
    estado = request.GET.get('estado', '')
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
    filter_counts = qs.aggregate(
        total_todas=Count('pk'),
        total_abiertas=Count('pk', filter=Q(estado='ABIERTA')),
        total_en_curso=Count('pk', filter=Q(estado='EN_CURSO')),
        total_cerradas=Count('pk', filter=Q(estado='CERRADA')),
    )
    if estado:
        qs = qs.filter(estado=estado)
    page_obj = Paginator(qs, 20).get_page(request.GET.get('page'))
    extra_qs = urlencode({key: value for key, value in request.GET.items() if key != 'page'})
    return render(request, 'ordenes/list.html', {
        'page_obj': page_obj,
        'extra_qs': f'{extra_qs}&' if extra_qs else '',
        'estado_actual': estado,
        'proveedores': Proveedor.objects.filter(activo=True),
        'proveedor_actual': proveedor_id,
        **filter_counts,
    })


@login_required
def orden_detalle(request, pk):
    orden = get_object_or_404(Orden.objects.select_related('proveedor'), pk=pk)
    return render(request, 'ordenes/detail.html', {
        'orden': orden,
        'contenedores': orden.contenedores.filter(
            archivado=False,
        ).select_related('producto').order_by('-id'),
    })


@role_required('ADMIN', 'OPERADOR')
def orden_crear(request):
    proveedores = Proveedor.objects.filter(activo=True)
    if request.method == 'POST':
        numero = request.POST.get('numero', '').strip()
        try:
            proveedor = get_object_or_404(proveedores, pk=int(request.POST['proveedor_id']))
            if not numero:
                raise ValueError('El número de orden es obligatorio.')
            orden = Orden.objects.create(
                numero=numero,
                tipo=request.POST.get('tipo', 'BRASIL'),
                proveedor=proveedor,
                fecha=request.POST.get('fecha') or timezone.localdate(),
                notas=request.POST.get('notas', ''),
            )
        except (KeyError, ValueError) as exc:
            messages.error(request, f'No se pudo crear la orden: {exc}')
        else:
            messages.success(request, f'Orden {orden.numero} creada.')
            return redirect('ordenes_list')
    return render(request, 'ordenes/create.html', {'proveedores': proveedores})
