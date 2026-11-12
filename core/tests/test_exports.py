"""Pruebas de estructura de los archivos Excel exportados."""
from io import BytesIO

from django.test import SimpleTestCase
from openpyxl import load_workbook

from core.exports.excel import exportar_pagos


class ExcelExportTest(SimpleTestCase):
    def test_export_pagos_genera_libro_con_encabezados(self):
        stream = exportar_pagos([])
        self.assertIsInstance(stream, BytesIO)
        workbook = load_workbook(stream, read_only=True)
        self.assertEqual(workbook.active.title, 'Pagos')
        self.assertEqual(workbook.active['A1'].value, 'ID')
        self.assertEqual(workbook.active['J1'].value, 'Creado por')
        workbook.close()
