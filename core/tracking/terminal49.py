"""Adapter de tracking para la API de Terminal49."""
import logging
import re
from datetime import date

import requests
from django.conf import settings

from .base import CarrierAdapter, TrackingResult

log = logging.getLogger(__name__)


class Terminal49APIError(RuntimeError):
    """Error de configuración o respuesta de la API de Terminal49."""


class Terminal49Adapter(CarrierAdapter):
    code = 'T49'
    BASE_URL = 'https://api.terminal49.com/v2'
    TIMEOUT = 20

    def __init__(self):
        self.token = settings.TRACKING.get('TERMINAL49_TOKEN', '')
        if not self.token:
            raise RuntimeError('TERMINAL49_API_TOKEN no está configurado.')

    def _headers(self):
        return {
            'Authorization': f'Token {self.token}',
            'Accept': 'application/vnd.api+json',
        }

    def fetch(self, contenedor) -> TrackingResult:
        number = contenedor.numero_contenedor.strip().upper()
        try:
            response = requests.get(
                f'{self.BASE_URL}/containers',
                params={
                    'filter[number]': number,
                    'include': 'shipment',
                    'page[size]': 50,
                },
                headers=self._headers(),
                timeout=self.TIMEOUT,
            )
            if response.status_code == 429:
                raise Terminal49APIError(
                    'Terminal49 rechazó la consulta por límite de solicitudes.'
                )
            response.raise_for_status()
            payload = response.json()
        except Terminal49APIError:
            raise
        except requests.RequestException as exc:
            status = getattr(getattr(exc, 'response', None), 'status_code', None)
            if status:
                raise Terminal49APIError(
                    f'Terminal49 respondió con HTTP {status}.'
                ) from exc
            raise Terminal49APIError('No se pudo conectar con Terminal49.') from exc
        except ValueError as exc:
            raise Terminal49APIError(
                'Terminal49 devolvió una respuesta JSON inválida.'
            ) from exc

        if not isinstance(payload, dict):
            raise Terminal49APIError('Terminal49 devolvió una respuesta inesperada.')

        containers = payload.get('data')
        if not isinstance(containers, list):
            raise Terminal49APIError('Terminal49 devolvió una lista de contenedores inválida.')
        container = self._find_container(containers, number)
        if container is None:
            return self._create_tracking(contenedor, number)
        return self._parse_container(container, payload.get('included', []))

    def _find_container(self, containers, number):
        if not isinstance(containers, list):
            return None
        target = self._normalize_number(number)
        for item in containers:
            attributes = item.get('attributes', {}) if isinstance(item, dict) else {}
            attributes = attributes if isinstance(attributes, dict) else {}
            if self._normalize_number(attributes.get('number', '')) == target:
                return item
        return None

    @staticmethod
    def _normalize_number(value):
        return re.sub(r'[^A-Z0-9]', '', str(value or '').upper())

    def _create_tracking(self, contenedor, number):
        scac = self._scac_for(contenedor)
        attributes = {
            'request_type': 'container',
            'request_number': number,
        }
        if scac:
            attributes['scac'] = scac
        else:
            attributes['auto_detect_vocc_scac'] = True
        payload = {
            'data': {
                'type': 'tracking_request',
                'attributes': attributes,
            }
        }
        headers = {
            **self._headers(),
            'Content-Type': 'application/vnd.api+json',
        }
        try:
            response = requests.post(
                f'{self.BASE_URL}/tracking_requests',
                json=payload,
                headers=headers,
                timeout=self.TIMEOUT,
            )
            if response.status_code == 429:
                raise Terminal49APIError(
                    'Terminal49 rechazó la solicitud de tracking por límite de solicitudes.'
                )
            if response.status_code == 422:
                try:
                    error_payload = response.json()
                    errors = (
                        error_payload.get('errors', [])
                        if isinstance(error_payload, dict) else []
                    )
                    if not isinstance(errors, list):
                        errors = []
                except ValueError:
                    errors = []
                if any(
                    isinstance(error, dict) and error.get('code') == 'duplicate'
                    for error in errors
                ):
                    return TrackingResult(
                        eta=None,
                        arribado=False,
                        raw={'source': 'terminal49', 'tracking_request': 'already_exists'},
                    )
            response.raise_for_status()
            result = response.json()
        except Terminal49APIError:
            raise
        except requests.RequestException as exc:
            status = getattr(getattr(exc, 'response', None), 'status_code', None)
            if status:
                raise Terminal49APIError(
                    f'Terminal49 respondió con HTTP {status} al crear el tracking.'
                ) from exc
            raise Terminal49APIError(
                'No se pudo crear el tracking en Terminal49.'
            ) from exc
        except ValueError as exc:
            raise Terminal49APIError(
                'Terminal49 devolvió una respuesta JSON inválida al crear el tracking.'
            ) from exc

        resource = result.get('data', {}) if isinstance(result, dict) else {}
        if not isinstance(resource, dict):
            raise Terminal49APIError(
                'Terminal49 devolvió una respuesta inesperada al crear el tracking.'
            )
        attributes = resource.get('attributes', {})
        attributes = attributes if isinstance(attributes, dict) else {}
        return TrackingResult(
            eta=None,
            arribado=False,
            raw={
                'source': 'terminal49',
                'tracking_request': attributes.get('status', 'created'),
                'tracking_request_id': resource.get('id'),
            },
        )

    @staticmethod
    def _scac_for(contenedor):
        naviera = contenedor.naviera
        if not naviera:
            return ''
        name = (naviera.nombre or '').upper()
        code = (naviera.codigo or '').upper()
        if 'CMA' in name or 'CMA' in code:
            return 'CMDU'
        if 'HAPAG' in name or 'HAPAG' in code:
            return 'HLCU'
        if 'CROWLEY' in name or 'CROWLEY' in code:
            return 'CLAM'
        return code if len(code) == 4 else ''

    def _parse_container(self, container, included):
        attributes = container.get('attributes', {})
        relationships = container.get('relationships', {})
        shipment_ref = relationships.get('shipment', {}).get('data') or {}
        shipment_id = shipment_ref.get('id')
        included = included if isinstance(included, list) else []
        shipment = next(
            (
                item for item in included
                if isinstance(item, dict)
                and item.get('type') == 'shipment'
                and (not shipment_id or item.get('id') == shipment_id)
            ),
            {},
        )
        shipment_attributes = shipment.get('attributes', {})
        shipment_attributes = (
            shipment_attributes if isinstance(shipment_attributes, dict) else {}
        )
        eta = self._parse_date(
            shipment_attributes.get('pod_eta_at')
            or shipment_attributes.get('destination_eta_at')
        )
        attributes = attributes if isinstance(attributes, dict) else {}
        status_value = attributes.get('current_status')
        status = status_value.lower() if isinstance(status_value, str) else ''
        arrived = bool(
            attributes.get('pod_arrived_at')
            or attributes.get('pod_discharged_at')
            or status in {
                'available', 'not_available', 'grounded', 'picked_up',
                'off_dock', 'delivered', 'dropped', 'empty_returned',
            }
        )
        return TrackingResult(
            eta=eta,
            arribado=arrived,
            raw={
                'source': 'terminal49',
                'container_id': container.get('id'),
                'container': attributes,
                'shipment_id': shipment.get('id'),
                'shipment': shipment_attributes,
            },
        )

    @staticmethod
    def _parse_date(value):
        if not isinstance(value, str) or not value:
            return None
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            log.warning('Terminal49 devolvió una fecha ETA inválida.')
            return None
