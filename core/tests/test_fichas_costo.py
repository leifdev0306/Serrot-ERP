from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase

from core.forms import ContenedorForm
from core.forms.fichas_costo import FichaCostoForm
from core.models import (
    Contenedor, ControlFiscalONAT, FichaCosto, Orden, PrecioHistorial,
    Producto, Proveedor,
)
from core.services.fichas_costo import obtener_o_crear_ficha


class CostSheetsAndSalePricesTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='pricing-test', password='pw')
        self.proveedor = Proveedor.objects.create(nombre='Proveedor fichas')
        self.orden = Orden.objects.create(
            numero='ORD-FICHAS', proveedor=self.proveedor, fecha=date.today(),
        )
        self.producto = Producto.objects.create(nombre='Producto fichas')
        self.contenedor = Contenedor.objects.create(
            numero_contenedor='FICHA0000001',
            orden=self.orden,
            proveedor=self.proveedor,
            producto=self.producto,
            valor_factura_usd=Decimal('100.00'),
            metodo_importacion='MIPYME_DIRECTA',
        )

    def test_unified_form_shows_method_specific_fields_and_costs_onat(self):
        ficha = obtener_o_crear_ficha(self.contenedor)
        agency_form = FichaCostoForm(
            data={'metodo': 'AGENCIA_ESTATAL'}, instance=ficha,
        )
        mip_form = FichaCostoForm(
            data={'metodo': 'MIPYME_DIRECTA'}, instance=ficha,
        )

        self.assertFalse(agency_form.fields['agencia_importadora'].disabled)
        self.assertTrue(agency_form.fields['numero_facultad_mincex'].disabled)
        self.assertFalse(mip_form.fields['numero_facultad_mincex'].disabled)
        self.assertTrue(mip_form.fields['agencia_importadora'].disabled)
        self.assertIn('costos_onat_usd', mip_form.fields)
        self.assertNotIn('precio_venta_usd', ContenedorForm().fields)
        self.assertEqual(
            list(dict(Contenedor.METODOS_IMPORTACION)),
            ['AGENCIA_ESTATAL', 'MIPYME_DIRECTA'],
        )

        ficha = obtener_o_crear_ficha(self.contenedor, usuario=self.user.username)
        ficha.costos_onat_usd = Decimal('20.00')
        ficha.comision_agencia_estatal_usd = Decimal('4.00')
        ficha.flete_internacional_usd = Decimal('10.00')
        ficha.porcentaje_arancel = Decimal('10.00')
        ficha.factura_importadora_usd = Decimal('110.00')
        ficha.tasa_isv = Decimal('5.00')
        ficha.save()

        self.assertEqual(self.contenedor.calcular_costo_total(), Decimal('147.05'))
        self.assertEqual(self.contenedor.costo_arancel, Decimal('11.00'))
        self.assertEqual(ficha.costos_metodo_especificos_usd, Decimal('20.00'))

    def test_admin_only_can_set_sale_price_and_page_shows_profit(self):
        self.client.force_login(self.user)
        denied = self.client.get('/contenedores/precios/')
        self.assertEqual(denied.status_code, 403)
        denied_post = self.client.post(
            f'/contenedores/precios/{self.contenedor.pk}/',
            {'precio_venta_usd': '200.00'},
        )
        self.assertEqual(denied_post.status_code, 403)
        self.contenedor.refresh_from_db()
        self.assertIsNone(self.contenedor.precio_venta_usd)

        self.user.perfil.rol = 'ADMIN'
        self.user.perfil.save(update_fields=['rol'])
        page = self.client.get('/contenedores/precios/')
        self.assertEqual(page.status_code, 200)

        response = self.client.post(
            f'/contenedores/precios/{self.contenedor.pk}/',
            {'precio_venta_usd': '200.00'},
        )
        self.assertRedirects(response, '/contenedores/precios/')
        self.contenedor.refresh_from_db()
        self.assertEqual(self.contenedor.precio_venta_usd, Decimal('200.00'))
        self.assertEqual(self.contenedor.calcular_margen(), Decimal('100.00'))

        page = self.client.get('/contenedores/precios/')
        self.assertContains(page, 'Ganancia estimada')
        self.assertContains(page, '$100,00')
        self.assertTrue(PrecioHistorial.objects.filter(contenedor=self.contenedor).exists())

    def test_onat_is_a_prerequisite_before_cost_sheet(self):
        self.client.force_login(self.user)
        detail = self.client.get(f'/contenedores/{self.contenedor.pk}/')
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, 'Validar ONAT')
        response = self.client.get(f'/contenedores/{self.contenedor.pk}/ficha-costo/')

        self.assertRedirects(
            response, f'/contenedores/{self.contenedor.pk}/onat/',
        )
        self.assertFalse(
            FichaCosto.objects.filter(contenedor=self.contenedor).exists(),
        )

    def test_mipyme_cost_sheet_saves_onat_cost(self):
        self.client.force_login(self.user)
        ControlFiscalONAT.objects.create(
            contenedor=self.contenedor,
            registro_onat_vigente=True,
            certificado_no_adeudo_vigente=True,
            fecha_vencimiento_certificado=date.today() + timedelta(days=30),
        )
        response = self.client.get(f'/contenedores/{self.contenedor.pk}/ficha-costo/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Costos ONAT')
        response = self.client.post(
            f'/contenedores/{self.contenedor.pk}/ficha-costo/',
            {
                'actor_economico': 'MIPYME',
                'puerto_entrada': 'MARIEL',
                'tasa_cambio_cup_usd': '1',
                'valor_fob_usd': '100',
                'factura_importadora_usd': '0',
                'factura_importadora_eur': '0',
                'flete_internacional_usd': '0',
                'seguro_internacional_usd': '0',
                'porcentaje_arancel': '0',
                'tasa_isv': '0',
                'tasa_servicios_aduaneros_usd': '0',
                'gastos_portuarios_thc_usd': '0',
                'dias_almacenaje': '0',
                'tarifa_almacenaje_diaria_usd': '0',
                'transporte_interno_usd': '0',
                'otros_gastos_operativos_usd': '0',
                'numero_facultad_mincex': 'FAC-2026',
                'metodo': 'MIPYME_DIRECTA',
                'costo_obtencion_facultad_usd': '0',
                'honorarios_agente_aduanal_usd': '0',
                'costos_onat_usd': '25',
                'moneda_original_honorarios': 'USD',
                'observaciones': '',
            },
        )

        self.assertRedirects(response, f'/contenedores/{self.contenedor.pk}/')
        ficha = FichaCosto.objects.get(contenedor=self.contenedor)
        self.assertEqual(ficha.costos_onat_usd, Decimal('25.00'))
        self.assertEqual(self.contenedor.calcular_costo_total(), Decimal('125.00'))

        response = self.client.post(
            f'/contenedores/{self.contenedor.pk}/ficha-costo/',
            {
                'metodo': 'AGENCIA_ESTATAL',
                'actor_economico': 'ESTATAL',
                'puerto_entrada': 'MARIEL',
                'tasa_cambio_cup_usd': '1',
                'valor_fob_usd': '100',
                'factura_importadora_usd': '0',
                'factura_importadora_eur': '0',
                'flete_internacional_usd': '0',
                'seguro_internacional_usd': '0',
                'porcentaje_arancel': '0',
                'tasa_isv': '0',
                'tasa_servicios_aduaneros_usd': '0',
                'gastos_portuarios_thc_usd': '0',
                'dias_almacenaje': '0',
                'tarifa_almacenaje_diaria_usd': '0',
                'transporte_interno_usd': '0',
                'otros_gastos_operativos_usd': '0',
                'agencia_importadora': 'Agencia de prueba',
                'comision_agencia_estatal_usd': '5',
                'moneda_original_comision': 'USD',
                'observaciones': '',
            },
        )
        self.assertRedirects(response, f'/contenedores/{self.contenedor.pk}/')
        ficha.refresh_from_db()
        self.assertEqual(ficha.costos_onat_usd, Decimal('25.00'))
        self.assertEqual(ficha.costos_metodo_especificos_usd, Decimal('5.00'))
        self.contenedor.refresh_from_db()
        self.assertEqual(self.contenedor.metodo_importacion, 'AGENCIA_ESTATAL')
        self.assertEqual(self.contenedor.calcular_costo_total(), Decimal('105.00'))
