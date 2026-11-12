"""JSON endpoints para el frontend (command palette, autosave, etc.)."""
import json

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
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
    Acepta: swb, precinto, numero_manifiesto.
    """
    try:
        cont = Contenedor.objects.get(pk=pk, archivado=False)
    except Contenedor.DoesNotExist:
        return JsonResponse({'ok': False, 'error': 'No encontrado'}, status=404)

    try:
        body = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'ok': False, 'error': 'JSON inválido'}, status=400)
    if not isinstance(body, dict):
        return JsonResponse({'ok': False, 'error': 'Se esperaba un objeto JSON.'}, status=400)

    campos = {'swb': 60, 'precinto': 60, 'numero_manifiesto': 60}
    desconocidos = set(body) - set(campos)
    if desconocidos:
        return JsonResponse({'ok': False, 'error': 'Campo no permitido.'}, status=400)
    cambios = 0
    for campo, valor in body.items():
        if not isinstance(valor, str) or len(valor.strip()) > campos[campo]:
            return JsonResponse({'ok': False, 'error': f'Valor inválido para {campo}.'}, status=400)
        setattr(cont, campo, valor.strip())
        cambios += 1

    if cambios:
        cont.save(update_fields=list(body) + ['fecha_actualizacion'])

    # Auto-transición si se registra manifiesto
    if cont.numero_manifiesto and cont.estado == 'ARRIBADO':
        cont.transicionar_a('MANIFESTADO', usuario=request.user.username)

    return JsonResponse({'ok': True, 'data': {
        'swb': cont.swb, 'precinto': cont.precinto,
        'numero_manifiesto': cont.numero_manifiesto,
        'estado': cont.estado,
    }})
