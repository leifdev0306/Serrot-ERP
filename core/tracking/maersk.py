"""Adapter Maersk."""
import os
from datetime import date, timedelta

import requests

from .base import CarrierAdapter, TrackingResult


class MaerskAdapter(CarrierAdapter):
    code = 'MAERSK'
    TIMEOUT = 15

    def fetch(self, contenedor) -> TrackingResult:
        url = os.environ.get('MAERSK_TRACKING_URL')
        data = {}
        if url:
            response = requests.get(
                url,
                params={'container': contenedor.numero_contenedor},
                timeout=self.TIMEOUT,
            )
            response.raise_for_status()
            data = response.json()
        eta = None
        if data.get('eta'):
            try:
                eta = date.fromisoformat(data['eta'][:10])
            except (TypeError, ValueError):
                eta = None
        if eta is None and contenedor.fecha_zarpe:
            eta = contenedor.fecha_zarpe + timedelta(days=18)
        return TrackingResult(eta, bool(data.get('arrived')), data or {'source': 'simulated'})
