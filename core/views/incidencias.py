"""Gestión de incidencias y detención de contenedores."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import urlencode

from core.decorators import role_required
from core.models import Contenedor, Incidencia


@login_required
def incidencias_list(request):
    qs = Incidencia.objects.select_related('contenedor').order_by('resuelta', '-fecha_creacion')
    page_obj = Paginator(qs, 25).get_page(request.GET.get('page'))
    extra_qs = urlencode({key: value for key, value in request.GET.items() if key != 'page'})
    return render(request, 'incidencias/list.html', {
        'page_obj': page_obj,
        'extra_qs': f'{extra_qs}&' if extra_qs else '',
    })


@role_required('ADMIN', 'OPERADOR', 'GESTOR_ADUANAL')
def detener_contenedor(request, pk):
    contenedor = get_object_or_404(Contenedor, pk=pk)
    if request.method == 'POST':
        descripcion = request.POST.get('descripcion', '').strip()
        if not descripcion:
            messages.error(request, 'La descripción es obligatoria.')
            return redirect('contenedor_detalle', pk=pk)
        if contenedor.estado == 'DETENIDO':
            messages.info(request, 'El contenedor ya está detenido.')
            return redirect('contenedor_detalle', pk=pk)
        Incidencia.objects.create(contenedor=contenedor, descripcion=descripcion)
        contenedor.transicionar_a('DETENIDO', usuario=request.user.username)
        messages.success(request, f'Contenedor {contenedor.numero_contenedor} detenido.')
    return redirect('contenedor_detalle', pk=pk)


@role_required('ADMIN', 'OPERADOR', 'GESTOR_ADUANAL')
def resolver_incidencia(request, pk):
    incidencia = get_object_or_404(Incidencia, pk=pk)
    if request.method == 'POST' and not incidencia.resuelta:
        incidencia.resuelta = True
        incidencia.fecha_resolucion = timezone.now()
        incidencia.resuelta_por = request.user.username
        incidencia.notas_resolucion = request.POST.get('notas', '')
        incidencia.save()
        contenedor = incidencia.contenedor
        if contenedor.estado == 'DETENIDO' and contenedor.estado_al_momento:
            contenedor.transicionar_a(
                contenedor.estado_al_momento, usuario=request.user.username,
            )
            messages.success(request, 'Incidencia resuelta y contenedor reactivado.')
        else:
            messages.info(request, 'Incidencia resuelta; el estado no requirió cambios.')
    return redirect('incidencias_list')
