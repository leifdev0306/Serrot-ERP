"""Inbox de logística con edición inline y completa."""
import json
from decimal import Decimal, InvalidOperation

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from core.decorators import role_required
from core.models import Contenedor


@login_required
def inbox_logistica(request):
    qs = Contenedor.objects.filter(archivado=False).select_related(
        'orden', 'proveedor', 'naviera', 'producto', 'cliente_final',
    ).order_by('-id')
    filtro = request.GET.get('filtro', '')
    if filtro == 'sin_swb':
        qs = qs.filter(swb='')
    elif filtro == 'sin_docs':
        qs = qs.filter(documentos_completos=False)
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
            | Q(orden__numero__icontains=query)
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
            'sin_docs': Contenedor.objects.filter(
                archivado=False, documentos_completos=False,
            ).count(),
            'sin_precinto': Contenedor.objects.filter(archivado=False, precinto='').count(),
            'sin_manifiesto': Contenedor.objects.filter(
                archivado=False, estado='ARRIBADO', numero_manifiesto='',
            ).count(),
        },
    })


@require_POST
@role_required('ADMIN', 'OPERADOR', 'GESTOR_ADUANAL', 'LOGISTICA')
def logistica_edit_full(request, pk):
    try:
        data = json.loads(request.body or '{}')
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'ok': False, 'error': 'JSON inválido.'}, status=400)
    if not isinstance(data, dict):
        return JsonResponse(
            {'ok': False, 'error': 'Se esperaba un objeto JSON.'}, status=400,
        )

    fields = {
        'swb': ('text', 60),
        'formato_cajas': ('text', 100),
        'cantidad_cajas': ('integer', 10),
        'peso': ('decimal', 12),
        'fact_act': ('text', 50),
        'deposito_a_pagar': ('decimal', 14),
        'pagado_excel': ('decimal', 14),
        'pago_liquidar': ('decimal', 14),
        'precio_venta_usd': ('decimal', 14),
        'documentos_completos': ('boolean', None),
        'documentos_faltantes_nota': ('text', 10000),
    }
    if set(data) - set(fields):
        return JsonResponse({'ok': False, 'error': 'Campo no permitido.'}, status=400)

    contenedor = get_object_or_404(Contenedor, pk=pk, archivado=False)
    for field, value in data.items():
        kind, limit = fields[field]
        if kind == 'text':
            if not isinstance(value, str) or len(value) > limit:
                return JsonResponse(
                    {'ok': False, 'error': f'Valor inválido para {field}.'}, status=400,
                )
            parsed = value.strip()
        elif kind == 'boolean':
            if not isinstance(value, bool):
                return JsonResponse(
                    {'ok': False, 'error': f'Valor inválido para {field}.'}, status=400,
                )
            parsed = value
        elif value in (None, ''):
            parsed = None if field in ('cantidad_cajas', 'peso', 'precio_venta_usd') else Decimal('0')
        else:
            try:
                parsed = Decimal(str(value))
                if not parsed.is_finite() or parsed < 0:
                    raise InvalidOperation
                if kind == 'integer':
                    if (
                        parsed != parsed.to_integral_value()
                        or parsed > 2147483647
                    ):
                        raise InvalidOperation
                    parsed = int(parsed)
                else:
                    decimal_places = max(0, -parsed.as_tuple().exponent)
                    integer_digits = max(0, parsed.adjusted() + 1) if parsed else 0
                    if decimal_places > 2 or integer_digits > limit - 2:
                        raise InvalidOperation
            except (InvalidOperation, ValueError):
                return JsonResponse(
                    {'ok': False, 'error': f'Valor inválido para {field}.'}, status=400,
                )
        setattr(contenedor, field, parsed)

    if 'documentos_completos' in data and contenedor.documentos_completos:
        contenedor.documentos_faltantes_nota = ''
    contenedor.editado_manualmente = True
    contenedor.save()
    return JsonResponse({'ok': True})
