"""Tests de invariantes del sistema (INV-01 a INV-15)."""
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase

from core.models import (
    Cliente, Contenedor, Credito, CuentaEmpresa, MovimientoCaja,
    Naviera, Orden, Pago, Producto, Proveedor,
    TasaCambio,
)
from core.services import aplicar_pago_a_contenedor, usar_credito


class InvariantsTest(TestCase):
    """Un test por invariante documentada."""

    @classmethod
    def setUpTestData(cls):
        cls.prov = Proveedor.objects.create(nombre='Lamex')
        cls.nav = Naviera.objects.create(nombre='CMA CGM', codigo='CMA')
        cls.prod = Producto.objects.create(nombre='Pollo')
        cls.cli = Cliente.objects.create(nombre='Cliente A')
        cls.orden = Orden.objects.create(
            numero='ORD-001', proveedor=cls.prov, fecha=date.today(),
        )
        cls.contenedor = Contenedor.objects.create(
            numero_contenedor='CMAU1234567',
            orden=cls.orden, proveedor=cls.prov, naviera=cls.nav,
            producto=cls.prod, valor_factura_usd=Decimal('10000'),
            eta_actual=date.today(),
        )

    # INV-01 / INV-02 / INV-03
    def test_total_pagado_y_saldo_coherentes(self):
        Pago.objects.create(
            contenedor=self.contenedor, tipo='DEPOSITO', estado='PENDIENTE',
            monto_usd=Decimal('3000'),
        )
        aplicar_pago_a_contenedor(
            self.contenedor, 'DEPOSITO', Decimal('3000'), usuario='test'
        )
        self.contenedor.refresh_from_db()
        self.assertEqual(self.contenedor.total_pagado(), Decimal('3000'))
        self.assertEqual(self.contenedor.saldo_pendiente(), Decimal('7000'))
        self.assertFalse(self.contenedor.pago_completo)

    def test_pago_completo_auto(self):
        Pago.objects.create(
            contenedor=self.contenedor, tipo='DEPOSITO', estado='PENDIENTE',
            monto_usd=Decimal('10000'),
        )
        aplicar_pago_a_contenedor(
            self.contenedor, 'DEPOSITO', Decimal('10000'), usuario='test'
        )
        self.contenedor.refresh_from_db()
        self.assertTrue(self.contenedor.pago_completo)
        self.assertEqual(self.contenedor.saldo_pendiente(), Decimal('0'))

    # INV-04 / INV-06 / INV-07 (signals de caja)
    def test_pago_pagado_crea_movimiento_caja(self):
        CuentaEmpresa.objects.create(nombre='Principal', saldo_inicial=Decimal('100000'))
        Pago.objects.create(
            contenedor=self.contenedor, tipo='DEPOSITO', estado='PENDIENTE',
            monto_usd=Decimal('5000'),
        )
        pago = aplicar_pago_a_contenedor(
            self.contenedor, 'DEPOSITO', Decimal('5000'), usuario='test'
        )[0]
        self.assertTrue(MovimientoCaja.objects.filter(pago=pago, tipo='EGRESO').exists())

    def test_pago_credito_no_crea_movimiento_caja(self):
        CuentaEmpresa.objects.create(nombre='Principal', saldo_inicial=Decimal('0'))
        credito = Credito.objects.create(
            proveedor=self.prov, monto_otorgado=Decimal('50000'),
            fecha_apertura=date.today(),
        )
        Pago.objects.create(
            contenedor=self.contenedor, tipo='DEPOSITO', estado='PENDIENTE',
            monto_usd=Decimal('5000'),
        )
        pago = aplicar_pago_a_contenedor(
            self.contenedor, 'DEPOSITO', Decimal('5000'),
            metodo='CREDITO', credito=credito, usuario='test',
        )[0]
        self.assertFalse(MovimientoCaja.objects.filter(pago=pago).exists())

    def test_pago_eliminado_elimina_movimiento(self):
        CuentaEmpresa.objects.create(nombre='Principal', saldo_inicial=Decimal('100000'))
        Pago.objects.create(
            contenedor=self.contenedor, tipo='DEPOSITO', estado='PENDIENTE',
            monto_usd=Decimal('5000'),
        )
        pago = aplicar_pago_a_contenedor(
            self.contenedor, 'DEPOSITO', Decimal('5000'), usuario='test'
        )[0]
        self.assertTrue(MovimientoCaja.objects.filter(pago=pago).exists())
        pago.delete()
        self.assertFalse(MovimientoCaja.objects.filter(pago_id=pago.pk).exists())

    # INV-08 (crédito)
    def test_inv_08_credito_usado_mas_disponible_igual_otorgado(self):
        credito = Credito.objects.create(
            proveedor=self.prov, monto_otorgado=Decimal('10000'),
            fecha_apertura=date.today(),
        )
        usar_credito(credito, Decimal('3000'))
        credito.refresh_from_db()
        self.assertEqual(
            credito.monto_usado + credito.monto_disponible(),
            credito.monto_otorgado,
        )

    # INV-10 (reutilización de PENDING)
    def test_inv_10_pago_consume_pending(self):
        # Crear un PENDING manual
        pend = Pago.objects.create(
            contenedor=self.contenedor, tipo='DEPOSITO', estado='PENDIENTE',
            monto_usd=Decimal('2000'),
        )
        # Aplicar pago del mismo monto
        resultado = aplicar_pago_a_contenedor(
            self.contenedor, 'DEPOSITO', Decimal('2000'), usuario='test'
        )
        # Debe haber reutilizado el PENDING, no creado uno nuevo
        self.assertEqual(len(resultado), 1)
        self.assertEqual(resultado[0].pk, pend.pk)
        pend.refresh_from_db()
        self.assertEqual(pend.estado, 'PAGADO')

    # INV-11 (contenedor DETENIDO no cambia por tracking)
    def test_inv_11_detenido_no_transiciona(self):
        self.contenedor.transicionar_a('DETENIDO')
        with self.assertRaises(ValueError):
            self.contenedor.transicionar_a('ARRIBADO')

    # INV-12 (resolver incidencia vuelve al estado previo)
    def test_inv_12_resolver_incidencia_vuelve_estado(self):
        self.contenedor.transicionar_a('DETENIDO')
        self.assertEqual(self.contenedor.estado_al_momento, 'TRANSITO')
        self.contenedor.transicionar_a('TRANSITO')
        self.assertEqual(self.contenedor.estado, 'TRANSITO')
        self.assertEqual(self.contenedor.estado_al_momento, '')

    def test_precio_venta_eur_se_fija_en_usd_al_cerrar(self):
        tasa = TasaCambio.objects.create(
            fecha=date.today(),
            eur_usd=Decimal('1.1000'),
        )
        self.contenedor.estado = 'NACIONALIZADO'
        self.contenedor.precio_venta_eur = Decimal('100.00')
        self.contenedor.save(update_fields=['estado', 'precio_venta_eur'])

        self.contenedor.transicionar_a('CERRADO')

        self.contenedor.refresh_from_db()
        self.assertEqual(self.contenedor.precio_venta_usd, Decimal('110.00'))
        self.assertEqual(self.contenedor.tasa_cambio_cierre, tasa.eur_usd)
