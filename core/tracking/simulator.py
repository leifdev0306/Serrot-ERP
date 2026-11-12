"""Adapter local para desarrollo y pruebas."""
from datetime import date

from .base import CarrierAdapter, TrackingResult


class SimulatorAdapter(CarrierAdapter):
    code = 'SIM'

    def fetch(self, contenedor) -> TrackingResult:
        today = date.today()
        arrived = bool(contenedor.eta_actual and contenedor.eta_actual <= today)
        return TrackingResult(
            contenedor.eta_actual,
            arrived,
            {'source': 'simulator', 'hoy': today.isoformat()},
        )
