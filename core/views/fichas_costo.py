"""Cost-sheet, ONAT and administrator sale-price views."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.decorators import role_required
from core.forms.fichas_costo import (
    ControlFiscalONATForm, FichaCostoForm, PrecioVentaContenedorForm,
)
from core.models import Contenedor, ControlFiscalONAT
from core.services.fichas_costo import obtener_o_crear_ficha, sincronizar_metodo


@login_required
@role_required('ADMIN', 'OPERADOR', 'GESTOR_ADUANAL')
def control_onat_editar(request, pk):
    contenedor = get_object_or_404(Contenedor, pk=pk, archivado=False)
    control, _ = ControlFiscalONAT.objects.get_or_create(contenedor=contenedor)
    form = ControlFiscalONATForm(request.POST or None, instance=control)
    if request.method == 'POST' and form.is_valid():
        control = form.save(commit=False)
        control.actualizado_por = request.user.username
        control.save()
        messages.success(request, 'Control fiscal ONAT actualizado.')
        if control.cumple_requisitos:
            return redirect('ficha_costo_editar', pk=contenedor.pk)
        return redirect('contenedor_detalle', pk=contenedor.pk)
    return render(request, 'contenedores/control_onat.html', {
        'contenedor': contenedor, 'control': control, 'form': form,
    })


@login_required
@role_required('ADMIN', 'OPERADOR', 'GESTOR_ADUANAL')
def ficha_costo_editar(request, pk):
    contenedor = get_object_or_404(Contenedor, pk=pk, archivado=False)
    control, _ = ControlFiscalONAT.objects.get_or_create(contenedor=contenedor)
    if not control.cumple_requisitos:
        messages.warning(
            request,
            f'Completa los requisitos ONAT antes de la ficha de costos. '
            f'Motivo: {control.motivo_bloqueo or "requisitos no cumplidos."}',
        )
        return redirect('control_onat_editar', pk=pk)

    ficha = obtener_o_crear_ficha(
        contenedor, usuario=request.user.username,
    )
    form = FichaCostoForm(request.POST or None, instance=ficha)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            ficha = form.save(commit=False)
            ficha.editado_manualmente = True
            if not ficha.creado_por:
                ficha.creado_por = request.user.username
            ficha.save()
            sincronizar_metodo(contenedor, form.cleaned_data['metodo'])
        messages.success(request, 'Ficha de costos guardada correctamente.')
        return redirect('contenedor_detalle', pk=pk)

    return render(request, 'contenedores/ficha_costo.html', {
        'contenedor': contenedor,
        'ficha': ficha,
        'form': form,
        'control_onat': control,
    })


@login_required
@role_required('ADMIN')
def precios_contenedores(request):
    qs = Contenedor.objects.filter(archivado=False).select_related(
        'orden', 'proveedor', 'ficha_costo',
    ).order_by('-id')
    page_obj = Paginator(qs, 25).get_page(request.GET.get('page'))
    return render(request, 'contenedores/precios.html', {'page_obj': page_obj})


@login_required
@role_required('ADMIN')
@require_POST
def precio_contenedor_editar(request, pk):
    contenedor = get_object_or_404(Contenedor, pk=pk, archivado=False)
    form = PrecioVentaContenedorForm(request.POST or None)
    if form.is_valid():
        contenedor.precio_venta_usd = form.cleaned_data['precio_venta_usd']
        contenedor.save(update_fields=['precio_venta_usd', 'fecha_actualizacion'])
        messages.success(
            request,
            f'Precio de venta actualizado para {contenedor.numero_contenedor}.',
        )
    else:
        messages.error(request, 'El precio debe ser un valor válido no negativo.')
    return redirect('precios_contenedores')
