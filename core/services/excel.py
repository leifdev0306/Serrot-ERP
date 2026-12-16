"""
Parser e importador de Excel para SERROT.
Soporta el formato de Lamex Brazil y el nuevo formato CAMILO X JC CUBA.
"""
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from openpyxl import load_workbook

from core.models import (
    Cliente, Contenedor, Naviera, Orden, Pago, Producto, Proveedor, TasaCambio,
)


# ----------------------------------------------------------------------------
# Normalización
# ----------------------------------------------------------------------------
def _normalize_header(raw) -> str:
    if raw is None:
        return ''
    s = str(raw).strip().lower()
    s = unicodedata.normalize('NFKD', s)
    s = ''.join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r'[^a-z0-9]+', '_', s)
    return s.strip('_')


# Mapa de columnas del Excel a campos del sistema
HEADER_ALIASES = {
    # Identificación y datos comerciales
    'containerno': 'numero_contenedor',
    'container': 'numero_contenedor',
    'n_contenedor': 'numero_contenedor',
    'no_contenedor': 'numero_contenedor',
    'numero_de_contenedor': 'numero_contenedor',
    'numero_contenedor': 'numero_contenedor',
    'n_orden': 'orden_numero',
    'no_orden': 'orden_numero',
    'lamex_gmbh': 'orden_numero',
    'numero_contrato': 'orden_numero',
    'product_desc': 'producto',
    'producto': 'producto',
    'brand': 'proveedor',
    'marca': 'proveedor',
    'proveedor': 'proveedor',
    'cliente': 'cliente',
    'importadora': 'cliente',
    'consignee': 'consignatario',
    'consignatario': 'consignatario',
    'notify': 'notify',
    'notify_party': 'notify',
    'respon': 'responsable',
    'responsable': 'responsable',
    'info_extra': 'estado_documental',
    'estado_documental': 'estado_documental',
    'telex_release': 'telex_release',
    'telex': 'telex_release',
    'courier_number': 'courier_number',
    'courier': 'courier_number',
    'barco': 'barco',
    'buque': 'barco',
    'vessel': 'barco',
    'ship': 'barco',
    'ship_period': 'ship_period',
    'ets': 'ets',
    'eta': 'eta_actual',
    'fecha_zarpe': 'fecha_zarpe',
    'etd': 'fecha_zarpe',
    'shipline': 'naviera',
    'naviera': 'naviera',
    'swb': 'swb',
    'bl': 'bl',
    'precinto': 'precinto',
    'numero_manifiesto': 'numero_manifiesto',
    'destino': 'destino',
    'formato_cajas': 'formato_cajas',
    'formato': 'formato_cajas',
    'cantidad_de_cajas': 'cantidad_cajas',
    'cantidad_cajas': 'cantidad_cajas',
    'peso': 'peso',
    'fact_act': 'fact_act',
    'fact_act_status': 'fact_act',
    'payment_status': 'estado_pago',
    'estado_pago': 'estado_pago',

    # Valores del formato CAMILO X JC y del formato Lamex Brazil
    'valor_prepago': 'valor_prepago',
    'valor_balance': 'pago_liquidar',
    'total_factura': 'valor_factura_usd',
    'factura_usd': 'valor_factura_usd',
    'valor_factura_usd': 'valor_factura_usd',
    'costo': 'valor_factura_usd',
    'factura_eur': 'valor_factura_eur',
    'valor_factura_eur': 'valor_factura_eur',
    'flete': 'flete_usd',
    'freight': 'flete_usd',
    'flete_usd': 'flete_usd',
    'seguro': 'seguro_usd',
    'insurance': 'seguro_usd',
    'seguro_usd': 'seguro_usd',
    'gastos_extra': 'gastos_extra_usd',
    'gastos_extra_usd': 'gastos_extra_usd',
    'precio_de_venta_eur': 'precio_venta_eur',
    'precio_venta_eur': 'precio_venta_eur',
    'precio_de_venta_usd': 'precio_venta_usd',
    'precio_venta_usd': 'precio_venta_usd',
    'deposito_a_pagar': 'valor_prepago',
    'deposito': 'valor_prepago',
    'pagado': 'pagado_historico',
    'pagado_historico': 'pagado_historico',
    'pago_para_liquidar': 'pago_liquidar',
    'pago_para_liquidar_saldo': 'pago_liquidar',
    'pago_liquidar': 'pago_liquidar',
}

# ----------------------------------------------------------------------------
# Parseo de valores
# ----------------------------------------------------------------------------
def _parse_date(val) -> date | None:
    if val is None or val == '':
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = str(val).strip()
    # Limpiar formatos como 24/02/26 o 2026-10-14
    for fmt in ('%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y', '%m/%d/%Y', '%d/%m/%y',
                '%Y-%m-%d %H:%M:%S'):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _parse_decimal(val) -> Decimal | None:
    if val is None or val == '':
        return None
    
    # Ignorar fórmulas de openpyxl (ArrayFormula)
    if type(val).__name__ == 'ArrayFormula':
        return None
        
    s = str(val).strip().upper()
    
    # Limpiar prefijos de moneda
    s = s.replace('EUR', '').replace('USD', '').replace('$', '').replace('€', '')
    
    # Manejar formato europeo (ej. 32.391,12) vs americano (32,391.12)
    if ',' in s and '.' in s:
        if s.rfind(',') > s.rfind('.'):
            s = s.replace('.', '').replace(',', '.') # Europeo
        else:
            s = s.replace(',', '') # Americano
    elif ',' in s:
        s = s.replace(',', '.')
        
    s = re.sub(r'[^\d.\-]', '', s)
    if not s:
        return None
    try:
        return Decimal(s).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError):
        return None


# ----------------------------------------------------------------------------
# Detección de headers
# ----------------------------------------------------------------------------
def _find_header_row(rows: list[tuple]) -> int:
    """Busca la fila que tenga más headers conocidos (máx primeras 10 filas)."""
    best_idx = -1
    best_score = 0
    for i, row in enumerate(rows[:10]):
        score = 0
        for cell in row:
            h = _normalize_header(cell)
            if h in HEADER_ALIASES:
                score += 1
        if score > best_score:
            best_score = score
            best_idx = i
    return best_idx if best_score >= 3 else -1


# ----------------------------------------------------------------------------
# Resultado del parseo
# ----------------------------------------------------------------------------
class ParseResult:
    def __init__(self):
        self.filas: list[dict] = []
        self.errores: list[str] = []
        self.duplicados: list[str] = []
        self.header_row_index: int = -1
        self.omitidos_eta: int = 0

    @property
    def ok(self) -> bool:
        return len(self.errores) == 0 and len(self.filas) > 0


def parse_excel(file_obj) -> ParseResult:
    result = ParseResult()

    try:
        wb = load_workbook(file_obj, data_only=True, read_only=True)
    except Exception as e:
        result.errores.append(f'No se pudo abrir el archivo: {e}')
        return result

    ws = wb.active
    all_rows = list(ws.iter_rows(values_only=True))

    if len(all_rows) < 2:
        result.errores.append('El archivo tiene menos de 2 filas.')
        return result

    header_idx = _find_header_row(all_rows)
    if header_idx == -1:
        result.errores.append('No se detectó la fila de encabezados.')
        return result
    result.header_row_index = header_idx

    # Mapear columnas
    header_row = all_rows[header_idx]
    field_map: dict[str, int] = {}
    for idx, h in enumerate(header_row):
        canon = HEADER_ALIASES.get(_normalize_header(h))
        if canon:
            field_map[canon] = idx

    if 'numero_contenedor' not in field_map:
        result.errores.append('Falta la columna "ContainerNo".')
        return result

    # Iterar datos
    seen = set()
    for i, row in enumerate(all_rows[header_idx + 1:], start=header_idx + 2):
        if not any(row):
            continue

        # Obtener número de contenedor
        idx_container = field_map['numero_contenedor']
        num_raw = row[idx_container] if idx_container < len(row) else None
        num = str(num_raw or '').strip().upper()

        # Ignorar filas de totales o vacías al final
        if not num or num == 'NONE' or 'TOTAL' in num or 'APLICADO' in num or 'CREDIT' in num:
            continue

        eta_idx = field_map.get('eta_actual')
        eta_raw = row[eta_idx] if eta_idx is not None and eta_idx < len(row) else None
        eta = _parse_date(eta_raw)
        if eta is None or eta <= settings.ETA_MINIMA_CONTENEDORES:
            result.omitidos_eta += 1
            continue

        # Duplicados intra-archivo
        if num in seen:
            result.duplicados.append(
                f'Fila {i}: {num} duplicado dentro del archivo; se ignora.'
            )
            continue
        seen.add(num)

        try:
            fila = {
                '_row_number': i,
                '_columnas_originales': [
                    {
                        'encabezado': str(header).strip(),
                        'valor': str(row[idx]) if row[idx] is not None else '',
                    }
                    for idx, header in enumerate(header_row)
                    if header is not None and idx < len(row)
                ],
                'numero_contenedor': num,
            }
            
            for canon, idx in field_map.items():
                if idx < len(row):
                    fila[canon] = row[idx]
                else:
                    fila[canon] = None

            # Parsear tipos
            fila['eta_actual'] = _parse_date(fila.get('eta_actual'))
            fila['ets'] = _parse_date(fila.get('ets'))
            fila['fecha_zarpe'] = _parse_date(fila.get('fecha_zarpe'))
            fila['valor_factura_usd'] = _parse_decimal(fila.get('valor_factura_usd'))
            fila['valor_factura_eur'] = _parse_decimal(fila.get('valor_factura_eur'))
            fila['flete_usd'] = _parse_decimal(fila.get('flete_usd'))
            fila['seguro_usd'] = _parse_decimal(fila.get('seguro_usd'))
            fila['gastos_extra_usd'] = _parse_decimal(fila.get('gastos_extra_usd'))
            fila['valor_prepago'] = _parse_decimal(fila.get('valor_prepago'))
            fila['pagado_historico'] = _parse_decimal(fila.get('pagado_historico'))
            fila['pago_liquidar'] = _parse_decimal(fila.get('pago_liquidar'))
            fila['precio_venta_eur'] = _parse_decimal(fila.get('precio_venta_eur'))
            fila['precio_venta_usd'] = _parse_decimal(fila.get('precio_venta_usd'))
            fila['peso'] = _parse_decimal(fila.get('peso'))
            try:
                cantidad = _parse_decimal(fila.get('cantidad_cajas'))
                if cantidad is not None and cantidad != cantidad.to_integral_value():
                    raise ValueError('La cantidad de cajas debe ser un número entero.')
                fila['cantidad_cajas'] = int(cantidad) if cantidad is not None else None
            except (TypeError, ValueError, OverflowError):
                raise ValueError('La cantidad de cajas debe ser un número entero.')

            # Normalizar orden padre: '17489-02' -> '17489'
            orden_full = str(fila.get('orden_numero') or '').strip()
            if orden_full and '-' in orden_full:
                fila['orden_padre'] = orden_full.rsplit('-', 1)[0]
            else:
                fila['orden_padre'] = orden_full
            fila['orden_numero'] = orden_full

            result.filas.append(fila)

        except Exception as e:
            result.errores.append(f'Fila {i}: {e}')

    if not result.filas:
        result.errores.append('No se encontraron filas válidas.')

    return result


# ----------------------------------------------------------------------------
# Importación
# ----------------------------------------------------------------------------
class ImportResult:
    def __init__(self):
        self.creados = 0
        self.actualizados = 0
        self.omitidos = 0
        self.errores: list[str] = []
        self.duplicados: list[str] = []
        self.pagos_historicos = 0
        self.pagos_pendientes = 0


@transaction.atomic
def importar_excel(file_obj, *, usuario: str = '', permitir_precios: bool = True) -> ImportResult:
    result = ImportResult()
    parsed = parse_excel(file_obj)
    
    result.errores.extend(parsed.errores)
    result.duplicados.extend(parsed.duplicados)
    result.omitidos += len(parsed.duplicados) + parsed.omitidos_eta

    if not parsed.filas:
        return result

    tasa = TasaCambio.actual()

    for fila in parsed.filas:
        try:
            _importar_fila(fila, tasa, usuario, result, permitir_precios)
        except Exception as e:
            result.errores.append(f'Fila {fila.get("_row_number")} ({fila["numero_contenedor"]}): {e}')

    return result


def _importar_fila(
    fila: dict, tasa, usuario: str, result: ImportResult, permitir_precios: bool,
):
    num = fila['numero_contenedor']
    orden_padre = fila.get('orden_padre') or f'AUTO-{num}'
    
    # 1. Catálogos
    producto_nombre = str(fila.get('producto') or 'Desconocido').strip()[:150]
    marca_nombre = str(fila.get('proveedor') or 'Desconocido').strip()[:150]
    naviera_nombre = str(fila.get('naviera') or 'CMA CGM').strip()[:100]
    cliente_nombre = str(
        fila.get('cliente') or fila.get('consignatario') or ''
    ).strip()

    producto, _ = Producto.objects.get_or_create(nombre=producto_nombre)
    proveedor, _ = Proveedor.objects.get_or_create(
        nombre=marca_nombre, defaults={'pais': 'Brasil'}
    )
    
    # Normalizar naviera (ej: "CMA CGM" a "CMA")
    if 'CMA' in naviera_nombre.upper(): naviera_nombre = 'CMA CGM'
    elif 'HAPAG' in naviera_nombre.upper(): naviera_nombre = 'Hapag-Lloyd'
    
    naviera, _ = Naviera.objects.get_or_create(
        nombre=naviera_nombre, defaults={'codigo': naviera_nombre[:4].upper()}
    )
    
    cliente = None
    if cliente_nombre:
        # Truncar nombre por si excede los 150 caracteres del modelo
        cliente, _ = Cliente.objects.get_or_create(nombre=cliente_nombre[:150])

    orden, _ = Orden.objects.get_or_create(
        numero=orden_padre[:60], # Truncar por si acaso
        defaults={
            'proveedor': proveedor, 
            'fecha': fila.get('eta_actual') or date.today(),
            'tipo': 'BRASIL'
        }
    )

    # 2. Factura Total
    valor_usd = fila.get('valor_factura_usd')
    deposito = fila.get('valor_prepago') or Decimal('0')
    pagado = fila.get('pagado_historico') or Decimal('0')
    balance = fila.get('pago_liquidar') or Decimal('0')
    deposito_pendiente = max(deposito - pagado, Decimal('0'))
    
    # Si la factura venía en fórmula y falló el parseo, la calculamos
    if valor_usd is None:
        valor_usd = deposito + balance if deposito > 0 else pagado + balance
    if valor_usd is None:
        raise ValueError('No se pudo determinar el valor de factura.')
    if valor_usd <= 0 or min(deposito, pagado, balance) < 0:
        raise ValueError('Factura, depósito, pago y balance deben ser montos positivos o cero.')
    if deposito == 0 and balance == 0 and pagado == 0 and valor_usd > 0:
        deposito = (valor_usd * Decimal('0.30')).quantize(Decimal('0.01'))
        balance = valor_usd - deposito
        deposito_pendiente = deposito

    datos_excel = {
        key: str(value if value is not None else '')
        for key, value in fila.items()
        if not key.startswith('_')
    }
    datos_excel['columnas_originales'] = fila.get('_columnas_originales', [])
    datos_excel['orden_full'] = str(fila.get('orden_numero') or '')
    datos_excel['fact_act_status'] = str(fila.get('fact_act') or '')

    # 3. Crear/Actualizar Contenedor
    existente = Contenedor.objects.filter(numero_contenedor=num).first()

    if existente:
        if existente.editado_manualmente or existente.estado != 'TRANSITO':
            result.omitidos += 1
            return
        
        existente.eta_actual = fila.get('eta_actual') or existente.eta_actual
        existente.save(update_fields=['eta_actual', 'fecha_actualizacion'])
        result.actualizados += 1
        return

    contenedor = Contenedor.objects.create(
        numero_contenedor=num,
        orden=orden,
        proveedor=proveedor,
        naviera=naviera,
        producto=producto,
        cliente_final=cliente,
        bl=str(fila.get('bl') or '')[:60],
        swb=str(fila.get('swb') or '')[:60],
        precinto=str(fila.get('precinto') or '')[:60],
        numero_manifiesto=str(fila.get('numero_manifiesto') or '')[:60],
        barco=str(fila.get('barco') or '')[:100],
        ship_period=str(fila.get('ship_period') or '')[:50],
        ets=fila.get('ets'),
        consignatario=str(fila.get('consignatario') or '')[:200],
        notify=str(fila.get('notify') or '')[:200],
        responsable=str(fila.get('responsable') or '')[:10],
        estado_documental=str(fila.get('estado_documental') or '')[:50],
        telex_release=str(fila.get('telex_release') or '')[:20],
        courier_number=str(fila.get('courier_number') or '')[:100],
        formato_cajas=str(fila.get('formato_cajas') or '')[:100],
        cantidad_cajas=fila.get('cantidad_cajas'),
        peso=fila.get('peso'),
        fact_act=str(fila.get('fact_act') or '')[:50],
        deposito_a_pagar=deposito,
        pagado_excel=pagado,
        pago_liquidar=balance,
        eta_actual=fila.get('eta_actual'),
        fecha_zarpe=fila.get('fecha_zarpe'),
        valor_factura_usd=valor_usd,
        valor_factura_eur=fila.get('valor_factura_eur'),
        flete_usd=fila.get('flete_usd') or Decimal('0'),
        seguro_usd=fila.get('seguro_usd') or Decimal('0'),
        gastos_extra_usd=fila.get('gastos_extra_usd') or Decimal('0'),
        precio_venta_usd=fila.get('precio_venta_usd') if permitir_precios else None,
        precio_venta_eur=fila.get('precio_venta_eur') if permitir_precios else None,
        destino=str(fila.get('destino') or '')[:150],
        metodo_importacion='NACIONALIZADO',
        porcentaje_arancel=Decimal('6.00'),
        estado='TRANSITO',
        datos_excel=datos_excel,
    )
    result.creados += 1

    # 4. Generar Pagos Históricos y Pendientes
    fecha_venc = contenedor.fecha_vencimiento_saldo()

    if pagado > 0:
        Pago.objects.create(
            contenedor=contenedor, tipo='DEPOSITO', estado='PAGADO',
            monto_usd=pagado, metodo='TRANSFERENCIA',
            fecha_pago=date.today(), creado_por=usuario,
            es_historico=True,
            notas='Pago histórico importado desde Excel.'
        )
        result.pagos_historicos += 1

    if deposito_pendiente > 0:
        Pago.objects.create(
            contenedor=contenedor, tipo='DEPOSITO', estado='PENDIENTE',
            monto_usd=deposito_pendiente, fecha_vencimiento=fecha_venc,
            creado_por=usuario,
            notas='Depósito pendiente importado desde Excel.',
        )
        result.pagos_pendientes += 1

    if balance > 0:
        Pago.objects.create(
            contenedor=contenedor, tipo='SALDO', estado='PENDIENTE',
            monto_usd=balance, fecha_vencimiento=fecha_venc,
            creado_por=usuario,
            notas='Balance pendiente importado desde Excel.'
        )
        result.pagos_pendientes += 1