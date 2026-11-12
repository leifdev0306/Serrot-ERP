"""Vistas para administrar créditos de proveedores."""
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import urlencode

from core.decorators import role_required
from core.models import Credito, Proveedor


@login_required
def creditos_list(request):
    qs = Credito.objects.select_related('proveedor').order_by('-activo', '-fecha_apertura')
    page_obj = Paginator(qs, 12).get_page(request.GET.get('page'))
    extra_qs = urlencode({key: value for key, value in request.GET.items() if key != 'page'})
    return render(request, 'creditos/list.html', {
        'page_obj': page_obj,
        'extra_qs': f'{extra_qs}&' if extra_qs else '',
        'proveedores': Proveedor.objects.filter(activo=True),
    })


@login_required
def credito_detalle(request, pk):
    credito = get_object_or_404(Credito.objects.select_related('proveedor'), pk=pk)
    return render(request, 'creditos/detail.html', {
        'credito': credito,
        'movimientos': credito.movimientos.order_by('-fecha_creacion')[:50],
    })


@role_required('ADMIN', 'CONTADOR')
def credito_crear(request):
    if request.method != 'POST':
        return redirect('creditos_list')
    try:
        proveedor = get_object_or_404(
            Proveedor, pk=int(request.POST['proveedor_id']), activo=True,
        )
        monto = Decimal(request.POST['monto_otorgado'])
        if monto <= 0:
            raise ValueError('El monto debe ser positivo.')
        fecha_apertura = request.POST.get('fecha_apertura') or timezone.localdate()
        Credito.objects.create(
            proveedor=proveedor,
            monto_otorgado=monto,
            fecha_apertura=fecha_apertura,
            notas=request.POST.get('notas', ''),
        )
    except (KeyError, ValueError, InvalidOperation) as exc:
        messages.error(request, f'No se pudo crear el crédito: {exc}')
    else:
        messages.success(request, 'Crédito creado.')
    return redirect('creditos_list')
