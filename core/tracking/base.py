"""Contrato común para adapters de tracking."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date


@dataclass
class TrackingResult:
    eta: date | None
    arribado: bool
    raw: dict


class CarrierAdapter(ABC):
    code = ''

    @abstractmethod
    def fetch(self, contenedor) -> TrackingResult:
        """Consulta el estado del contenedor en el proveedor de tracking."""
        raise NotImplementedError
