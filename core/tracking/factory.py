"""Factory de adapters y rate limit básico por contenedor."""
from datetime import datetime, timedelta, timezone

from .base import CarrierAdapter
from .maersk import MaerskAdapter
from .simulator import SimulatorAdapter
from .terminal49 import Terminal49Adapter

_ADAPTERS: dict[str, type[CarrierAdapter]] = {
    'MAERSK': MaerskAdapter,
    'SIM': SimulatorAdapter,
}
_TERMINAL49_CARRIERS = ('CMA', 'HAPAG', 'CROWLEY')
_LAST_FETCH: dict[str, datetime] = {}
_MIN_INTERVAL = timedelta(seconds=60)


def get_adapter(naviera) -> CarrierAdapter | None:
    if not naviera:
        return SimulatorAdapter()
    nombre = (naviera.nombre or '').upper()
    codigo = (naviera.codigo or '').upper()
    for carrier in _TERMINAL49_CARRIERS:
        if carrier in nombre or carrier in codigo:
            return Terminal49Adapter()
    adapter = _ADAPTERS.get(codigo)
    return adapter() if adapter else SimulatorAdapter()


def should_fetch(naviera, container_number: str = '') -> bool:
    code = (getattr(naviera, 'codigo', '') or 'SIM').upper()
    key = f'{code}:{container_number.upper()}' if container_number else code
    now = datetime.now(timezone.utc)
    last = _LAST_FETCH.get(key)
    if last and now - last < _MIN_INTERVAL:
        return False
    _LAST_FETCH[key] = now
    return True
