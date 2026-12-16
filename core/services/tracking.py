"""Aplica al contenedor la información devuelta por su adapter."""
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from core.models import Contenedor
from core.tracking import get_adapter, should_fetch
from core.tracking.terminal49 import Terminal49APIError

log = logging.getLogger(__name__)


def actualizar_contenedor(contenedor: Contenedor) -> dict:
    estado_anterior = contenedor.estado
    eta_anterior = contenedor.eta_actual
    try:
        adapter = get_adapter(contenedor.naviera)
    except RuntimeError as exc:
        log.error('Tracking no configurado para %s: %s', contenedor.numero_contenedor, exc)
        return {'ok': False, 'reason': 'adapter_not_configured'}
    if adapter is None:
        return {'ok': False, 'reason': 'no_adapter'}
    if not should_fetch(contenedor.naviera, contenedor.numero_contenedor):
        return {'ok': False, 'reason': 'rate_limited'}

    try:
        result = adapter.fetch(contenedor)
    except Terminal49APIError as exc:
        log.error('Error de tracking Terminal49 para %s: %s', contenedor.numero_contenedor, exc)
        return {'ok': False, 'reason': 'provider_error'}
    arribo_aplicado = result.arribado and contenedor.estado == 'TRANSITO'
    cambios = []
    try:
        with transaction.atomic():
            changes = []
            if result.eta and eta_anterior != result.eta:
                contenedor.eta_actual = result.eta
                changes.append('eta_actual')
                cambios.append(
                    f'ETA actualizada: {eta_anterior or "—"} → {result.eta}'
                )
            contenedor.tracking_raw = result.raw
            contenedor.tracking_actualizado = timezone.now()
            changes.extend(['tracking_raw', 'tracking_actualizado'])
            if arribo_aplicado:
                contenedor.transicionar_a('ARRIBADO')
                cambios.append('Estado actualizado: TRANSITO → ARRIBADO')
            contenedor.save(
                update_fields=list(dict.fromkeys(changes + ['fecha_actualizacion']))
            )
            if arribo_aplicado:
                notificar_arribo(contenedor)
    except Exception:
        log.exception(
            'No se pudo guardar el tracking o notificar el arribo de %s.',
            contenedor.numero_contenedor,
        )
        return {'ok': False, 'reason': 'persistence_or_notification_error'}

    raw_response = result.raw if isinstance(result.raw, dict) else {}
    tracking_status = raw_response.get('tracking_request')
    recien_creado = (
        raw_response.get('source') == 'terminal49'
        and bool(raw_response.get('tracking_request_id'))
        and tracking_status != 'already_exists'
    )
    return {
        'ok': True,
        'cambios': cambios,
        'recien_creado': recien_creado,
        'ya_existia': tracking_status == 'already_exists',
        'eta_anterior': eta_anterior.isoformat() if eta_anterior else None,
        'eta_nueva': contenedor.eta_actual.isoformat() if contenedor.eta_actual else None,
        'estado_anterior': estado_anterior,
        'estado_nuevo': contenedor.estado,
        'estado_anterior_label': dict(Contenedor.ESTADOS).get(
            estado_anterior, estado_anterior,
        ),
        'estado_nuevo_label': contenedor.get_estado_display(),
        'arribo_aplicado': arribo_aplicado,
        'raw_response': raw_response,
    }


def notificar_arribo(contenedor: Contenedor):
    destinatarios = settings.NOTIFICACION_ARRIBO_EMAILS
    if not destinatarios:
        log.warning('NOTIFICACION_ARRIBO_EMAILS vacío; no se envía correo.')
        return

    asunto = f'[SERROT] Contenedor {contenedor.numero_contenedor} ha arribado'
    cuerpo = (
        f'El contenedor {contenedor.numero_contenedor} ha arribado.\n\n'
        f'Orden: {contenedor.numero_orden_completa}\n'
        f'Proveedor: {contenedor.proveedor.nombre}\n'
        f'Naviera: {contenedor.naviera.nombre if contenedor.naviera else "S/N"}\n'
        f'ETA registrada: {contenedor.eta_actual or "—"}\n'
        f'Estado actual: {contenedor.get_estado_display()}\n\n'
        'Acción recomendada: registrar el manifiesto y coordinar la nacionalización.\n\n'
        '— SERROT ERP'
    )
    send_mail(
        subject=asunto,
        message=cuerpo,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=destinatarios,
        fail_silently=False,
    )
    log.info(
        'Email de arribo enviado para %s a %s',
        contenedor.numero_contenedor,
        destinatarios,
    )
