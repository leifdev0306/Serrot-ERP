"""Generación de documentos PDF mediante WeasyPrint."""
from io import BytesIO

from django.template.loader import render_to_string

def _render_pdf(template: str, context: dict) -> BytesIO:
    try:
        from weasyprint import HTML
    except (ImportError, OSError) as exc:
        raise RuntimeError(
            'WeasyPrint no está disponible; instala sus dependencias del sistema.'
        ) from exc
    html = render_to_string(template, context)
    output = BytesIO()
    HTML(string=html).write_pdf(output)
    output.seek(0)
    return output


def informe_pago_pdf(contenedor, movimientos):
    return _render_pdf('pagos/informes/pdf.html', {
        'contenedor': contenedor, 'movimientos': movimientos,
    })


def reporte_financiero_pdf(context: dict):
    return _render_pdf('finanzas/reportes/pdf.html', context)


def facturas_bulk_pdf(contenedores):
    return _render_pdf('facturacion/facturas_bulk_pdf.html', {
        'contenedores': contenedores,
    })
