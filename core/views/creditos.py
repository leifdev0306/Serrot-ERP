"""Vistas para consultar la línea principal de crédito."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import urlencode

from core.decorators import role_required
from core.models import Credito


@login_required
def creditos_list(request):
    principal = Credito.obtener_linea_principal()
    qs = Credito.objects.filter(pk=principal.pk).select_related('proveedor')
    page_obj = Paginator(qs, 12).get_page(request.GET.get('page'))
    extra_qs = urlencode({key: value for key, value in request.GET.items() if key != 'page'})
    return render(request, 'creditos/list.html', {
        'page_obj': page_obj,
        'extra_qs': f'{extra_qs}&' if extra_qs else '',
    })


@login_required
def credito_detalle(request, pk):
    credito = get_object_or_404(
        Credito.objects.select_related('proveedor'),
        pk=pk,
        es_principal=True,
    )
    return render(request, 'creditos/detail.html', {
        'credito': credito,
        'movimientos': credito.movimientos.order_by('-fecha_creacion')[:50],
    })


@role_required('ADMIN', 'CONTADOR')
def credito_crear(request):
    if request.method == 'POST':
        messages.error(
            request,
            'La línea de crédito es única y fija en €200.000; no se pueden crear otras.',
        )
    return redirect('creditos_list')
