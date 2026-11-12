"""Inbox de logística con edición inline."""
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from django.utils.http import urlencode

from core.models import Contenedor


@login_required
def inbox_logistica(request):
    qs = Contenedor.objects.filter(archivado=False).select_related(
        'orden', 'proveedor', 'naviera',
    ).order_by('-id')
    filtro = request.GET.get('filtro', '')
    if filtro == 'sin_swb':
        qs = qs.filter(swb='')
    elif filtro == 'sin_precinto':
        qs = qs.filter(precinto='')
    elif filtro == 'sin_manifiesto':
        qs = qs.filter(numero_manifiesto='', estado='ARRIBADO')

    query = request.GET.get('q', '').strip()
    if query:
        qs = qs.filter(
            Q(numero_contenedor__icontains=query)
            | Q(bl__icontains=query)
            | Q(swb__icontains=query)
        )
    try:
        per_page = int(request.GET.get('per_page', 25))
    except ValueError:
        per_page = 25
    if per_page not in (25, 50, 100):
        per_page = 25

    page_obj = Paginator(qs, per_page).get_page(request.GET.get('page'))
    extra_qs = urlencode({key: value for key, value in request.GET.items() if key != 'page'})
    if extra_qs:
        extra_qs += '&'

    return render(request, 'logistica/inbox.html', {
        'page_obj': page_obj,
        'extra_qs': extra_qs,
        'filtro_actual': filtro,
        'q': query,
        'kpis': {
            'total': Contenedor.objects.filter(archivado=False).count(),
            'sin_swb': Contenedor.objects.filter(archivado=False, swb='').count(),
            'sin_precinto': Contenedor.objects.filter(archivado=False, precinto='').count(),
            'sin_manifiesto': Contenedor.objects.filter(
                archivado=False, estado='ARRIBADO', numero_manifiesto='',
            ).count(),
        },
    })
