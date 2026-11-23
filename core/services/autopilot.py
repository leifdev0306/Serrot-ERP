"""
Autopilot — transiciones automáticas del contenedor.
"""
import logging
from datetime import timedelta
from django.utils import timezone
from core.models import Contenedor

log = logging.getLogger(__name__)


def autopilot_contenedor(contenedor: Contenedor, usuario: str = 'autopilot') -> dict:
    """
    Evalúa las reglas y aplica la transición más avanzada permitida.
    Retorna {'transicion': str|None, 'motivo': str}.
    """
    estado_original = contenedor.estado
    transicion = None
    motivo = ''

    if contenedor.estado == 'DETENIDO':
        return {'transicion': None, 'motivo': 'detenido'}

    # MANIFESTADO → NACIONALIZADO
    if contenedor.estado == 'MANIFESTADO':
        try:
            contenedor.transicionar_a('NACIONALIZADO', usuario=usuario)
            transicion = 'NACIONALIZADO'
            motivo = 'autopilot: manifiesto registrado'
        except ValueError:
            pass

    # NACIONALIZADO → CERRADO
    if contenedor.estado == 'NACIONALIZADO':
        if contenedor.pago_completo:
            try:
                contenedor.transicionar_a('CERRADO', usuario=usuario)
                transicion = 'CERRADO'
                motivo = 'autopilot: pago completo'
            except ValueError:
                pass
        else:
            # Auto-cierre por antigüedad (30 días nacionalizado sin cerrar)
            if contenedor.fecha_actualizacion < timezone.now() - timedelta(days=30):
                if contenedor.saldo_pendiente() < 1:
                    try:
                        contenedor.transicionar_a('CERRADO', usuario=usuario)
                        transicion = 'CERRADO'
                        motivo = 'autopilot: 30 días sin cerrar y saldo < $1'
                    except ValueError:
                        pass

    if transicion:
        log.info(f'Autopilot: {contenedor.numero_contenedor} {estado_original} → {transicion}')

    return {'transicion': transicion, 'motivo': motivo}


def autopilot_bulk(usuario: str = 'autopilot') -> dict:
    """Recorre todos los contenedores activos y aplica autopilot."""
    stats = {'nacionalizados': 0, 'cerrados': 0, 'errores': 0}
    qs = Contenedor.objects.filter(archivado=False, estado__in=['MANIFESTADO', 'NACIONALIZADO'])
    
    for c in qs:
        try:
            res = autopilot_contenedor(c, usuario=usuario)
            if res['transicion'] == 'NACIONALIZADO':
                stats['nacionalizados'] += 1
            elif res['transicion'] == 'CERRADO':
                stats['cerrados'] += 1
        except Exception as e:
            log.error(f'Autopilot error {c.numero_contenedor}: {e}')
            stats['errores'] += 1
            
    return stats