"""JSON endpoints para el frontend (command palette, autosave, etc.)."""
import json
from decimal import Decimal, InvalidOperation

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_POST

from core.decorators import role_required
from core.models import Cliente, Contenedor, Orden, Proveedor
from core.services.notificaciones import obtener_notificaciones


@login_required
@require_GET
def command_palette_search(request):
    q = request.GET.get('q', '').strip()
    if not q or len(q) < 2:
        return JsonResponse({'ok': True, 'data': []})

    results = []

    for c in Contenedor.objects.filter(
        Q(numero_contenedor__icontains=q) | Q(bl__icontains=q) | Q(swb__icontains=q),
        archivado=False,
    )[:5]:
        results.append({
            'tipo': 'contenedor', 'id': c.id,
            'titulo': c.numero_contenedor, 'subtitulo': c.orden.numero,
        })

    for o in Orden.objects.filter(numero__icontains=q)[:3]:
        results.append({'tipo': 'orden', 'id': o.id, 'titulo': o.numero, 'subtitulo': o.proveedor.nombre})

    for p in Proveedor.objects.filter(nombre__icontains=q)[:3]:
        results.append({'tipo': 'proveedor', 'id': p.id, 'titulo': p.nombre, 'subtitulo': 'Proveedor'})

    for cl in Cliente.objects.filter(nombre__icontains=q)[:3]:
        results.append({'tipo': 'cliente', 'id': cl.id, 'titulo': cl.nombre, 'subtitulo': 'Cliente'})

    return JsonResponse({'ok': True, 'data': results})


@login_required
@require_GET
def notificaciones(request):
    return JsonResponse({'ok': True, 'data': obtener_notificaciones()})


@require_POST
@role_required('ADMIN', 'OPERADOR', 'GESTOR_ADUANAL', 'LOGISTICA')
def logistica_autosave(request, pk):
    """
    Autosave inline para el inbox de logística.
    Acepta: datos rápidos de logística y estado/notas de documentos.
    """
    try:
        cont = Contenedor.objects.get(pk=pk, archivado=False)
    except Contenedor.DoesNotExist:
        return JsonResponse({'ok': False, 'error': 'No encontrado'}, status=404)

    try:
        body = json.loads(request.body or '{}')
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'ok': False, 'error': 'JSON inválido'}, status=400)
    if not isinstance(body, dict):
        return JsonResponse({'ok': False, 'error': 'Se esperaba un objeto JSON.'}, status=400)

    campos_texto = {
        'swb': 60,
        'precinto': 60,
        'numero_manifiesto': 60,
        'fact_act': 50,
        'formato_cajas': 100,
        'documentos_faltantes_nota': 10000,
    }
    campos_fecha = {'eta_actual'}
    campos_numericos = {
        'cantidad_cajas': ('integer', 10, 0),
        'peso': ('decimal', 12, 2),
        'precio_venta_usd': ('decimal', 14, 2),
        'deposito_a_pagar': ('decimal', 14, 2),
        'pagado_excel': ('decimal', 14, 2),
        'pago_liquidar': ('decimal', 14, 2),
    }
    permitidos = (
        set(campos_texto) | campos_fecha | set(campos_numericos)
        | {'documentos_completos'}
    )
    desconocidos = set(body) - permitidos
    if 'documentos_completos' in body and not isinstance(body['documentos_completos'], bool):
        return JsonResponse(
            {'ok': False, 'error': 'Valor inválido para documentos_completos.'},
            status=400,
        )
    if desconocidos:
        return JsonResponse({'ok': False, 'error': 'Campo no permitido.'}, status=400)
    cambios = 0
    for campo, valor in body.items():
        if campo == 'documentos_completos':
            cont.documentos_completos = valor
            cambios += 1
            continue
        if campo in campos_fecha:
            parsed = None if valor in (None, '') else (
                parse_date(valor) if isinstance(valor, str) else None
            )
            if valor not in (None, '') and parsed is None:
                return JsonResponse(
                    {'ok': False, 'error': f'Valor inválido para {campo}.'},
                    status=400,
                )
            setattr(cont, campo, parsed)
            cambios += 1
            continue
        if campo in campos_texto:
            if not isinstance(valor, str) or len(valor.strip()) > campos_texto[campo]:
                return JsonResponse(
                    {'ok': False, 'error': f'Valor inválido para {campo}.'},
                    status=400,
                )
            parsed = valor.strip()
        else:
            kind, max_digits, decimal_places = campos_numericos[campo]
            if valor is None or valor == '':
                parsed = (
                    None if campo in ('cantidad_cajas', 'peso', 'precio_venta_usd')
                    else Decimal('0')
                )
            else:
                try:
                    if isinstance(valor, bool) or not isinstance(valor, (str, int, float)):
                        raise InvalidOperation
                    parsed = Decimal(str(valor))
                    if not parsed.is_finite() or parsed < 0:
                        raise InvalidOperation
                    if kind == 'integer':
                        if parsed != parsed.to_integral_value() or parsed > 2147483647:
                            raise InvalidOperation
                        parsed = int(parsed)
                    else:
                        scale = max(0, -parsed.as_tuple().exponent)
                        integer_digits = max(0, parsed.adjusted() + 1) if parsed else 0
                        if (
                            scale > decimal_places
                            or integer_digits > max_digits - decimal_places
                        ):
                            raise InvalidOperation
                except (InvalidOperation, ValueError):
                    return JsonResponse(
                        {'ok': False, 'error': f'Valor inválido para {campo}.'},
                        status=400,
                    )
        setattr(cont, campo, parsed)
        cambios += 1

    if cambios:
        update_fields = set(body)
        if cont.documentos_completos:
            cont.documentos_faltantes_nota = ''
            update_fields.add('documentos_faltantes_nota')
        cont.editado_manualmente = True
        cont.save(update_fields=update_fields | {'editado_manualmente', 'fecha_actualizacion'})

    # Auto-transición si se registra manifiesto
    if cont.numero_manifiesto and cont.estado == 'ARRIBADO':
        cont.transicionar_a('MANIFESTADO', usuario=request.user.username)

    return JsonResponse({'ok': True, 'data': {
        'swb': cont.swb, 'precinto': cont.precinto,
        'numero_manifiesto': cont.numero_manifiesto,
        'eta_actual': cont.eta_actual.isoformat() if cont.eta_actual else '',
        'documentos_completos': cont.documentos_completos,
        'documentos_faltantes_nota': cont.documentos_faltantes_nota,
        'estado': cont.estado,
    }})
