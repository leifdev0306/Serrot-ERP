"""Gestión de manifiestos de contenedores arribados."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import urlencode

from core.models import Contenedor


@login_required
def manifiestos_list(request):
    qs = Contenedor.objects.filter(
        archivado=False, estado='ARRIBADO',
    ).select_related('orden', 'proveedor', 'producto').order_by('-eta_actual')
    page_obj = Paginator(qs, 25).get_page(request.GET.get('page'))
    extra_qs = urlencode({key: value for key, value in request.GET.items() if key != 'page'})
    return render(request, 'manifiestos/list.html', {
        'page_obj': page_obj,
        'extra_qs': f'{extra_qs}&' if extra_qs else '',
    })


@login_required
def registrar_manifiesto(request, pk):
    contenedor = get_object_or_404(Contenedor, pk=pk)
    if request.method == 'POST':
        numero = request.POST.get('numero_manifiesto', '').strip()
        if not numero:
            messages.error(request, 'El número de manifiesto es obligatorio.')
            return redirect('manifiestos_list')
        if contenedor.estado != 'ARRIBADO' or not contenedor.puede_transicionar_a('MANIFESTADO'):
            messages.error(request, 'El contenedor no puede pasar a manifestado.')
            return redirect('manifiestos_list')
        contenedor.numero_manifiesto = numero
        contenedor.save(update_fields=['numero_manifiesto', 'fecha_actualizacion'])
        contenedor.transicionar_a('MANIFESTADO', usuario=request.user.username)
        messages.success(request, f'Contenedor {contenedor.numero_contenedor} manifestado.')
        return redirect('manifiestos_list')
    return redirect('manifiestos_list')
