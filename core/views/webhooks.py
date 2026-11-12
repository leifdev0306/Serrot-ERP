"""Webhook seguro de notificaciones de tracking de Terminal49."""
import hashlib
import hmac
import json
import logging
from datetime import date

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.models import Contenedor
from core.services.tracking import notificar_arribo

log = logging.getLogger(__name__)

_ARRIVAL_EVENTS = {
    'container.transport.vessel_arrived',
    'container.transport.vessel_berthed',
    'container.transport.vessel_discharged',
    'container.transport.available',
    'container.transport.full_out',
    'container.transport.delivered',
    'container.transport.empty_in',
}
_ETA_EVENTS = {
    'shipment.estimated.arrival',
    'container.transport.estimated.vessel_arrived',
    'container.transport.estimated.arrived_at_inland_destination',
}


def _valid_signature(body, signature, secret):
    digest = hmac.new(secret.encode('utf-8'), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature or '', digest)


def _as_date(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _attributes(resource):
    value = resource.get('attributes', {}) if isinstance(resource, dict) else {}
    return value if isinstance(value, dict) else {}


def _extract_updates(payload):
    primary = payload.get('data')
    primary = primary if isinstance(primary, dict) else {}
    primary_attributes = _attributes(primary)
    event_value = (
        primary_attributes.get('event')
        or primary_attributes.get('event_type')
        or payload.get('event_type')
        or ''
    )
    event = event_value.lower() if isinstance(event_value, str) else ''
    included = payload.get('included')
    included = included if isinstance(included, list) else []

    containers = [
        resource for resource in included
        if isinstance(resource, dict) and resource.get('type') == 'container'
    ]
    shipments = [
        resource for resource in included
        if isinstance(resource, dict) and resource.get('type') == 'shipment'
    ]
    bill_numbers = {
        str(_attributes(resource).get('bill_of_lading_number') or '').strip()
        for resource in shipments
    }
    numbers = {
        str(_attributes(resource).get('number') or '').strip()
        for resource in containers
    }

    for resource in included:
        if not isinstance(resource, dict) or resource.get('type') != 'tracking_request':
            continue
        attributes = _attributes(resource)
        if attributes.get('request_type') == 'container':
            request_number = str(attributes.get('request_number') or '').strip()
            if request_number:
                numbers.add(request_number)

    container_number = (
        payload.get('container_number')
        or primary_attributes.get('container_number')
    )
    if container_number:
        numbers.add(str(container_number).strip())
    numbers.discard('')
    bill_numbers.discard('')

    eta = None
    arrived = event in _ARRIVAL_EVENTS
    for resource in shipments:
        attributes = _attributes(resource)
        eta = eta or _as_date(
            attributes.get('pod_eta_at')
            or attributes.get('destination_eta_at')
        )
        arrived = arrived or bool(attributes.get('pod_ata_at'))
    for resource in containers:
        attributes = _attributes(resource)
        arrived = arrived or bool(
            attributes.get('pod_arrived_at') or attributes.get('pod_discharged_at')
        )

    if event in _ETA_EVENTS:
        for resource in included:
            if (
                isinstance(resource, dict)
                and resource.get('type') in {'estimated_event', 'transport_event'}
            ):
                attributes = _attributes(resource)
                eta = eta or _as_date(
                    attributes.get('estimated_timestamp')
                    or attributes.get('timestamp')
                )

    eta = eta or _as_date(
        payload.get('estimated_arrival')
        or primary_attributes.get('estimated_arrival')
        or primary_attributes.get('timestamp')
        or primary_attributes.get('estimated_timestamp')
    )
    return numbers, bill_numbers, eta, arrived, event


@csrf_exempt
@require_POST
def tracking_webhook(request):
    secret = settings.TRACKING.get('TERMINAL49_WEBHOOK_SECRET', '')
    if secret:
        signature = request.headers.get('X-T49-Webhook-Signature', '')
        if not _valid_signature(request.body, signature, secret):
            log.warning('Webhook Terminal49 rechazado: firma inválida.')
            return HttpResponse(status=401)
    elif not settings.DEBUG:
        log.error('Webhook Terminal49 no disponible: falta configurar el secreto.')
        return HttpResponse(status=503)

    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({'ok': False, 'error': 'JSON inválido'}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({'ok': False, 'error': 'Formato JSON inválido'}, status=400)

    numbers, bill_numbers, eta, arrived, event = _extract_updates(payload)
    if not numbers and not bill_numbers:
        return JsonResponse({'ok': True, 'skipped': True, 'reason': 'sin contenedor'})

    primary = payload.get('data')
    primary = primary if isinstance(primary, dict) else {}
    primary_attributes = _attributes(primary)
    notification_id = primary.get('id') or primary_attributes.get('id')
    targets = {}
    for number in numbers:
        contenedor = Contenedor.objects.filter(
            numero_contenedor__iexact=number,
            archivado=False,
        ).first()
        if contenedor:
            targets[contenedor.pk] = (contenedor, number)
    for bill_number in bill_numbers:
        for contenedor in Contenedor.objects.filter(
            bl__iexact=bill_number,
            archivado=False,
        ):
            targets[contenedor.pk] = (contenedor, bill_number)

    updated = 0
    for contenedor, reference in targets.values():
        raw = contenedor.tracking_raw if isinstance(contenedor.tracking_raw, dict) else {}
        previous_webhook = raw.get('last_webhook')
        previous_webhook = previous_webhook if isinstance(previous_webhook, dict) else {}
        if notification_id and previous_webhook.get('id') == notification_id:
            continue

        raw = dict(raw)
        raw['last_webhook'] = {'id': notification_id, 'event': event}
        changes = ['tracking_raw', 'tracking_actualizado', 'fecha_actualizacion']
        arrived_now = arrived and contenedor.estado == 'TRANSITO'
        try:
            with transaction.atomic():
                if eta and contenedor.eta_actual != eta:
                    contenedor.eta_actual = eta
                    changes.append('eta_actual')
                contenedor.tracking_raw = raw
                contenedor.tracking_actualizado = timezone.now()
                if arrived_now:
                    contenedor.transicionar_a('ARRIBADO')
                contenedor.save(update_fields=list(dict.fromkeys(changes)))
                if arrived_now:
                    notificar_arribo(contenedor)
        except Exception:
            log.exception('No se pudo procesar el webhook para %s.', reference)
            return HttpResponse(status=503)
        updated += 1

    return JsonResponse({'ok': True, 'updated': updated, 'arribo': arrived})
