"""Exportaciones a Excel."""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill


def _style_header(ws):
    for cell in ws[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='3B82F6')
        cell.alignment = Alignment(horizontal='center')


def _as_bytes(workbook):
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output


def exportar_contenedores(qs) -> BytesIO:
    workbook = Workbook()
    ws = workbook.active
    ws.title = 'Contenedores'
    ws.append([
        'Nº', 'Orden', 'Proveedor', 'Naviera', 'Producto', 'Estado', 'ETA',
        'Factura USD', 'Total pagado', 'Saldo', 'Pago completo', 'Archivado',
    ])
    _style_header(ws)
    for contenedor in qs:
        ws.append([
            contenedor.numero_contenedor,
            contenedor.numero_orden_completa,
            contenedor.proveedor.nombre,
            contenedor.naviera.nombre if contenedor.naviera else 'S/N',
            contenedor.producto.nombre,
            contenedor.get_estado_display(),
            contenedor.eta_actual.isoformat() if contenedor.eta_actual else '',
            float(contenedor.valor_factura_usd),
            float(contenedor.total_pagado()),
            float(contenedor.saldo_pendiente()),
            'Sí' if contenedor.pago_completo else 'No',
            'Sí' if contenedor.archivado else 'No',
        ])
    for column in ws.columns:
        max_length = max(len(str(cell.value or '')) for cell in column)
        ws.column_dimensions[column[0].column_letter].width = max(12, max_length + 2)
    return _as_bytes(workbook)


def exportar_pagos(qs) -> BytesIO:
    workbook = Workbook()
    ws = workbook.active
    ws.title = 'Pagos'
    ws.append([
        'ID', 'Contenedor', 'Tipo', 'Estado', 'Monto USD', 'Método',
        'Fecha pago', 'Fecha vencimiento', 'Ref', 'Creado por',
    ])
    _style_header(ws)
    for pago in qs:
        ws.append([
            pago.id,
            pago.contenedor.numero_contenedor if pago.contenedor else '—',
            pago.get_tipo_display(),
            pago.get_estado_display(),
            float(pago.monto_usd),
            pago.get_metodo_display(),
            pago.fecha_pago.isoformat() if pago.fecha_pago else '',
            pago.fecha_vencimiento.isoformat() if pago.fecha_vencimiento else '',
            pago.numero_referencia,
            pago.creado_por,
        ])
    return _as_bytes(workbook)
