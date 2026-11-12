"""Pruebas E2E de flujos principales."""
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase

from core.models import (
    Contenedor, CuentaEmpresa, CierreCaja, MovimientoCaja, Naviera,
    Orden, Pago, Producto, Proveedor,
)
from core.services import aplicar_pago_a_contenedor


class E2EFlujosTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.proveedor = Proveedor.objects.create(nombre='Lamex')
        cls.naviera = Naviera.objects.create(nombre='CMA', codigo='CMA')
        cls.producto = Producto.objects.create(nombre='Pollo')
        cls.orden = Orden.objects.create(
            numero='ORD-E2E', proveedor=cls.proveedor, fecha=date.today(),
        )
        cls.cuenta = CuentaEmpresa.objects.create(
            nombre='Principal', saldo_inicial=Decimal('50000'),
        )

    def crear_contenedor(self, numero='CMA1234567'):
        return Contenedor.objects.create(
            numero_contenedor=numero,
            orden=self.orden,
            proveedor=self.proveedor,
            naviera=self.naviera,
            producto=self.producto,
            valor_factura_usd=Decimal('10000'),
            eta_actual=date.today() + timedelta(days=15),
        )

    def test_pago_actualiza_caja_y_estado_de_pago(self):
        contenedor = self.crear_contenedor()
        Pago.objects.create(
            contenedor=contenedor, tipo='DEPOSITO', estado='PENDIENTE',
            monto_usd=Decimal('3000'),
        )
        Pago.objects.create(
            contenedor=contenedor, tipo='SALDO', estado='PENDIENTE',
            monto_usd=Decimal('7000'),
        )
        aplicar_pago_a_contenedor(contenedor, 'DEPOSITO', Decimal('3000'))
        aplicar_pago_a_contenedor(contenedor, 'SALDO', Decimal('7000'))
        contenedor.refresh_from_db()
        self.assertTrue(contenedor.pago_completo)
        self.assertEqual(self.cuenta.saldo_actual(), Decimal('40000'))
        self.assertEqual(MovimientoCaja.objects.filter(tipo='EGRESO').count(), 2)

    def test_cierre_calcula_diferencia(self):
        cierre = CierreCaja.objects.create(
            fecha=date.today(),
            saldo_sistema=Decimal('50000'),
            saldo_banco=Decimal('49900'),
        )
        self.assertEqual(cierre.diferencia, Decimal('-100'))

    def test_pago_de_orden_se_distribuye_proporcionalmente(self):
        from core.services import aplicar_pago_a_orden

        contenedores = [
            self.crear_contenedor(f'DIST{i:05d}') for i in range(3)
        ]
        aplicar_pago_a_orden(self.orden, Decimal('500'))
        for contenedor in contenedores:
            self.assertEqual(contenedor.total_pagado(), Decimal('166.67'))
