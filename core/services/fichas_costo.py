"""Create and synchronize the unified import cost sheet."""
from decimal import Decimal

from django.db import transaction

from core.models import Contenedor, FichaCosto


@transaction.atomic
def obtener_o_crear_ficha(contenedor: Contenedor, usuario: str = '') -> FichaCosto:
    ficha = contenedor.ficha_costo_obj
    if ficha is not None:
        return ficha
    return FichaCosto.objects.create(
        contenedor=contenedor,
        creado_por=usuario,
        actor_economico='MIPYME',
        valor_fob_usd=Decimal(contenedor.valor_factura_usd or 0),
        factura_importadora_usd=Decimal(
            (contenedor.datos_excel or {}).get('factura_importadora_usd') or 0
        ),
        factura_importadora_eur=Decimal(
            (contenedor.datos_excel or {}).get('factura_importadora_eur') or 0
        ),
        flete_internacional_usd=Decimal(contenedor.flete_usd or 0),
        seguro_internacional_usd=Decimal(contenedor.seguro_usd or 0),
        otros_gastos_operativos_usd=Decimal(contenedor.gastos_extra_usd or 0),
        porcentaje_arancel=Decimal(contenedor.porcentaje_arancel or 0),
    )


@transaction.atomic
def sincronizar_metodo(contenedor: Contenedor, nuevo_metodo: str) -> None:
    if nuevo_metodo not in dict(Contenedor.METODOS_IMPORTACION):
        raise ValueError(f'Método de importación inválido: {nuevo_metodo}')
    if contenedor.metodo_importacion == nuevo_metodo:
        return
    Contenedor.objects.filter(pk=contenedor.pk).update(metodo_importacion=nuevo_metodo)
    contenedor.metodo_importacion = nuevo_metodo


def crear_ficha_para_contenedor(contenedor: Contenedor, usuario: str = '') -> FichaCosto:
    """Compatibilidad con el nombre anterior del servicio."""
    return obtener_o_crear_ficha(contenedor, usuario)
