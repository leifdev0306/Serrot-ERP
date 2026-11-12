"""Notificaciones de pagos pendientes para el dashboard y el navbar."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from core.models import Pago


def obtener_notificaciones(limite: int = 10) -> dict:
    hoy = timezone.localdate()
    ventana = hoy + timedelta(days=14)
    pendientes = Pago.objects.filter(
        estado='PENDIENTE',
        contenedor__archivado=False,
        fecha_vencimiento__isnull=False,
        fecha_vencimiento__lte=ventana,
    ).select_related('contenedor').order_by('fecha_vencimiento', 'id')

    total = pendientes.count()
    vencidos = pendientes.filter(fecha_vencimiento__lt=hoy).count()
    items = []
    for pago in pendientes[:limite]:
        vencimiento = pago.fecha_vencimiento
        severidad = 'danger' if vencimiento < hoy else 'warning'
        contenedor = pago.contenedor
        items.append({
            'id': pago.pk,
            'titulo': 'Pago vencido' if severidad == 'danger' else 'Pago próximo',
            'mensaje': (
                f'{contenedor.numero_contenedor}: {pago.get_tipo_display()} '
                f'· ${pago.monto_usd} · vence {vencimiento:%d/%m/%Y}'
            ),
            'severidad': severidad,
            'fecha_vencimiento': vencimiento.isoformat(),
            'accion': {
                'url': f'{reverse("pago_nuevo")}?contenedor={contenedor.pk}',
                'label': 'Pagar',
            },
        })

    return {
        'items': items,
        'total': total,
        'danger': vencidos,
    }
