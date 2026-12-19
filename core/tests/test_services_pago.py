"""Tests del servicio de aplicación de pagos."""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from core.models import (
    Contenedor, Naviera, Orden, Pago, Producto, Proveedor,
)
from core.services import aplicar_pago_a_contenedor, aplicar_pago_auto


class ServicioPagoTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.prov = Proveedor.objects.create(nombre='Proveedor X')
        cls.nav = Naviera.objects.create(nombre='Naviera Y')
        cls.prod = Producto.objects.create(nombre='Producto Z')
        cls.orden = Orden.objects.create(numero='ORD-X', proveedor=cls.prov, fecha=date.today())
        cls.cont = Contenedor.objects.create(
            numero_contenedor='TEST0000001',
            orden=cls.orden, proveedor=cls.prov, naviera=cls.nav,
            producto=cls.prod, valor_factura_usd=Decimal('1000'),
            datos_excel={'factura_importadora_usd': '1000'},
        )

    def test_pago_completo_crea_un_pago(self):
        Pago.objects.create(
            contenedor=self.cont, tipo='DEPOSITO', estado='PENDIENTE',
            monto_usd=Decimal('500'),
        )
        pagos = aplicar_pago_a_contenedor(self.cont, 'DEPOSITO', Decimal('500'))
        self.assertEqual(len(pagos), 1)
        self.assertEqual(pagos[0].estado, 'PAGADO')
        self.assertEqual(pagos[0].monto_usd, Decimal('500'))

    def test_pago_parcial_crea_residual(self):
        Pago.objects.create(
            contenedor=self.cont, tipo='DEPOSITO', estado='PENDIENTE',
            monto_usd=Decimal('1000'),
        )
        pagos = aplicar_pago_a_contenedor(self.cont, 'DEPOSITO', Decimal('300'))
        # Debe haber 1 PAGADO (300) + 1 PENDIENTE (700)
        self.assertEqual(len(pagos), 2)
        pagados = [p for p in pagos if p.estado == 'PAGADO']
        pendientes = [p for p in pagos if p.estado == 'PENDIENTE']
        self.assertEqual(len(pagados), 1)
        self.assertEqual(pagados[0].monto_usd, Decimal('300'))
        self.assertEqual(len(pendientes), 1)
        self.assertEqual(pendientes[0].monto_usd, Decimal('700'))

    def test_sobrepago_deposito_es_rechazado(self):
        Pago.objects.create(
            contenedor=self.cont, tipo='DEPOSITO', estado='PENDIENTE',
            monto_usd=Decimal('500'),
        )
        with self.assertRaises(ValueError):
            aplicar_pago_a_contenedor(self.cont, 'DEPOSITO', Decimal('800'))

    def test_pago_auto_aplica_deposito_antes_del_saldo(self):
        Pago.objects.create(
            contenedor=self.cont, tipo='DEPOSITO', estado='PENDIENTE',
            monto_usd=Decimal('250'),
        )
        Pago.objects.create(
            contenedor=self.cont, tipo='SALDO', estado='PENDIENTE',
            monto_usd=Decimal('750'),
        )

        pagos = aplicar_pago_auto(self.cont, Decimal('400'))

        pagados = [p for p in pagos if p.estado == 'PAGADO']
        pendientes = [p for p in pagos if p.estado == 'PENDIENTE']
        self.assertEqual(
            [(p.tipo, p.monto_usd) for p in pagados],
            [('DEPOSITO', Decimal('250')), ('SALDO', Decimal('150'))],
        )
        self.assertEqual(
            [(p.tipo, p.monto_usd) for p in pendientes],
            [('SALDO', Decimal('600'))],
        )

    def test_pago_auto_rechaza_sobrepago(self):
        Pago.objects.create(
            contenedor=self.cont, tipo='DEPOSITO', estado='PENDIENTE',
            monto_usd=Decimal('100'),
        )
        with self.assertRaises(ValueError):
            aplicar_pago_auto(self.cont, Decimal('100.01'))

    def test_monto_cero_falla(self):
        with self.assertRaises(ValueError):
            aplicar_pago_a_contenedor(self.cont, 'DEPOSITO', Decimal('0'))

    def test_monto_negativo_falla(self):
        with self.assertRaises(ValueError):
            aplicar_pago_a_contenedor(self.cont, 'DEPOSITO', Decimal('-100'))

    def test_costo_total_aplica_arancel_a_los_dos_metodos_de_importacion(self):
        self.assertEqual(self.cont.costo_arancel, Decimal('60.00'))
        self.assertEqual(self.cont.calcular_costo_total(), Decimal('1060.00'))

        self.cont.metodo_importacion = 'MIPYME_DIRECTA'
        self.assertEqual(self.cont.costo_arancel, Decimal('60.00'))
        self.assertEqual(self.cont.calcular_costo_total(), Decimal('1060.00'))
