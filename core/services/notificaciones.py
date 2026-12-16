from datetime import timedelta
from decimal import Decimal
from django.conf import settings
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone
from core.models import Contenedor, CierreCaja, CuentaEmpresa, Pago


def _saldo_caja_total() -> Decimal:
    return sum((c.saldo_actual() for c in CuentaEmpresa.objects.filter(activa=True)), Decimal('0'))


def generar_notificaciones(usuario=None) -> list[dict]:
    hoy = timezone.localdate()
    notifs = []

    saldo_caja = _saldo_caja_total()
    if saldo_caja < 0:
        notifs.append({
            'tipo': 'caja', 'severidad': 'danger',
            'titulo': 'Caja en negativo',
            'mensaje': f'Saldo actual: ${saldo_caja:.2f}',
            'accion': {'label': 'Ir a Caja', 'url': reverse('caja_lista')},
        })

    pagos_vencidos = Pago.objects.filter(
        estado='PENDIENTE', fecha_vencimiento__lt=hoy, contenedor__archivado=False,
        contenedor__eta_actual__gt=settings.ETA_MINIMA_CONTENEDORES,
    ).select_related('contenedor').order_by('fecha_vencimiento')[:5]
    for p in pagos_vencidos:
        dias = (hoy - p.fecha_vencimiento).days
        notifs.append({
            'tipo': 'pago_vencido', 'severidad': 'danger',
            'titulo': f'Pago vencido ({dias}d): {p.contenedor.numero_contenedor if p.contenedor else "—"}',
            'mensaje': f'{p.get_tipo_display()} · ${p.monto_usd}',
            'accion': {
                'label': 'Pagar',
                'url': f'{reverse("pago_nuevo")}?contenedor={p.contenedor_id}',
            },
        })

    pagos_proximos = Pago.objects.filter(
        estado='PENDIENTE', fecha_vencimiento__gte=hoy, fecha_vencimiento__lte=hoy + timedelta(days=3),
        contenedor__archivado=False,
        contenedor__eta_actual__gt=settings.ETA_MINIMA_CONTENEDORES,
    ).select_related('contenedor').order_by('fecha_vencimiento')[:5]
    for p in pagos_proximos:
        dias = (p.fecha_vencimiento - hoy).days
        notifs.append({
            'tipo': 'pago_vencido', 'severidad': 'warning',
            'titulo': f'Pago por vencer ({dias}d): {p.contenedor.numero_contenedor if p.contenedor else "—"}',
            'mensaje': f'{p.get_tipo_display()} · ${p.monto_usd}',
            'accion': {
                'label': 'Pagar',
                'url': f'{reverse("pago_nuevo")}?contenedor={p.contenedor_id}',
            },
        })

    arribos = Contenedor.objects.filter(
        archivado=False, estado='TRANSITO', eta_actual__gte=hoy, eta_actual__lte=hoy + timedelta(days=7),
    ).order_by('eta_actual')[:5]
    for c in arribos:
        dias = (c.eta_actual - hoy).days
        notifs.append({
            'tipo': 'arribo', 'severidad': 'info',
            'titulo': f'Arribo en {dias}d: {c.numero_contenedor}',
            'mensaje': f'Proveedor: {c.proveedor.nombre}',
            'accion': {'label': 'Ver', 'url': reverse('contenedor_detalle', args=[c.id])},
        })

    sin_swb = Contenedor.objects.filter(archivado=False, swb='', estado__in=['TRANSITO', 'ARRIBADO']).count()
    if sin_swb > 0:
        notifs.append({
            'tipo': 'logistica', 'severidad': 'warning',
            'titulo': f'{sin_swb} contenedor(es) sin SWB',
            'mensaje': 'Se requiere registrar SWB',
            'accion': {'label': 'Logística', 'url': reverse('logistica_inbox') + '?filtro=sin_swb'},
        })

    if not CierreCaja.objects.filter(fecha=hoy).exists():
        notifs.append({
            'tipo': 'cierre', 'severidad': 'info',
            'titulo': 'Cierre de caja pendiente',
            'mensaje': 'Registra el cierre del día',
            'accion': {'label': 'Cerrar', 'url': reverse('caja_cierres')},
        })

    detenidos = Contenedor.objects.filter(archivado=False, estado='DETENIDO').count()
    if detenidos > 0:
        notifs.append({
            'tipo': 'logistica', 'severidad': 'danger',
            'titulo': f'{detenidos} contenedor(es) detenido(s)',
            'mensaje': 'Resolver incidencias',
            'accion': {'label': 'Incidencias', 'url': reverse('incidencias_list')},
        })

    return notifs


def resumen_notificaciones(usuario=None) -> dict:
    notifs = generar_notificaciones(usuario)
    return {
        'total': len(notifs),
        'danger': sum(1 for n in notifs if n['severidad'] == 'danger'),
        'warning': sum(1 for n in notifs if n['severidad'] == 'warning'),
        'info': sum(1 for n in notifs if n['severidad'] == 'info'),
        'items': notifs,
    }

# Alias para compatibilidad con dashboard.py
def obtener_notificaciones(usuario=None) -> list[dict]:
    return generar_notificaciones(usuario)