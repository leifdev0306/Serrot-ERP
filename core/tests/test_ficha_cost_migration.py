from datetime import date
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class UnifiedCostSheetMigrationTest(TransactionTestCase):
    migrate_from = ('core', '0006_alter_contenedor_metodo_importacion_and_more')
    migrate_to = ('core', '0007_remove_fichacostomipymedirecta_contenedor_and_more')

    def setUp(self):
        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_from])
        old_apps = executor.loader.project_state([self.migrate_from]).apps

        Proveedor = old_apps.get_model('core', 'Proveedor')
        Orden = old_apps.get_model('core', 'Orden')
        Producto = old_apps.get_model('core', 'Producto')
        Contenedor = old_apps.get_model('core', 'Contenedor')
        FichaMipyme = old_apps.get_model('core', 'FichaCostoMIPYMEDirecta')

        proveedor = Proveedor.objects.create(nombre='Migración fichas')
        orden = Orden.objects.create(
            numero='ORD-MIG-FICHA', proveedor_id=proveedor.pk, fecha=date.today(),
        )
        producto = Producto.objects.create(nombre='Producto migración')
        self.mipyme_id = Contenedor.objects.create(
            numero_contenedor='MIGFICHA0001',
            orden_id=orden.pk,
            proveedor_id=proveedor.pk,
            producto_id=producto.pk,
            valor_factura_usd=Decimal('120.00'),
            metodo_importacion='MIPYME_DIRECTA',
        ).pk
        self.legacy_id = Contenedor.objects.create(
            numero_contenedor='MIGFICHA0002',
            orden_id=orden.pk,
            proveedor_id=proveedor.pk,
            producto_id=producto.pk,
            valor_factura_usd=Decimal('80.00'),
            metodo_importacion='TRANSITO',
        ).pk
        FichaMipyme.objects.create(
            contenedor_id=self.mipyme_id,
            valor_fob_usd=Decimal('120.00'),
            costos_onat_usd=Decimal('31.50'),
            numero_facultad_mincex='FAC-MIG-01',
            honorarios_agente_aduanal_usd=Decimal('12.00'),
        )

        executor = MigrationExecutor(connection)
        executor.migrate([self.migrate_to])
        self.apps = executor.loader.project_state([self.migrate_to]).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        super().tearDown()

    def test_existing_mipyme_costs_are_copied_and_legacy_methods_normalized(self):
        Contenedor = self.apps.get_model('core', 'Contenedor')
        FichaCosto = self.apps.get_model('core', 'FichaCosto')

        mipyme = Contenedor.objects.get(pk=self.mipyme_id)
        legacy = Contenedor.objects.get(pk=self.legacy_id)
        ficha = FichaCosto.objects.get(contenedor_id=self.mipyme_id)

        self.assertEqual(mipyme.metodo_importacion, 'MIPYME_DIRECTA')
        self.assertEqual(legacy.metodo_importacion, 'AGENCIA_ESTATAL')
        self.assertEqual(ficha.costos_onat_usd, Decimal('31.50'))
        self.assertEqual(ficha.numero_facultad_mincex, 'FAC-MIG-01')
        self.assertEqual(ficha.honorarios_agente_aduanal_usd, Decimal('12.00'))
        self.assertFalse(FichaCosto.objects.filter(contenedor_id=self.legacy_id).exists())
