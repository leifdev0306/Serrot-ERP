from datetime import date
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class CreditMergeMigrationTest(TransactionTestCase):
    migrate_from = ('core', '0004_alter_pago_metodo_saldoafavor')
    migrate_to = ('core', '0005_contenedor_barco_contenedor_consignatario_and_more')

    def setUp(self):
        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_from])
        old_apps = executor.loader.project_state([self.migrate_from]).apps
        Credito = old_apps.get_model('core', 'Credito')
        MovimientoCredito = old_apps.get_model('core', 'MovimientoCredito')
        Pago = old_apps.get_model('core', 'Pago')
        Proveedor = old_apps.get_model('core', 'Proveedor')

        Credito.objects.all().delete()
        proveedor = Proveedor.objects.create(nombre='Proveedor crédito migration')
        self.credit_ids = []
        for used in (Decimal('10.00'), Decimal('20.00')):
            credit = Credito.objects.create(
                proveedor=proveedor,
                monto_otorgado=Decimal('50000.00'),
                monto_usado=used,
                fecha_apertura=date.today(),
                activo=True,
            )
            self.credit_ids.append(credit.pk)
            MovimientoCredito.objects.create(
                credito=credit,
                tipo='USO',
                monto=used,
                saldo_antes=Decimal('50000.00'),
                saldo_despues=Decimal('50000.00') - used,
            )
            Pago.objects.create(
                credito=credit,
                tipo='DEPOSITO',
                monto_usd=used,
            )

        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_to])
        self.apps = MigrationExecutor(connection).loader.project_state(
            [self.migrate_to],
        ).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_active_balances_and_references_are_consolidated(self):
        Credito = self.apps.get_model('core', 'Credito')
        MovimientoCredito = self.apps.get_model('core', 'MovimientoCredito')
        Pago = self.apps.get_model('core', 'Pago')

        principal = Credito.objects.get(es_principal=True)

        self.assertEqual(principal.monto_otorgado, Decimal('200000.00'))
        self.assertEqual(principal.monto_usado, Decimal('30.00'))
        self.assertEqual(Credito.objects.filter(activo=True).count(), 1)
        self.assertEqual(
            list(
                MovimientoCredito.objects.filter(
                    credito_id=principal.pk,
                ).order_by('pk').values_list('monto', flat=True)
            ),
            [Decimal('10.00'), Decimal('20.00')],
        )
        movements = list(
            MovimientoCredito.objects.filter(credito_id=principal.pk).order_by('pk')
        )
        self.assertEqual(movements[0].saldo_antes, Decimal('200000.00'))
        self.assertEqual(movements[0].saldo_despues, Decimal('199990.00'))
        self.assertEqual(movements[1].saldo_antes, Decimal('199990.00'))
        self.assertEqual(movements[1].saldo_despues, Decimal('199970.00'))
        self.assertEqual(
            list(
                Pago.objects.filter(credito_id=principal.pk)
                .order_by('pk')
                .values_list('monto_usd', flat=True)
            ),
            [Decimal('10.00'), Decimal('20.00')],
        )
        self.assertEqual(
            Credito.objects.filter(
                pk__in=self.credit_ids,
                activo=False,
            ).count(),
            1,
        )
