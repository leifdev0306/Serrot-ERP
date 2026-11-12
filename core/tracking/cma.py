"""Adapter CMA; usa el endpoint solo cuando está configurado."""
import os
from datetime import date, timedelta

import requests

from .base import CarrierAdapter, TrackingResult


class CMAAdapter(CarrierAdapter):
    code = 'CMA'
    TIMEOUT = 15

    def fetch(self, contenedor) -> TrackingResult:
        url = os.environ.get('CMA_TRACKING_URL')
        data = {}
        if url:
            response = requests.get(
                url,
                params={'container': contenedor.numero_contenedor},
                timeout=self.TIMEOUT,
                headers={'Accept': 'application/json'},
            )
            response.raise_for_status()
            data = response.json()
        if data.get('eta'):
            try:
                eta = date.fromisoformat(data['eta'][:10])
            except (TypeError, ValueError):
                eta = None
            return TrackingResult(eta, bool(data.get('arrived')), data)
        eta = contenedor.fecha_zarpe + timedelta(days=20) if contenedor.fecha_zarpe else None
        return TrackingResult(eta, False, {'source': 'simulated'})
