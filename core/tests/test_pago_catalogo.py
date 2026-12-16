"""Pruebas del catálogo filtrable y el registro de pagos de una sola página."""
import json
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase

from core.forms import PagoCatalogoForm
from core.models import (
    Contenedor, Credito, MovimientoCredito, Naviera, Orden, Pago, PerfilUsuario,
    Producto, Proveedor, SaldoAFavor, TasaCambio,
)


class PagoCatalogoTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.proveedor = Proveedor.objects.create(nombre='Proveedor catálogo')
        cls.naviera = Naviera.objects.create(nombre='Naviera catálogo')
        cls.producto = Producto.objects.create(nombre='Producto catálogo')
        cls.orden = Orden.objects.create(
            numero='ORD-CATALOGO',
            proveedor=cls.proveedor,
            fecha=date.today(),
        )
        cls.user = User.objects.create_user(username='pago-operator', password='test')
        PerfilUsuario.objects.get_or_create(usuario=cls.user, defaults={'rol': 'OPERADOR'})

    def crear_contenedor(self, numero='CAT00000001', valor='100.00'):
        return Contenedor.objects.create(
            numero_contenedor=numero,
            orden=self.orden,
            proveedor=self.proveedor,
            naviera=self.naviera,
            producto=self.producto,
            valor_factura_usd=Decimal(valor),
            eta_actual=settings.ETA_MINIMA_CONTENEDORES + timedelta(days=1),
        )

    def crear_pendiente(self, contenedor, tipo, monto):
        return Pago.objects.create(
            contenedor=contenedor,
            tipo=tipo,
            estado='PENDIENTE',
            monto_usd=Decimal(monto),
        )

    def crear_credito_principal(self, disponible, tasa='1.0000'):
        credit = Credito.obtener_linea_principal()
        credit.monto_otorgado = Decimal('200000.00')
        credit.monto_usado = credit.monto_otorgado - Decimal(disponible)
        credit.save(update_fields=['monto_otorgado', 'monto_usado'])
        TasaCambio.objects.update_or_create(
            fecha=date.today(),
            defaults={'eur_usd': Decimal(tasa)},
        )
        return credit

    def form_data(self, container, amount, budget='100.00', mode='AUTO', **extra):
        data = {
            'monto_presupuesto': budget,
            'tipo_pago': mode,
            'metodo_pago': 'TRANSFERENCIA',
            'asignaciones': json.dumps([{
                'tipo': 'contenedor',
                'id': container.pk,
                'monto': amount,
            }]),
        }
        data.update(extra)
        return data

    def test_credito_principal_es_unico_y_tiene_limite_fijo(self):
        first = Credito.obtener_linea_principal()
        second = Credito.obtener_linea_principal()

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(first.monto_otorgado, Decimal('200000.00'))
        self.assertEqual(Credito.objects.filter(es_principal=True).count(), 1)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Credito.objects.filter(pk=first.pk).update(
                    monto_otorgado=Decimal('199999.99'),
                )

    def test_form_accepts_budget_rounding_tolerance_only(self):
        container = self.crear_contenedor()
        self.crear_pendiente(container, 'DEPOSITO', '20.00')

        within_tolerance = PagoCatalogoForm(
            self.form_data(container, '10.02', budget='10.00'),
        )
        outside_tolerance = PagoCatalogoForm(
            self.form_data(container, '10.03', budget='10.00'),
        )

        self.assertTrue(within_tolerance.is_valid(), within_tolerance.errors)
        self.assertFalse(outside_tolerance.is_valid())

    def test_form_rejects_duplicate_and_subcent_assignments(self):
        container = self.crear_contenedor()
        self.crear_pendiente(container, 'DEPOSITO', '20.00')
        duplicated = self.form_data(container, '1.00')
        duplicated['asignaciones'] = json.dumps([
            {'tipo': 'contenedor', 'id': container.pk, 'monto': '1.00'},
            {'tipo': 'contenedor', 'id': container.pk, 'monto': '2.00'},
        ])
        subcent = self.form_data(container, '1.001')

        self.assertFalse(PagoCatalogoForm(duplicated).is_valid())
        self.assertFalse(PagoCatalogoForm(subcent).is_valid())

    def test_mode_limit_is_checked_against_pending_type(self):
        container = self.crear_contenedor()
        self.crear_pendiente(container, 'DEPOSITO', '20.00')

        form = PagoCatalogoForm(
            self.form_data(container, '20.01', mode='DEPOSITO'),
        )

        self.assertFalse(form.is_valid())

    def test_catalogue_is_filtered_and_paginated_server_side(self):
        for index in range(21):
            container = self.crear_contenedor(f'CAT{index:08d}')
            self.crear_pendiente(container, 'DEPOSITO', '10.00')
        no_deposit = self.crear_contenedor('CAT-NO-DEPOSIT')
        self.crear_pendiente(no_deposit, 'SALDO', '10.00')
        self.client.force_login(self.user)

        response = self.client.get('/pagos/nuevo/?modo=DEPOSITO')
        partial = self.client.get('/pagos/catalogo/?modo=DEPOSITO&page=2')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_resultados'], 21)
        self.assertEqual(len(response.context['page_obj']), 20)
        self.assertNotContains(response, 'CAT-NO-DEPOSIT')
        self.assertContains(response, 'Producto catálogo')
        self.assertEqual(partial.status_code, 200)
        self.assertEqual(partial.context['total_resultados'], 21)
        self.assertEqual(len(partial.context['page_obj']), 1)

    def test_catalogue_excludes_eta_on_or_before_cutoff_and_preselects_linked_container(self):
        eligible = self.crear_contenedor('CAT-ELIGIBLE')
        self.crear_pendiente(eligible, 'DEPOSITO', '10.00')
        at_cutoff = self.crear_contenedor('CAT-CUTOFF')
        at_cutoff.eta_actual = settings.ETA_MINIMA_CONTENEDORES
        at_cutoff.save(update_fields=['eta_actual'])
        self.crear_pendiente(at_cutoff, 'DEPOSITO', '10.00')
        self.client.force_login(self.user)

        catalog = self.client.get('/pagos/nuevo/?modo=DEPOSITO')
        linked = self.client.get(f'/pagos/nuevo/?contenedor={eligible.pk}')

        self.assertEqual(catalog.context['total_resultados'], 1)
        self.assertEqual(linked.context['initial_container_id'], eligible.pk)
        self.assertContains(linked, 'initialContainerId')
        self.assertNotContains(catalog, 'CAT-CUTOFF')
        self.assertFalse(
            PagoCatalogoForm(
                self.form_data(at_cutoff, '1.00', mode='DEPOSITO'),
            ).is_valid(),
        )

    def test_available_favorable_balance_is_shown_in_payment_wizard(self):
        SaldoAFavor.objects.create(
            tipo='GENERADO',
            monto=Decimal('125.50'),
        )
        self.client.force_login(self.user)

        response = self.client.get('/pagos/nuevo/')

        self.assertEqual(response.context['saldo_favor'], Decimal('125.50'))
        self.assertContains(response, 'Saldo a favor')
        self.assertContains(response, 'id="use-saldo-favor"')

    def test_auto_post_splits_between_deposit_and_balance_atomically(self):
        container = self.crear_contenedor()
        self.crear_pendiente(container, 'DEPOSITO', '20.00')
        self.crear_pendiente(container, 'SALDO', '30.00')
        self.client.force_login(self.user)

        response = self.client.post('/pagos/nuevo/', {
            **self.form_data(container, '35.00', budget='35.00'),
            'fecha_pago': date.today().isoformat(),
        })

        self.assertRedirects(response, '/pagos/')
        payments = list(Pago.objects.filter(contenedor=container).order_by('tipo', 'estado'))
        paid = {
            (payment.tipo, payment.estado): payment.monto_usd
            for payment in payments
        }
        self.assertEqual(paid[('DEPOSITO', 'PAGADO')], Decimal('20.00'))
        self.assertEqual(paid[('SALDO', 'PAGADO')], Decimal('15.00'))
        self.assertEqual(paid[('SALDO', 'PENDIENTE')], Decimal('15.00'))

    def test_expense_extra_can_be_paid_without_pending_balance(self):
        container = self.crear_contenedor()
        self.client.force_login(self.user)

        response = self.client.post('/pagos/nuevo/', self.form_data(
            container,
            '25.00',
            budget='25.00',
            mode='GASTO_EXTRA',
        ))

        self.assertRedirects(response, '/pagos/')
        expense = Pago.objects.get(contenedor=container)
        self.assertEqual(expense.tipo, 'GASTO_EXTRA')
        self.assertEqual(expense.estado, 'PAGADO')
        self.assertEqual(expense.monto_usd, Decimal('25.00'))

    def test_credit_payment_records_usage_once(self):
        container = self.crear_contenedor()
        self.crear_pendiente(container, 'DEPOSITO', '20.00')
        credit = self.crear_credito_principal('200000.00', '2.0000')
        self.client.force_login(self.user)
        data = self.form_data(
            container,
            '10.00',
            budget='10.00',
            metodo_pago='CREDITO',
            credito_id=credit.pk,
        )

        response = self.client.post('/pagos/nuevo/', data)

        self.assertRedirects(response, '/pagos/')
        credit.refresh_from_db()
        self.assertEqual(credit.monto_usado, Decimal('5.00'))
        self.assertEqual(MovimientoCredito.objects.filter(credito=credit, tipo='USO').count(), 1)

    def test_credito_compara_disponible_eur_con_pago_usd_al_cambio_vigente(self):
        container = self.crear_contenedor()
        self.crear_pendiente(container, 'DEPOSITO', '20.00')
        credit = self.crear_credito_principal('4.99', '2.0000')

        form = PagoCatalogoForm(self.form_data(
            container,
            '10.00',
            budget='10.00',
            metodo_pago='CREDITO',
            credito_id=credit.pk,
        ))

        self.assertFalse(form.is_valid())
        self.assertIn('Crédito insuficiente.', str(form.errors))

    def test_budget_excess_creates_auditable_favorable_balance(self):
        container = self.crear_contenedor()
        self.crear_pendiente(container, 'DEPOSITO', '80.00')
        self.client.force_login(self.user)

        response = self.client.post('/pagos/nuevo/', self.form_data(
            container,
            '80.00',
            budget='100.00',
        ))

        self.assertRedirects(response, '/pagos/')
        balance = SaldoAFavor.objects.get(tipo='GENERADO')
        self.assertEqual(balance.monto, Decimal('20.00'))
        self.assertEqual(balance.pago_origen.contenedor, container)
        self.assertEqual(balance.creado_por, self.user.username)
        self.assertEqual(SaldoAFavor.total_disponible(), Decimal('20.00'))

    def test_saldo_favor_is_consumed_once_without_cash_outflow(self):
        container = self.crear_contenedor()
        self.crear_pendiente(container, 'DEPOSITO', '80.00')
        SaldoAFavor.objects.create(
            tipo='GENERADO',
            monto=Decimal('100.00'),
            notas='Excedente inicial',
        )
        self.client.force_login(self.user)

        response = self.client.post('/pagos/nuevo/', self.form_data(
            container,
            '60.00',
            budget='100.00',
            metodo_pago='SALDO_FAVOR',
        ))

        self.assertRedirects(response, '/pagos/')
        usage = SaldoAFavor.objects.get(tipo='USADO')
        self.assertEqual(usage.monto, Decimal('60.00'))
        self.assertEqual(usage.pago_origen.contenedor, container)
        self.assertEqual(SaldoAFavor.total_disponible(), Decimal('40.00'))
        payment = Pago.objects.get(contenedor=container, estado='PAGADO')
        self.assertEqual(payment.metodo, 'SALDO_FAVOR')
        self.assertFalse(payment.movimientos_caja.exists())

    def test_credit_budget_draws_the_excess_that_becomes_favorable_balance(self):
        container = self.crear_contenedor()
        self.crear_pendiente(container, 'DEPOSITO', '80.00')
        credit = self.crear_credito_principal('200000.00')
        self.client.force_login(self.user)

        response = self.client.post('/pagos/nuevo/', self.form_data(
            container,
            '80.00',
            budget='100.00',
            metodo_pago='CREDITO',
            credito_id=credit.pk,
        ))

        self.assertRedirects(response, '/pagos/')
        credit.refresh_from_db()
        self.assertEqual(credit.monto_usado, Decimal('100.00'))
        self.assertEqual(SaldoAFavor.total_disponible(), Decimal('20.00'))

    def test_invalid_post_keeps_assignments_for_correction(self):
        container = self.crear_contenedor()
        self.crear_pendiente(container, 'DEPOSITO', '20.00')
        credit = self.crear_credito_principal('5.00')
        self.client.force_login(self.user)

        response = self.client.post('/pagos/nuevo/', self.form_data(
            container,
            '10.00',
            budget='10.00',
            metodo_pago='CREDITO',
            credito_id=credit.pk,
        ))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['initial_budget'], '10.00')
        self.assertEqual(
            response.context['initial_assignments'][0]['amount'],
            '10.00',
        )
        self.assertContains(response, 'Crédito insuficiente.')
