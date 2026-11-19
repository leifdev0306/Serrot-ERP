"""Parser e importador de Excel para órdenes de importación."""
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from zipfile import BadZipFile

from django.conf import settings
from django.db import transaction
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from core.models import (
    Cliente, Contenedor, Naviera, Orden, Pago, Producto, Proveedor, TasaCambio,
)


def _normalize_header(raw) -> str:
    if raw is None:
        return ''
    value = unicodedata.normalize('NFKD', str(raw).strip().lower())
    value = ''.join(char for char in value if not unicodedata.combining(char))
    return re.sub(r'[^a-z0-9]+', '_', value).strip('_')


HEADER_ALIASES = {
    'container': 'numero_contenedor',
    'contenedor': 'numero_contenedor',
    'n_contenedor': 'numero_contenedor',
    'no_contenedor': 'numero_contenedor',
    'numero_contenedor': 'numero_contenedor',
    'orden': 'orden_numero',
    'n_orden': 'orden_numero',
    'no_orden': 'orden_numero',
    'numero_orden': 'orden_numero',
    'contrato': 'orden_numero',
    'n_contrato': 'orden_numero',
    'no_contrato': 'orden_numero',
    'numero_contrato': 'orden_numero',
    'producto': 'producto',
    'marca': 'proveedor',
    'proveedor': 'proveedor',
    'naviera': 'naviera',
    'importadora': 'cliente',
    'cliente': 'cliente',
    'bl': 'bl',
    'swb': 'swb',
    'precinto': 'precinto',
    'manifiesto': 'numero_manifiesto',
    'no_manifiesto': 'numero_manifiesto',
    'eta': 'eta_actual',
    'fecha_eta': 'eta_actual',
    'eta_actual': 'eta_actual',
    'zarpe': 'fecha_zarpe',
    'fecha_zarpe': 'fecha_zarpe',
    'costo': 'valor_factura_usd',
    'factura_usd': 'valor_factura_usd',
    'valor_usd': 'valor_factura_usd',
    'usd': 'valor_factura_usd',
    'total_eur': 'total_eur',
    'valor_eur': 'total_eur',
    'eur': 'total_eur',
    'costo_eur': 'valor_factura_eur',
    'flete': 'flete_usd',
    'seguro': 'seguro_usd',
    'gastos': 'gastos_extra_usd',
    'fact_act': 'fact_act',
    'fact_act_status': 'fact_act',
    'deposito_a_pagar': 'deposito_a_pagar',
    'deposito': 'deposito_a_pagar',
    'pagado': 'pagado_excel',
    'pago_para_liquidar_saldo': 'pago_liquidar',
    'pago_para_liquidar': 'pago_liquidar',
    'formato_cajas': 'formato_cajas',
    'formato': 'formato_cajas',
    'cantidad_de_cajas': 'cantidad_cajas',
    'cantidad_cajas': 'cantidad_cajas',
    'peso': 'peso',
    'consignado': 'consignado',
    'sacado_del_mariel': 'sacado_mariel',
    'comicion_cliente': 'comision_cliente',
    'comision_cliente': 'comision_cliente',
    'comicion_jc_real': 'comision_jc',
    'comision_jc_real': 'comision_jc',
    'inversion_cliente': 'inversion_cliente',
    'liquidada_cuenta': 'liquidada_cuenta',
    'entrega_a_camilo': 'entrega_camilo',
    'entrega_a_camilo_ef': 'entrega_camilo_ef',
    'entrega_a_camilo_efectivo': 'entrega_camilo_ef',
    'entrega_a_camilo_en_efectivo': 'entrega_camilo_ef',
    'comicion_ruben': 'comision_ruben',
    'comision_ruben': 'comision_ruben',
}

DATOS_EXCEL_FIELDS = {
    'formato', 'cantidad_cajas', 'peso', 'fact_act_status',
    'consignado', 'sacado_mariel', 'comision_cliente', 'comision_jc',
    'inversion_cliente', 'liquidada_cuenta', 'entrega_camilo',
    'entrega_camilo_ef', 'comision_ruben', 'pago_liquidar',
}


def _parse_date(value) -> date | None:
    if value is None or value == '':
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ('%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y', '%m/%d/%Y', '%d/%m/%y'):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _parse_decimal(value) -> Decimal | None:
    if value is None or value == '' or type(value).__name__ == 'ArrayFormula':
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            return Decimal(str(value)).quantize(Decimal('0.01'))
        except (InvalidOperation, ValueError):
            return None

    text = str(value).strip().replace('$', '').replace('€', '').replace(' ', '')
    text = re.sub(r'(?i)kg\b', '', text)
    if ',' in text and '.' in text:
        if text.rfind(',') > text.rfind('.'):
            text = text.replace('.', '').replace(',', '.')
        else:
            text = text.replace(',', '')
    elif ',' in text:
        decimal_places = len(text.rsplit(',', 1)[-1])
        text = text.replace(',', '.') if decimal_places in (1, 2) else text.replace(',', '')
    text = re.sub(r'[^\d.\-]', '', text)
    if not text:
        return None
    try:
        return Decimal(text).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError):
        return None


def _as_text(value) -> str:
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _serialize_excel_value(value) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return _as_text(value)


def _find_header_row(rows: list[tuple]) -> int:
    best_index = -1
    best_score = 0
    for index, row in enumerate(rows[:10]):
        score = sum(_normalize_header(cell) in HEADER_ALIASES for cell in row)
        if score > best_score:
            best_index = index
            best_score = score
    return best_index if best_score >= 3 else -1


class ParseResult:
    def __init__(self):
        self.filas: list[dict] = []
        self.errores: list[str] = []
        self.duplicados: list[str] = []
        self.header_row_index = -1

    @property
    def ok(self) -> bool:
        return not self.errores and bool(self.filas)


def parse_excel(file_obj) -> ParseResult:
    result = ParseResult()
    try:
        workbook = load_workbook(file_obj, data_only=True, read_only=True)
    except (OSError, ValueError, TypeError, BadZipFile, InvalidFileException) as exc:
        result.errores.append(f'No se pudo abrir el archivo: {exc}')
        return result

    try:
        rows = list(workbook.active.iter_rows(values_only=True))
    finally:
        workbook.close()

    if len(rows) < 2:
        result.errores.append('El archivo tiene menos de 2 filas (header + datos).')
        return result

    header_index = _find_header_row(rows)
    if header_index < 0:
        result.errores.append(
            'No se detectó la fila de encabezados. Se esperaba una columna "Container" '
            'y al menos otras dos columnas reconocidas.'
        )
        return result
    result.header_row_index = header_index

    field_map = {}
    for index, header in enumerate(rows[header_index]):
        canonical = HEADER_ALIASES.get(_normalize_header(header))
        if canonical:
            field_map[canonical] = index
    if 'numero_contenedor' not in field_map:
        result.errores.append('Falta la columna obligatoria "Container".')
        return result

    seen = set()
    for row_number, row in enumerate(rows[header_index + 1:], start=header_index + 2):
        number_index = field_map['numero_contenedor']
        number = _as_text(row[number_index] if number_index < len(row) else None).upper()
        if not number or number == 'NONE':
            continue
        if number in seen:
            result.duplicados.append(
                f'Fila {row_number}: {number} duplicado dentro del archivo; se ignora.'
            )
            continue
        seen.add(number)

        data = {
            key: row[index] if index < len(row) else None
            for key, index in field_map.items()
        }
        data['_row_number'] = row_number
        data['_has_deposito_column'] = 'deposito_a_pagar' in field_map
        data['numero_contenedor'] = number
        data['orden_numero'] = _as_text(data.get('orden_numero'))
        data['orden_padre'] = (
            data['orden_numero'].rsplit('-', 1)[0]
            if '-' in data['orden_numero'] else data['orden_numero']
        )
        data['eta_actual'] = _parse_date(data.get('eta_actual'))
        data['fecha_zarpe'] = _parse_date(data.get('fecha_zarpe'))
        for key in (
            'valor_factura_usd', 'total_eur', 'valor_factura_eur',
            'deposito_a_pagar', 'pagado_excel', 'pago_liquidar',
            'flete_usd', 'seguro_usd', 'gastos_extra_usd', 'peso',
            'comision_cliente', 'comision_jc',
        ):
            data[key] = _parse_decimal(data.get(key))
        if data.get('cantidad_cajas') is not None:
            amount = _parse_decimal(data['cantidad_cajas'])
            data['cantidad_cajas'] = int(amount) if amount is not None else None
        # Mantener las claves históricas de datos_excel y exponer los campos
        # dedicados que reflejan la misma fila de Excel.
        data['formato_cajas'] = _as_text(data.get('formato_cajas'))
        data['formato'] = data['formato_cajas']
        data['fact_act'] = _as_text(data.get('fact_act'))
        data['fact_act_status'] = data['fact_act']
        data['deposito_planeado'] = data.get('deposito_a_pagar')
        data['pagado_historico'] = data.get('pagado_excel')
        result.filas.append(data)

    if not result.filas:
        result.errores.append('No se encontraron filas con un número de contenedor.')
    return result


class ImportResult:
    def __init__(self):
        self.creados = 0
        self.actualizados = 0
        self.omitidos = 0
        self.errores: list[str] = []
        self.duplicados: list[str] = []
        self.contenedores_creados: list[str] = []
        self.contenedores_actualizados: list[str] = []
        self.pagos_historicos = 0
        self.pagos_pendientes = 0


@transaction.atomic
def importar_excel(file_obj, *, usuario: str = '') -> ImportResult:
    result = ImportResult()
    parsed = parse_excel(file_obj)
    result.errores.extend(parsed.errores)
    result.duplicados.extend(parsed.duplicados)
    result.omitidos += len(parsed.duplicados)
    if not parsed.filas:
        return result

    tasa = TasaCambio.actual()
    comision = Decimal(settings.COMISION_SERVICIO_EUR)
    for row in parsed.filas:
        try:
            with transaction.atomic():
                _importar_fila(row, tasa, comision, usuario, result)
        except Exception as exc:
            result.errores.append(
                f'Fila {row.get("_row_number", "?")} '
                f'({row.get("numero_contenedor", "?")}): {exc}'
            )
    return result


def _importar_fila(fila: dict, tasa, comision: Decimal, usuario: str, result: ImportResult):
    number = fila['numero_contenedor']
    existing = Contenedor.objects.filter(numero_contenedor=number).first()
    if existing:
        if existing.editado_manualmente:
            result.omitidos += 1
            result.errores.append(
                f'{fila.get("_row_number", "?")}: {number} omitido. '
                'Fue editado manualmente por un usuario.'
            )
            return
        if existing.archivado or existing.estado != 'TRANSITO':
            result.omitidos += 1
            return
        eta = fila.get('eta_actual')
        if eta and existing.eta_actual != eta:
            existing.eta_actual = eta
            existing.save(update_fields=['eta_actual', 'fecha_actualizacion'])
            result.actualizados += 1
            result.contenedores_actualizados.append(number)
        else:
            result.omitidos += 1
        return

    deposit = fila.get('deposito_planeado') or Decimal('0')
    historical_paid = fila.get('pagado_historico') or Decimal('0')
    settlement = fila.get('pago_liquidar') or Decimal('0')
    amounts = (deposit, historical_paid, settlement)
    if any(amount < 0 for amount in amounts):
        raise ValueError('Depósito y pagos importados no pueden ser negativos.')

    invoice_usd = fila.get('valor_factura_usd')
    invoice_eur = fila.get('valor_factura_eur') or fila.get('total_eur')
    if invoice_usd is None and invoice_eur is not None and tasa:
        net_eur = invoice_eur - comision
        if net_eur > 0:
            invoice_usd = (net_eur * Decimal(tasa.eur_usd)).quantize(Decimal('0.01'))
    if invoice_usd is None:
        if deposit > 0 and settlement > 0:
            invoice_usd = deposit + settlement
        elif historical_paid > 0 and settlement > 0:
            invoice_usd = historical_paid + settlement
        elif deposit > 0:
            invoice_usd = deposit
    if invoice_usd is None or invoice_usd <= 0:
        result.errores.append(
            f'{number}: falta un costo/factura positivo en USD o EUR con tasa disponible.'
        )
        result.omitidos += 1
        return
    if historical_paid > invoice_usd:
        result.errores.append(f'{number}: el monto pagado supera el costo de factura.')
        result.omitidos += 1
        return
    if deposit > invoice_usd:
        result.errores.append(f'{number}: el depósito planeado supera el costo de factura.')
        result.omitidos += 1
        return
    if (
        not fila.get('_has_deposito_column')
        and deposit == 0
        and historical_paid == 0
    ):
        deposit = (invoice_usd * Decimal('0.3')).quantize(Decimal('0.01'))

    supplier_name = _as_text(fila.get('proveedor'))
    product_name = _as_text(fila.get('producto'))
    if not supplier_name:
        result.errores.append(f'{number}: falta la Marca/Proveedor.')
        result.omitidos += 1
        return
    if not product_name:
        result.errores.append(f'{number}: falta el Producto.')
        result.omitidos += 1
        return

    carrier_name = _as_text(fila.get('naviera'))
    order_full = _as_text(fila.get('orden_numero'))
    order_number = order_full.rsplit('-', 1)[0] if '-' in order_full else order_full
    if not order_number:
        order_number = f'AUTO-{number}'
    existing_order = Orden.objects.select_related('proveedor').filter(
        numero=order_number,
    ).first()
    if existing_order and existing_order.proveedor.nombre != supplier_name:
        result.errores.append(
            f'{number}: la orden {order_number} pertenece a otro proveedor.'
        )
        result.omitidos += 1
        return

    supplier, _ = Proveedor.objects.get_or_create(
        nombre=supplier_name,
        defaults={
            'pais': 'Brasil',
            'requiere_naviera': bool(carrier_name),
        },
    )
    if not carrier_name and supplier.requiere_naviera:
        result.errores.append(f'{number}: el proveedor requiere una naviera.')
        result.omitidos += 1
        return

    carrier = None
    if carrier_name:
        carrier, _ = Naviera.objects.get_or_create(nombre=carrier_name)
    product, _ = Producto.objects.get_or_create(nombre=product_name)
    client_name = _as_text(fila.get('cliente'))
    client = None
    if client_name:
        client, _ = Cliente.objects.get_or_create(nombre=client_name)

    order, _ = Orden.objects.get_or_create(
        numero=order_number,
        defaults={
            'proveedor': supplier,
            'fecha': fila.get('eta_actual') or date.today(),
            'tipo': 'BRASIL',
        },
    )

    datos_excel = {
        key: _serialize_excel_value(value)
        for key, value in fila.items()
        if not key.startswith('_') and value is not None and value != ''
    }
    datos_excel.update({
        'orden_full': order_full,
        'orden_padre': order_number,
        'marca': supplier_name,
        'importadora': client_name,
    })

    container = Contenedor.objects.create(
        numero_contenedor=number,
        orden=order,
        proveedor=supplier,
        naviera=carrier,
        producto=product,
        bl=_as_text(fila.get('bl')),
        swb=_as_text(fila.get('swb')),
        precinto=_as_text(fila.get('precinto')),
        numero_manifiesto=_as_text(fila.get('numero_manifiesto')),
        eta_actual=fila.get('eta_actual'),
        fecha_zarpe=fila.get('fecha_zarpe'),
        valor_factura_usd=invoice_usd,
        valor_factura_eur=invoice_eur,
        flete_usd=fila.get('flete_usd') or Decimal('0'),
        seguro_usd=fila.get('seguro_usd') or Decimal('0'),
        gastos_extra_usd=fila.get('gastos_extra_usd') or Decimal('0'),
        cliente_final=client,
        datos_excel=datos_excel,
        formato_cajas=fila.get('formato_cajas', ''),
        cantidad_cajas=fila.get('cantidad_cajas'),
        peso=fila.get('peso'),
        fact_act=fila.get('fact_act', ''),
        deposito_a_pagar=fila.get('deposito_a_pagar') or Decimal('0'),
        pagado_excel=fila.get('pagado_excel') or Decimal('0'),
        pago_liquidar=settlement,
        estado='TRANSITO',
    )

    _generar_pagos(
        container, invoice_usd, deposit, historical_paid, usuario, result,
    )
    result.creados += 1
    result.contenedores_creados.append(number)


def _generar_pagos(
    contenedor: Contenedor,
    total: Decimal,
    deposito_planeado: Decimal,
    pagado: Decimal,
    usuario: str,
    result: ImportResult,
):
    fecha_vencimiento = contenedor.fecha_vencimiento_saldo()
    if pagado > 0:
        deposito_pagado = min(pagado, deposito_planeado) if deposito_planeado else pagado
        Pago.objects.create(
            contenedor=contenedor,
            tipo='DEPOSITO',
            estado='PAGADO',
            monto_usd=deposito_pagado,
            metodo='TRANSFERENCIA',
            creado_por=usuario,
            es_historico=True,
            notas='Pago histórico importado desde Excel; fecha real no disponible.',
        )
        result.pagos_historicos += 1
        saldo_pagado = pagado - deposito_pagado
        if saldo_pagado > 0:
            Pago.objects.create(
                contenedor=contenedor,
                tipo='SALDO',
                estado='PAGADO',
                monto_usd=saldo_pagado,
                metodo='TRANSFERENCIA',
                creado_por=usuario,
                es_historico=True,
                notas='Pago histórico importado desde Excel; fecha real no disponible.',
            )
            result.pagos_historicos += 1

    deposito_pendiente = max(deposito_planeado - pagado, Decimal('0'))
    if deposito_pendiente > 0:
        Pago.objects.create(
            contenedor=contenedor,
            tipo='DEPOSITO',
            estado='PENDIENTE',
            monto_usd=deposito_pendiente,
            fecha_vencimiento=fecha_vencimiento,
            creado_por=usuario,
            notas='Depósito pendiente importado desde Excel.',
        )
        result.pagos_pendientes += 1

    saldo_pendiente = total - max(deposito_planeado, pagado)
    if saldo_pendiente > 0:
        Pago.objects.create(
            contenedor=contenedor,
            tipo='SALDO',
            estado='PENDIENTE',
            monto_usd=saldo_pendiente,
            fecha_vencimiento=fecha_vencimiento,
            creado_por=usuario,
            notas='Saldo pendiente importado desde Excel.',
        )
        result.pagos_pendientes += 1
