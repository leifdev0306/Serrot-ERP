"""
Parser e importador de Excel para SERROT.
Soporta el formato de Lamex Brazil y el nuevo formato CAMILO X JC CUBA.
"""
import re
import io
import zipfile
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from openpyxl import load_workbook

from core.models import (
    Cliente, Contenedor, FichaCosto, Naviera, Orden, Pago, Producto, Proveedor, TasaCambio,
)


def _load_excel_workbook(file_obj):
    """Abre XLSX y elimina extensiones de estilo incompatibles con openpyxl.

    Algunos Excel guardados por Microsoft incluyen extLst dentro de styles.xml.
    Versiones de openpyxl pueden interpretarlo como argumento inválido de
    PatternFill; quitar solo esas extensiones conserva los valores y fórmulas.
    """
    try:
        return load_workbook(file_obj, data_only=True, read_only=True)
    except TypeError as exc:
        if 'extLst' not in str(exc):
            raise
        try:
            if hasattr(file_obj, 'seek'):
                file_obj.seek(0)
            source = file_obj.read()
            with zipfile.ZipFile(io.BytesIO(source), 'r') as zin:
                output = io.BytesIO()
                with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as zout:
                    for item in zin.infolist():
                        data = zin.read(item.filename)
                        if (
                            item.filename == 'xl/styles.xml'
                            or item.filename.startswith('xl/worksheets/')
                            and item.filename.endswith('.xml')
                        ):
                            xml = data.decode('utf-8')
                            # Extensiones propietarias de Excel y validaciones
                            # de interfaz no afectan a los valores de las celdas.
                            xml = re.sub(
                                r'<(?:[A-Za-z0-9_]+:)?extLst\b[^>]*>.*?</(?:[A-Za-z0-9_]+:)?extLst>',
                                '', xml, flags=re.DOTALL,
                            )
                            if item.filename.startswith('xl/worksheets/'):
                                xml = re.sub(
                                    r'<dataValidations\b[^>]*>.*?</dataValidations>',
                                    '', xml, flags=re.DOTALL,
                                )
                            data = xml.encode('utf-8')
                        zout.writestr(item, data)
            output.seek(0)
            return load_workbook(output, data_only=True, read_only=True)
        except Exception:
            raise exc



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
    'numero_contrato': 'orden_numero',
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
    'consignado': 'consignatario',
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
    'costo_eur': 'factura_importadora_eur',
    'costo_en_usd': 'factura_importadora_usd',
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
    'pendiete_a_arribo': 'pendiente_arribo',
    'pendiente_a_arribo': 'pendiente_arribo',
    'pendiente_de_arribo': 'pendiente_arribo',
    'pendiente_arribo': 'pendiente_arribo',
    'sacado_del_mariel': 'excel_sacado_del_mariel',
    'comicion_cliente': 'excel_comision_cliente',
    'comision_cliente': 'excel_comision_cliente',
    'comicion_jc_real': 'excel_comision_jc_real',
    'comision_jc_real': 'excel_comision_jc_real',
    'inversion_cliente': 'excel_inversion_cliente',
    'liquidada_cuenta': 'excel_liquidada_cuenta',
    'ganancia': 'excel_ganancia',
    'entrega_a_camilo': 'excel_entrega_camilo',
    'entrega_a_camilo_en_efectivo': 'excel_entrega_camilo_efectivo',
    'comicion_ruben': 'excel_comision_ruben',
    'comision_ruben': 'excel_comision_ruben',
    'ganancia_total': 'excel_ganancia_total',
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
        wb = _load_excel_workbook(file_obj)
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
        # No se descartan filas por ETA ausente/antigua: el Excel puede contener
        # contenedores válidos sin fecha confirmada. El filtro de vista se aplica
        # después, nunca durante la importación.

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
            fila['pendiente_arribo'] = _parse_decimal(fila.get('pendiente_arribo'))
            fila['factura_importadora_usd'] = _parse_decimal(fila.get('factura_importadora_usd'))
            fila['factura_importadora_eur'] = _parse_decimal(fila.get('factura_importadora_eur'))
            for extra in (
                'excel_sacado_del_mariel', 'excel_comision_cliente',
                'excel_comision_jc_real', 'excel_inversion_cliente',
                'excel_liquidada_cuenta', 'excel_ganancia',
                'excel_entrega_camilo', 'excel_entrega_camilo_efectivo',
                'excel_comision_ruben', 'excel_ganancia_total',
            ):
                fila[extra] = _parse_decimal(fila.get(extra))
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
    if 'CMA' in naviera_nombre.upper():
        naviera_nombre = 'CMA CGM'
    elif 'HAPAG' in naviera_nombre.upper():
        naviera_nombre = 'Hapag-Lloyd'
    naviera, _ = Naviera.objects.get_or_create(
        nombre=naviera_nombre, defaults={'codigo': naviera_nombre[:4].upper()}
    )

    cliente = None
    if cliente_nombre:
        cliente, _ = Cliente.objects.get_or_create(nombre=cliente_nombre[:150])

    eta = fila.get('eta_actual')
    orden, _ = Orden.objects.get_or_create(
        numero=orden_padre[:60],
        defaults={
            'proveedor': proveedor,
            'fecha': eta or date.today(),
            'tipo': 'BRASIL',
        },
    )

    valor_usd = fila.get('valor_factura_usd')
    deposito = fila.get('valor_prepago') or Decimal('0')
    pagado = fila.get('pagado_historico') or Decimal('0')
    pago_liquidar = fila.get('pago_liquidar') or Decimal('0')
    pendiente_arribo = fila.get('pendiente_arribo') or Decimal('0')

    if valor_usd is None:
        valor_usd = deposito + pagado + pago_liquidar + pendiente_arribo
    if valor_usd is None or valor_usd <= 0:
        raise ValueError('No se pudo determinar un costo de factura válido.')
    if min(deposito, pagado, pago_liquidar, pendiente_arribo) < 0:
        raise ValueError('Los importes de depósito y pagos no pueden ser negativos.')

    datos_excel = {
        key: str(value if value is not None else '')
        for key, value in fila.items()
        if not key.startswith('_')
    }
    datos_excel['columnas_originales'] = fila.get('_columnas_originales', [])
    datos_excel['orden_full'] = str(fila.get('orden_numero') or '')
    datos_excel['fact_act_status'] = str(fila.get('fact_act') or '')

    defaults = {
        'orden': orden,
        'proveedor': proveedor,
        'naviera': naviera,
        'producto': producto,
        'cliente_final': cliente,
        'bl': str(fila.get('bl') or '')[:60],
        'swb': str(fila.get('swb') or '')[:60],
        'precinto': str(fila.get('precinto') or '')[:60],
        'numero_manifiesto': str(fila.get('numero_manifiesto') or '')[:60],
        'barco': str(fila.get('barco') or '')[:100],
        'ship_period': str(fila.get('ship_period') or '')[:50],
        'ets': fila.get('ets'),
        'consignatario': str(fila.get('consignatario') or '')[:200],
        'notify': str(fila.get('notify') or '')[:200],
        'responsable': str(fila.get('responsable') or '')[:10],
        'estado_documental': str(fila.get('estado_documental') or '')[:50],
        'telex_release': str(fila.get('telex_release') or '')[:20],
        'courier_number': str(fila.get('courier_number') or '')[:100],
        'formato_cajas': str(fila.get('formato_cajas') or '')[:100],
        'cantidad_cajas': fila.get('cantidad_cajas'),
        'peso': fila.get('peso'),
        'fact_act': str(fila.get('fact_act') or '')[:50],
        'deposito_a_pagar': deposito,
        'pagado_excel': pagado,
        'pago_liquidar': pago_liquidar,
        'pendiente_arribo': pendiente_arribo,
        'eta_actual': eta,
        'fecha_zarpe': fila.get('fecha_zarpe'),
        'valor_factura_usd': valor_usd,
        'valor_factura_eur': fila.get('valor_factura_eur'),
        'flete_usd': fila.get('flete_usd') or Decimal('0'),
        'seguro_usd': fila.get('seguro_usd') or Decimal('0'),
        'gastos_extra_usd': fila.get('gastos_extra_usd') or Decimal('0'),
        'precio_venta_usd': fila.get('precio_venta_usd') if permitir_precios else None,
        'precio_venta_eur': fila.get('precio_venta_eur') if permitir_precios else None,
        'destino': str(fila.get('destino') or '')[:150],
        'metodo_importacion': 'AGENCIA_ESTATAL',
        'porcentaje_arancel': Decimal('6.00'),
        'datos_excel': datos_excel,
    }

    existente = Contenedor.objects.filter(numero_contenedor=num).first()
    if existente:
        if existente.editado_manualmente or existente.estado != 'TRANSITO':
            result.omitidos += 1
            return
        for field, value in defaults.items():
            if field == 'eta_actual' and value is None:
                continue
            if field in ('precio_venta_usd', 'precio_venta_eur') and not permitir_precios:
                continue
            setattr(existente, field, value)
        existente.save()
        ficha = FichaCosto.objects.filter(contenedor=existente).first()
        if ficha and not ficha.editado_manualmente:
            ficha.valor_fob_usd = valor_usd
            ficha.flete_internacional_usd = defaults['flete_usd']
            ficha.seguro_internacional_usd = defaults['seguro_usd']
            ficha.factura_importadora_usd = (
                fila.get('factura_importadora_usd') or Decimal('0')
            )
            ficha.factura_importadora_eur = (
                fila.get('factura_importadora_eur') or Decimal('0')
            )
            ficha.save(update_fields=[
                'valor_fob_usd', 'flete_internacional_usd',
                'seguro_internacional_usd', 'factura_importadora_usd',
                'factura_importadora_eur', 'fecha_actualizacion',
            ])
        result.actualizados += 1
        return

    contenedor = Contenedor.objects.create(
        numero_contenedor=num, estado='TRANSITO', **defaults,
    )
    result.creados += 1

    fecha_venc = contenedor.fecha_vencimiento_saldo()
    # "Pagado" y "Pago para liquidar saldo" son pagos realizados.
    total_pagado_excel = pagado + pago_liquidar
    if total_pagado_excel > 0:
        Pago.objects.create(
            contenedor=contenedor, tipo='DEPOSITO', estado='PAGADO',
            monto_usd=total_pagado_excel, metodo='TRANSFERENCIA',
            fecha_pago=date.today(), creado_por=usuario,
            es_historico=True,
            notas=(
                'Pagos ya realizados importados desde Excel: Pagado + '
                'Pago para liquidar saldo.'
            ),
        )
        result.pagos_historicos += 1

    # "Pendiente de arribo" representa exclusivamente lo que falta pagar.
    if pendiente_arribo > 0:
        Pago.objects.create(
            contenedor=contenedor, tipo='SALDO', estado='PENDIENTE',
            monto_usd=pendiente_arribo, fecha_vencimiento=fecha_venc,
            creado_por=usuario,
            notas='Importe pendiente de arribo importado desde Excel.',
        )
        result.pagos_pendientes += 1
