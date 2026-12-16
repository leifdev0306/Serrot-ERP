"""Pruebas del parser y la reimportación segura de hojas Excel."""
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO, StringIO

from openpyxl import Workbook
from django.conf import settings
from django.core.management import call_command
from django.test import TestCase

from core.models import (
    Cliente, Contenedor, CuentaEmpresa, MovimientoCaja, Orden, Pago,
)
from core.services.excel import _normalize_header, importar_excel, parse_excel


def build_workbook(eta):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.append([
        'Nº Contenedor', 'Nº Orden', 'Proveedor', 'Naviera', 'Producto',
        'ETA', 'Factura USD',
    ])
    worksheet.append([
        'CMAU1234567', 'ORD-EXCEL', 'Proveedor Excel', 'CMA', 'Producto Excel',
        eta, '1200.50',
    ])
    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    return stream


def build_lamex_workbook(eta):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.append(['Tabla 1'])
    worksheet.append([
        'Número contrato', 'PRODUCTO', 'Marca', 'Formato (cajas)',
        'Cantidad de cajas', 'ETA', 'Container', 'Naviera', 'Importadora',
        'Peso', 'Fact act', 'Costo', 'Depósito a pagar', 'Pagado',
        'Pago para liquidar saldo', 'SWB', 'Buque', 'ETS', 'Consignee',
        'Notify', 'Responsable', 'Info Extra', 'Telex Release',
        'Courier Number', 'Ship Period', 'Precio de Venta EUR', 'Payment Status',
    ])
    worksheet.append([
        '18052-01', 'POLLO', 'SEARA', '10 x 1 kg', 100, eta,
        'CGMU5367769', 'CMA CGM', 'SERIC', 1000, 'Ok', 29406.70,
        9500, 9500, 19906.70, 'SWB-001', 'Vessel One', eta - timedelta(days=2),
        'Consignee One', 'Notify One', 'CA', 'Docs Sent', 'Released',
        'DHL-123', '2026-09', 35000.00, 'Pending',
    ])
    worksheet.append([
        '18052-13', 'POLLO', 'SEARA', '10 x 1 kg', 100, eta,
        'CGMU5367769', 'CMA CGM', 'SERIC', 1000, 'Ok', 29406.70,
        500, 0, 500, 'SWB-002', 'Vessel Two', eta - timedelta(days=1),
        'Consignee Two', 'Notify Two', 'BAR', 'TR OK', 'Released',
        'DHL-456', '2026-10', 36000.00, 'Paid',
    ])
    worksheet.append([None, '=SUM(1, 1)'])
    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    return stream


class ExcelImportTest(TestCase):
    def test_normaliza_header_con_acentos_y_simbolos(self):
        self.assertEqual(_normalize_header('No. Contenedor'), 'no_contenedor')
        self.assertEqual(_normalize_header('Fecha de Zarpe'), 'fecha_de_zarpe')

    def test_crea_contenedor_y_reimporta_solo_eta(self):
        first_eta = settings.ETA_MINIMA_CONTENEDORES + timedelta(days=1)
        first = importar_excel(build_workbook(first_eta), usuario='tester')
        self.assertEqual(first.creados, 1, first.errores)
        self.assertEqual(Pago.objects.filter(estado='PENDIENTE').count(), 2)

        contenedor = Contenedor.objects.get(numero_contenedor='CMAU1234567')
        contenedor.pago_completo = True
        contenedor.save(update_fields=['pago_completo'])
        second_eta = first_eta + timedelta(days=2)
        second = importar_excel(build_workbook(second_eta), usuario='tester')

        contenedor.refresh_from_db()
        self.assertEqual(second.actualizados, 1)
        self.assertEqual(contenedor.eta_actual, second_eta)
        self.assertTrue(contenedor.pago_completo)
        self.assertEqual(Pago.objects.filter(contenedor=contenedor).count(), 2)
        self.assertEqual(contenedor.valor_factura_usd, Decimal('1200.50'))

    def test_detecta_headers_desplazados_y_omite_filas_spacer(self):
        eta = settings.ETA_MINIMA_CONTENEDORES + timedelta(days=1)
        result = parse_excel(build_lamex_workbook(eta))

        self.assertTrue(result.ok, result.errores)
        self.assertEqual(result.header_row_index, 1)
        self.assertEqual(len(result.filas), 1)
        self.assertEqual(result.duplicados, [
            'Fila 4: CGMU5367769 duplicado dentro del archivo; se ignora.',
        ])
        self.assertEqual(result.filas[0]['orden_numero'], '18052-01')
        self.assertEqual(result.filas[0]['valor_factura_usd'], Decimal('29406.70'))
        self.assertEqual(result.filas[0]['pagado_historico'], Decimal('9500.00'))

    def test_importa_cliente_y_pagos_historicos_sin_afectar_caja(self):
        eta = settings.ETA_MINIMA_CONTENEDORES + timedelta(days=1)
        cuenta = CuentaEmpresa.objects.create(
            nombre='Cuenta de prueba', saldo_inicial=Decimal('500000.00'),
        )

        result = importar_excel(build_lamex_workbook(eta), usuario='tester')

        self.assertEqual(result.creados, 1, result.errores)
        self.assertEqual(result.omitidos, 1)
        self.assertEqual(len(result.duplicados), 1)
        self.assertEqual(result.pagos_historicos, 1)
        self.assertEqual(result.pagos_pendientes, 1)
        self.assertEqual(MovimientoCaja.objects.count(), 0)
        cuenta.refresh_from_db()
        self.assertEqual(cuenta.saldo_actual(), Decimal('500000.00'))

        contenedor = Contenedor.objects.get(numero_contenedor='CGMU5367769')
        self.assertEqual(contenedor.orden.numero, '18052')
        self.assertEqual(contenedor.orden.proveedor.nombre, 'SEARA')
        self.assertEqual(contenedor.cliente_final, Cliente.objects.get(nombre='SERIC'))
        self.assertEqual(contenedor.valor_factura_usd, Decimal('29406.70'))
        self.assertEqual(contenedor.datos_excel['fact_act_status'], 'Ok')
        self.assertEqual(contenedor.datos_excel['orden_full'], '18052-01')
        self.assertEqual(contenedor.numero_orden_completa, '18052-01')
        self.assertEqual(contenedor.formato_cajas, '10 x 1 kg')
        self.assertEqual(contenedor.cantidad_cajas, 100)
        self.assertEqual(contenedor.peso, Decimal('1000.00'))
        self.assertEqual(contenedor.fact_act, 'Ok')
        self.assertEqual(contenedor.deposito_a_pagar, Decimal('9500.00'))
        self.assertEqual(contenedor.pagado_excel, Decimal('9500.00'))
        self.assertEqual(contenedor.pago_liquidar, Decimal('19906.70'))
        self.assertEqual(contenedor.barco, 'Vessel One')
        self.assertEqual(contenedor.ets, eta - timedelta(days=2))
        self.assertEqual(contenedor.consignatario, 'Consignee One')
        self.assertEqual(contenedor.notify, 'Notify One')
        self.assertEqual(contenedor.responsable, 'CA')
        self.assertEqual(contenedor.estado_documental, 'Docs Sent')
        self.assertEqual(contenedor.telex_release, 'Released')
        self.assertEqual(contenedor.courier_number, 'DHL-123')
        self.assertEqual(contenedor.ship_period, '2026-09')
        self.assertEqual(contenedor.precio_venta_eur, Decimal('35000.00'))
        self.assertEqual(contenedor.datos_excel['estado_pago'], 'Pending')

        historico = Pago.objects.get(contenedor=contenedor, estado='PAGADO')
        pendiente = Pago.objects.get(contenedor=contenedor, estado='PENDIENTE')
        self.assertTrue(historico.es_historico)
        self.assertEqual(historico.monto_usd, Decimal('9500.00'))
        self.assertEqual(pendiente.monto_usd, Decimal('19906.70'))
        output = StringIO()
        call_command('check_consistency', stdout=output)
        self.assertIn('Todas las invariantes OK', output.getvalue())

    def test_import_as_non_admin_does_not_set_sale_prices(self):
        eta = settings.ETA_MINIMA_CONTENEDORES + timedelta(days=1)

        result = importar_excel(
            build_lamex_workbook(eta),
            usuario='operator',
            permitir_precios=False,
        )

        self.assertEqual(result.creados, 1, result.errores)
        contenedor = Contenedor.objects.get(numero_contenedor='CGMU5367769')
        self.assertIsNone(contenedor.precio_venta_usd)
        self.assertIsNone(contenedor.precio_venta_eur)

    def test_reimport_omits_manually_edited_container_without_overwriting_fields(self):
        first_eta = settings.ETA_MINIMA_CONTENEDORES + timedelta(days=1)
        importar_excel(build_lamex_workbook(first_eta), usuario='tester')
        contenedor = Contenedor.objects.get(numero_contenedor='CGMU5367769')
        contenedor.editado_manualmente = True
        contenedor.peso = Decimal('1234.50')
        contenedor.save(update_fields=['editado_manualmente', 'peso'])

        second_eta = first_eta + timedelta(days=3)
        result = importar_excel(build_lamex_workbook(second_eta), usuario='tester')

        contenedor.refresh_from_db()
        self.assertEqual(result.omitidos, 2)
        self.assertEqual(contenedor.eta_actual, first_eta)
        self.assertEqual(contenedor.peso, Decimal('1234.50'))

    def test_import_only_accepts_eta_strictly_after_cutoff(self):
        on_cutoff = importar_excel(
            build_workbook(settings.ETA_MINIMA_CONTENEDORES),
            usuario='tester',
        )
        after_cutoff = importar_excel(
            build_workbook(settings.ETA_MINIMA_CONTENEDORES + timedelta(days=1)),
            usuario='tester',
        )

        self.assertEqual(on_cutoff.creados, 0)
        self.assertEqual(on_cutoff.omitidos, 1)
        self.assertEqual(after_cutoff.creados, 1, after_cutoff.errores)
        self.assertEqual(
            Contenedor.objects.get(numero_contenedor='CMAU1234567').eta_actual,
            settings.ETA_MINIMA_CONTENEDORES + timedelta(days=1),
        )

    def test_falla_si_no_hay_headers_reconocibles_suficientes(self):
        workbook = Workbook()
        workbook.active.append(['Columna desconocida', 'Proveedor'])
        workbook.active.append(['CMAU1234567', 'Proveedor Excel'])
        stream = BytesIO()
        workbook.save(stream)
        stream.seek(0)

        result = parse_excel(stream)
        self.assertFalse(result.ok)
        self.assertTrue(any('No se detectó' in error for error in result.errores))

    def test_archivo_corrupto_devuelve_error_de_parseo(self):
        result = parse_excel(BytesIO(b'not an xlsx file'))
        self.assertFalse(result.ok)
        self.assertTrue(any('No se pudo abrir' in error for error in result.errores))
