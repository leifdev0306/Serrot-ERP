"""Smoke tests de rutas y pantallas principales autenticadas."""
import json
from datetime import date, timedelta
from decimal import Decimal
from django.conf import settings
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.utils import timezone

from core.forms import ContenedorForm
from core.models import (
    Contenedor, Credito, CuentaEmpresa, MovimientoCaja, MovimientoCredito,
    Naviera, Orden, Pago, PrecioHistorial, Producto, Proveedor, SaldoAFavor,
)


class AuthenticatedPagesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username='operator', password='test-password')

    def test_phase_three_pages_render(self):
        self.client.force_login(self.user)
        paths = (
            '/',
            '/contenedores/',
            '/contenedores/nuevo/',
            '/pagos/',
            '/pagos/nuevo/',
            '/caja/',
            '/caja/cierre/',
            '/creditos/',
            '/finanzas/',
            '/logistica/',
            '/manifiestos/',
            '/incidencias/',
            '/ordenes/',
            '/ordenes/nueva/',
            '/importar-excel/',
        )
        for path in paths:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)

    def test_logistica_autosave_requires_csrf_and_updates_fields(self):
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        proveedor = Proveedor.objects.create(nombre='Proveedor API')
        orden = Orden.objects.create(
            numero='ORD-API', proveedor=proveedor, fecha=date.today(),
        )
        producto = Producto.objects.create(nombre='Producto API')
        contenedor = Contenedor.objects.create(
            numero_contenedor='API00000001',
            orden=orden,
            proveedor=proveedor,
            producto=producto,
            valor_factura_usd=Decimal('100'),
        )

        page = self.client.get('/logistica/')
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'data-campo="cantidad_cajas"')
        self.assertContains(page, 'data-campo="peso"')
        self.assertNotContains(page, 'data-campo="precio_venta_usd"')
        self.assertContains(page, 'id="tabla-logistica"')
        self.assertContains(page, 'data-campo="eta_actual"')
        self.assertContains(page, 'data-col="6"')
        self.assertContains(page, 'Enter: misma celda de la fila inferior')
        self.assertContains(page, 'position: sticky')
        self.assertContains(page, 'logistica-top-nav')
        self.assertContains(page, 'class="sticky-col"')
        self.assertContains(page, 'border-spacing: 0 7px')
        self.assertContains(page, '::-webkit-inner-spin-button')
        self.assertContains(page, 'row-selected')
        self.assertContains(page, 'function toggleRowSelection')
        self.assertContains(page, 'background: rgba(0, 0, 0, .15)')
        self.assertContains(page, 'order-num-text')
        self.assertContains(page, 'eye-btn')
        self.assertContains(page, 'custom-checkbox')
        self.assertContains(page, '[data-theme="dark"] .table-excel tbody tr.row-selected td')
        self.assertNotContains(page, 'min-width: 1900px')
        self.assertNotContains(page, 'data-campo="formato_cajas"')
        self.assertNotContains(page, 'id="editModal"')
        page_html = page.content.decode()
        selector_position = page_html.index('class="custom-checkbox chk-factura"')
        name_position = page_html.index('<strong class="num">API00000001</strong>')
        note_position = page_html.index(f'id="docs-note-{contenedor.pk}"')
        eye_position = page_html.index(f'aria-label="Ver detalle de API00000001"')
        self.assertLess(selector_position, name_position)
        self.assertLess(name_position, note_position)
        self.assertLess(note_position, eye_position)
        self.assertContains(page, 'width:170px')
        self.assertContains(page, 'min-width: 1024px')
        self.assertContains(page, 'linear-gradient(135deg, var(--bg-surface-2)')
        self.assertContains(page, 'border-radius: 50%')
        csrf = self.client.cookies['csrftoken'].value
        response = self.client.post(
            f'/api/logistica/{contenedor.pk}/autosave/',
            data=json.dumps({'swb': 'SWB-API'}),
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf,
        )

        self.assertEqual(response.status_code, 200)
        contenedor.refresh_from_db()
        self.assertEqual(contenedor.swb, 'SWB-API')
        self.assertTrue(contenedor.editado_manualmente)

        note_response = self.client.post(
            f'/api/logistica/{contenedor.pk}/autosave/',
            data=json.dumps({'documentos_faltantes_nota': 'Falta SWB'}),
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(note_response.status_code, 200)
        contenedor.refresh_from_db()
        self.assertEqual(contenedor.documentos_faltantes_nota, 'Falta SWB')

        complete_response = self.client.post(
            f'/api/logistica/{contenedor.pk}/autosave/',
            data=json.dumps({'documentos_completos': True}),
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(complete_response.status_code, 200)
        contenedor.refresh_from_db()
        self.assertTrue(contenedor.documentos_completos)
        self.assertEqual(contenedor.documentos_faltantes_nota, '')

        invalid_response = self.client.post(
            f'/api/logistica/{contenedor.pk}/autosave/',
            data=json.dumps({'documentos_completos': 'true'}),
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(invalid_response.status_code, 400)

        eta = date.today() + timedelta(days=12)
        edit_response = self.client.post(
            f'/api/logistica/{contenedor.pk}/autosave/',
            data=json.dumps({
                'eta_actual': eta.isoformat(),
                'formato_cajas': '10 x 1 kg',
                'cantidad_cajas': '125',
                'peso': '987.65',
                'fact_act': 'Revisada',
                'deposito_a_pagar': '300.00',
                'pagado_excel': '100.00',
                'pago_liquidar': '200.00',
            }),
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(edit_response.status_code, 200)
        contenedor.refresh_from_db()
        self.assertEqual(contenedor.eta_actual, eta)
        self.assertEqual(contenedor.formato_cajas, '10 x 1 kg')
        self.assertEqual(contenedor.cantidad_cajas, 125)
        self.assertEqual(contenedor.peso, Decimal('987.65'))
        self.assertIsNone(contenedor.precio_venta_usd)
        self.assertEqual(contenedor.fact_act, 'Revisada')
        self.assertEqual(contenedor.deposito_a_pagar, Decimal('300.00'))
        self.assertEqual(contenedor.pagado_excel, Decimal('100.00'))
        self.assertEqual(contenedor.pago_liquidar, Decimal('200.00'))
        self.assertFalse(PrecioHistorial.objects.filter(contenedor=contenedor).exists())

        rejected_price = self.client.post(
            f'/api/logistica/{contenedor.pk}/autosave/',
            data=json.dumps({'precio_venta_usd': '1500.25'}),
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(rejected_price.status_code, 400)

        invalid_number = self.client.post(
            f'/api/logistica/{contenedor.pk}/autosave/',
            data=json.dumps({'peso': '1.234'}),
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(invalid_number.status_code, 400)

        clear_response = self.client.post(
            f'/api/logistica/{contenedor.pk}/autosave/',
            data=json.dumps({
                'eta_actual': '',
                'cantidad_cajas': '',
                'peso': '',
            }),
            content_type='application/json',
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(clear_response.status_code, 200)
        contenedor.refresh_from_db()
        self.assertIsNone(contenedor.eta_actual)
        self.assertIsNone(contenedor.cantidad_cajas)
        self.assertIsNone(contenedor.peso)

    def test_logistica_edit_full_validates_and_persists_manual_fields(self):
        self.client.force_login(self.user)
        proveedor = Proveedor.objects.create(nombre='Proveedor edición')
        orden = Orden.objects.create(
            numero='ORD-EDIT', proveedor=proveedor, fecha=date.today(),
        )
        producto = Producto.objects.create(nombre='Producto edición')
        contenedor = Contenedor.objects.create(
            numero_contenedor='EDIT00000001',
            orden=orden,
            proveedor=proveedor,
            producto=producto,
            valor_factura_usd=Decimal('100'),
        )

        response = self.client.post(
            f'/logistica/{contenedor.pk}/edit-full/',
            data=json.dumps({
                'formato_cajas': '10 x 1 kg',
                'cantidad_cajas': '100',
                'peso': '1234.50',
                'documentos_completos': False,
                'documentos_faltantes_nota': 'Falta SWB',
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        contenedor.refresh_from_db()
        self.assertEqual(contenedor.formato_cajas, '10 x 1 kg')
        self.assertEqual(contenedor.cantidad_cajas, 100)
        self.assertEqual(contenedor.peso, Decimal('1234.50'))
        self.assertIsNone(contenedor.precio_venta_usd)
        self.assertFalse(contenedor.documentos_completos)
        self.assertEqual(contenedor.documentos_faltantes_nota, 'Falta SWB')
        self.assertTrue(contenedor.editado_manualmente)

        invalid = self.client.post(
            f'/logistica/{contenedor.pk}/edit-full/',
            data=json.dumps({'peso': '-1'}),
            content_type='application/json',
        )
        self.assertEqual(invalid.status_code, 400)
        contenedor.refresh_from_db()
        self.assertEqual(contenedor.peso, Decimal('1234.50'))

        rejected_price = self.client.post(
            f'/logistica/{contenedor.pk}/edit-full/',
            data=json.dumps({'precio_venta_usd': '150.00'}),
            content_type='application/json',
        )
        self.assertEqual(rejected_price.status_code, 400)

    def test_bulk_invoice_export_preserves_selection_and_returns_pdf(self):
        self.client.force_login(self.user)
        proveedor = Proveedor.objects.create(nombre='Proveedor PDF')
        orden = Orden.objects.create(
            numero='ORD-PDF', proveedor=proveedor, fecha=date.today(),
        )
        producto = Producto.objects.create(nombre='Producto PDF')
        containers = [
            Contenedor.objects.create(
                numero_contenedor=number,
                orden=orden,
                proveedor=proveedor,
                producto=producto,
                valor_factura_usd=Decimal('100'),
            )
            for number in ('PDF000000001', 'PDF000000002')
        ]
        rendered = {}

        class FakeHTML:
            def __init__(self, string):
                rendered['html'] = string

            def write_pdf(self, output):
                output.write(b'%PDF-1.4 test')

        with patch.dict('sys.modules', {'weasyprint': SimpleNamespace(HTML=FakeHTML)}):
            response = self.client.get('/export/facturas-bulk/', {
                'ids': [container.pk for container in containers],
            })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertEqual(response.content, b'%PDF-1.4 test')
        self.assertLess(
            rendered['html'].index('PDF000000001'),
            rendered['html'].index('PDF000000002'),
        )
        self.assertEqual(rendered['html'].count('class="factura"'), 2)

    def test_dashboard_and_notification_api_expose_actionable_payment_alerts(self):
        self.client.force_login(self.user)
        proveedor = Proveedor.objects.create(nombre='Proveedor Notificación')
        orden = Orden.objects.create(
            numero='ORD-NOTIF', proveedor=proveedor, fecha=date.today(),
        )
        producto = Producto.objects.create(nombre='Producto Notificación')
        contenedor = Contenedor.objects.create(
            numero_contenedor='NOTIF0000001',
            orden=orden,
            proveedor=proveedor,
            producto=producto,
            valor_factura_usd=Decimal('100'),
            eta_actual=settings.ETA_MINIMA_CONTENEDORES + timedelta(days=1),
        )
        Pago.objects.create(
            contenedor=contenedor,
            tipo='SALDO',
            estado='PENDIENTE',
            monto_usd=Decimal('100'),
            fecha_vencimiento=date.today() - timedelta(days=1),
        )
        expired = Contenedor.objects.create(
            numero_contenedor='NOTIF-OLD',
            orden=orden,
            proveedor=proveedor,
            producto=producto,
            valor_factura_usd=Decimal('50'),
            eta_actual=settings.ETA_MINIMA_CONTENEDORES,
        )
        Pago.objects.create(
            contenedor=expired,
            tipo='SALDO',
            estado='PENDIENTE',
            monto_usd=Decimal('50'),
            fecha_vencimiento=date.today() - timedelta(days=1),
        )

        response = self.client.get('/api/notificaciones/')

        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        payment_alerts = [item for item in data if item['tipo'] == 'pago_vencido']
        self.assertEqual(len(payment_alerts), 1)
        self.assertEqual(payment_alerts[0]['severidad'], 'danger')
        self.assertIn(
            f'contenedor={contenedor.pk}',
            payment_alerts[0]['accion']['url'],
        )
        self.assertNotIn('NOTIF-OLD', str(payment_alerts))

        dashboard = self.client.get('/')
        self.assertEqual(dashboard.status_code, 200)
        dashboard_alerts = dashboard.context['notificaciones']['items']
        self.assertTrue(any(item['tipo'] == 'pago_vencido' for item in dashboard_alerts))

    def test_manual_cash_movement_defaults_to_local_date(self):
        self.client.force_login(self.user)
        account = CuentaEmpresa.objects.create(nombre='Cuenta manual')

        response = self.client.post('/caja/movimientos/crear/', {
            'cuenta_id': account.pk,
            'tipo': 'INGRESO',
            'monto': '125.50',
            'concepto': 'Depósito de prueba',
        })

        self.assertRedirects(response, '/caja/')
        movement = MovimientoCaja.objects.get(cuenta=account)
        self.assertEqual(movement.fecha, timezone.localdate())
        self.assertEqual(movement.creado_por, self.user.username)
        self.assertEqual(movement.monto, Decimal('125.50'))

        response = self.client.post('/caja/movimientos/crear/', {
            'cuenta_id': account.pk,
            'tipo': 'EGRESO',
            'monto': '-1.00',
        })

        self.assertRedirects(response, '/caja/')
        self.assertEqual(MovimientoCaja.objects.filter(cuenta=account).count(), 1)

    def test_new_container_form_defaults_departure_date_to_local_today(self):
        form = ContenedorForm()

        self.assertEqual(form['fecha_zarpe'].value(), timezone.localdate())

    def test_import_method_sets_the_expected_tariff(self):
        proveedor = Proveedor.objects.create(
            nombre='Proveedor arancel',
            requiere_naviera=False,
        )
        orden = Orden.objects.create(
            numero='ORD-ARANCEL',
            proveedor=proveedor,
            fecha=date.today(),
        )
        producto = Producto.objects.create(nombre='Producto arancel')
        data = {
            'numero_contenedor': 'TARIFF00001',
            'orden': orden.pk,
            'proveedor': proveedor.pk,
            'producto': producto.pk,
            'valor_factura_usd': '100.00',
            'flete_usd': '0.00',
            'seguro_usd': '0.00',
            'gastos_extra_usd': '0.00',
            'metodo_importacion': 'AGENCIA_ESTATAL',
            'porcentaje_arancel': '6.00',
        }

        form = ContenedorForm(data=data)

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['porcentaje_arancel'], Decimal('6.00'))

        data['metodo_importacion'] = 'MIPYME_DIRECTA'
        data['porcentaje_arancel'] = '0.00'
        form = ContenedorForm(data=data)

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['porcentaje_arancel'], Decimal('0.00'))

    def test_container_and_order_lists_filter_by_supplier(self):
        self.client.force_login(self.user)
        first_supplier = Proveedor.objects.create(nombre='Proveedor ETA A')
        second_supplier = Proveedor.objects.create(nombre='Proveedor ETA B')
        first_order = Orden.objects.create(
            numero='ORD-ETA-A', proveedor=first_supplier, fecha=date.today(),
        )
        second_order = Orden.objects.create(
            numero='ORD-ETA-B', proveedor=second_supplier, fecha=date.today(),
        )
        product = Producto.objects.create(nombre='Producto ETA')
        later = Contenedor.objects.create(
            numero_contenedor='ETA00000002',
            orden=first_order,
            proveedor=first_supplier,
            producto=product,
            valor_factura_usd=Decimal('200'),
            eta_actual=date.today() + timedelta(days=2),
        )
        earlier = Contenedor.objects.create(
            numero_contenedor='ETA00000001',
            orden=first_order,
            proveedor=first_supplier,
            producto=product,
            valor_factura_usd=Decimal('100'),
            eta_actual=date.today(),
        )
        Contenedor.objects.create(
            numero_contenedor='ETA00000003',
            orden=second_order,
            proveedor=second_supplier,
            producto=product,
            valor_factura_usd=Decimal('300'),
        )

        containers_response = self.client.get(
            f'/contenedores/?proveedor={first_supplier.pk}',
        )
        orders_response = self.client.get(
            f'/ordenes/?proveedor={first_supplier.pk}',
        )

        self.assertEqual(
            [item.pk for item in containers_response.context['page_obj']],
            [earlier.pk, later.pk],
        )
        self.assertEqual(containers_response.context['total_todos'], 2)
        self.assertEqual(containers_response.context['total_transito'], 2)
        self.assertContains(containers_response, 'class="premium-filter')
        descending_response = self.client.get(
            f'/contenedores/?proveedor={first_supplier.pk}&orden_eta=desc',
        )
        self.assertEqual(
            [item.pk for item in descending_response.context['page_obj']],
            [later.pk, earlier.pk],
        )
        self.assertEqual(descending_response.context['orden_eta_actual'], 'desc')
        self.assertIn('orden_eta=desc', descending_response.context['extra_qs'])
        self.assertEqual(
            list(orders_response.context['page_obj'].object_list),
            [first_order],
        )
        self.assertEqual(orders_response.context['total_todas'], 1)
        self.assertEqual(orders_response.context['total_abiertas'], 1)
        self.assertContains(orders_response, 'class="premium-filter')

        filtered_containers = self.client.get(
            f'/contenedores/?proveedor={first_supplier.pk}&estado=CERRADO',
        )
        self.assertEqual(filtered_containers.context['page_obj'].paginator.count, 0)
        self.assertEqual(filtered_containers.context['total_todos'], 2)
        filtered_orders = self.client.get(
            f'/ordenes/?proveedor={first_supplier.pk}&estado=CERRADA',
        )
        self.assertEqual(filtered_orders.context['page_obj'].paginator.count, 0)
        self.assertEqual(filtered_orders.context['total_todas'], 1)

    def test_container_list_has_one_hundred_rows_per_page(self):
        self.client.force_login(self.user)
        proveedor = Proveedor.objects.create(nombre='Proveedor paginación')
        orden = Orden.objects.create(
            numero='ORD-PAGINATION', proveedor=proveedor, fecha=date.today(),
        )
        producto = Producto.objects.create(nombre='Producto paginación')
        for index in range(101):
            Contenedor.objects.create(
                numero_contenedor=f'PAGE{index:08d}',
                orden=orden,
                proveedor=proveedor,
                producto=producto,
                valor_factura_usd=Decimal('100'),
                eta_actual=date(2027, 1, 1) + timedelta(days=index),
            )

        response = self.client.get('/contenedores/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['page_obj']), 100)
        self.assertEqual(response.context['page_obj'].paginator.count, 101)

    def test_finance_supplier_filter_scopes_metrics_and_top_costs(self):
        self.client.force_login(self.user)
        first_supplier = Proveedor.objects.create(nombre='Proveedor finanzas A')
        second_supplier = Proveedor.objects.create(nombre='Proveedor finanzas B')
        product = Producto.objects.create(nombre='Producto finanzas')
        containers = []
        for index, (supplier, amount) in enumerate((
            (first_supplier, Decimal('100')),
            (second_supplier, Decimal('250')),
        )):
            order = Orden.objects.create(
                numero=f'ORD-FIN-{index}', proveedor=supplier, fecha=date.today(),
            )
            container = Contenedor.objects.create(
                numero_contenedor=f'FIN{index:09d}',
                orden=order,
                proveedor=supplier,
                producto=product,
                valor_factura_usd=amount,
            )
            Pago.objects.create(
                contenedor=container,
                tipo='DEPOSITO',
                estado='PAGADO',
                monto_usd=amount,
                fecha_pago=timezone.localdate(),
            )
            containers.append(container)

        response = self.client.get(f'/finanzas/?proveedor={first_supplier.pk}')

        self.assertEqual(response.context['compras'], Decimal('100'))
        self.assertEqual(response.context['en_transito'], Decimal('100'))
        self.assertEqual(
            [container.pk for container in response.context['top_costos']],
            [containers[0].pk],
        )
        self.assertEqual(response.context['tendencia'][-1]['valor'], 100.0)

    def test_finance_dashboard_uses_credit_and_cash_ledgers(self):
        self.client.force_login(self.user)
        supplier = Proveedor.objects.create(nombre='Proveedor crédito financiero')
        other_supplier = Proveedor.objects.create(nombre='Otro proveedor crédito')
        credit = Credito.obtener_linea_principal()
        credit.monto_usado = Decimal('30.00')
        credit.save(update_fields=['monto_usado'])
        Credito.objects.create(
            proveedor=other_supplier,
            monto_otorgado=Decimal('200.00'),
            fecha_apertura=timezone.localdate(),
        )
        Credito.objects.create(
            proveedor=supplier,
            monto_otorgado=Decimal('500.00'),
            fecha_apertura=timezone.localdate(),
            activo=False,
        )
        MovimientoCredito.objects.create(
            credito=credit,
            tipo='USO',
            monto=Decimal('40.00'),
            saldo_antes=Decimal('100.00'),
            saldo_despues=Decimal('60.00'),
        )
        MovimientoCredito.objects.create(
            credito=credit,
            tipo='DEVOLUCION',
            monto=Decimal('10.00'),
            saldo_antes=Decimal('60.00'),
            saldo_despues=Decimal('70.00'),
        )
        SaldoAFavor.objects.create(tipo='GENERADO', monto=Decimal('50.00'))
        SaldoAFavor.objects.create(tipo='USADO', monto=Decimal('20.00'))

        product = Producto.objects.create(nombre='Producto financiero')
        order = Orden.objects.create(
            numero='ORD-FIN-NAC', proveedor=supplier, fecha=timezone.localdate(),
        )
        Contenedor.objects.create(
            numero_contenedor='FIN-NAC-00001',
            orden=order,
            proveedor=supplier,
            producto=product,
            estado='NACIONALIZADO',
            valor_factura_usd=Decimal('25.00'),
        )
        account = CuentaEmpresa.objects.create(nombre='Cuenta financiera')
        MovimientoCaja.objects.create(
            cuenta=account, tipo='INGRESO', monto=Decimal('80.00'),
            fecha=timezone.localdate(),
        )
        MovimientoCaja.objects.create(
            cuenta=account, tipo='EGRESO', monto=Decimal('30.00'),
            fecha=timezone.localdate(),
        )

        response = self.client.get('/finanzas/')

        self.assertEqual(response.context['credito_total'], Decimal('200000.00'))
        self.assertEqual(response.context['credito_usado'], Decimal('30.00'))
        self.assertEqual(response.context['credito_disponible'], Decimal('199970.00'))
        self.assertEqual(response.context['saldo_favor'], Decimal('30.00'))
        self.assertEqual(response.context['nacionalizados'], Decimal('25.00'))
        self.assertEqual(response.context['chart_dinero']['labels'][2], 'Nacionalizados')
        self.assertEqual(response.context['chart_dinero']['data'][2], 25.0)
        self.assertEqual(response.context['tendencia'][-1]['ingresos'], 80.0)
        self.assertEqual(response.context['tendencia'][-1]['egresos'], 30.0)
        self.assertContains(response, 'Crédito disponible (EUR)')
        self.assertContains(response, 'Saldo a favor')
        self.assertContains(response, 'id="chart-flujo-caja"')
        self.assertContains(response, 'Exportar reporte')

        filtered = self.client.get(f'/finanzas/?proveedor={supplier.pk}')
        self.assertEqual(filtered.context['credito_total'], Decimal('200000.00'))
        self.assertEqual(filtered.context['credito_usado'], Decimal('30.00'))
        self.assertEqual(filtered.context['credito_disponible'], Decimal('199970.00'))

    def test_pending_payment_row_shows_supplier_and_links_to_container_selection(self):
        self.client.force_login(self.user)
        proveedor = Proveedor.objects.create(nombre='Proveedor pago pendiente')
        naviera = Naviera.objects.create(nombre='Naviera pago pendiente')
        orden = Orden.objects.create(
            numero='ORD-PENDING', proveedor=proveedor, fecha=date.today(),
        )
        producto = Producto.objects.create(nombre='Producto pago pendiente')
        contenedor = Contenedor.objects.create(
            numero_contenedor='PENDING00001',
            orden=orden,
            proveedor=proveedor,
            naviera=naviera,
            producto=producto,
            valor_factura_usd=Decimal('100'),
            eta_actual=settings.ETA_MINIMA_CONTENEDORES + timedelta(days=1),
        )
        Pago.objects.create(
            contenedor=contenedor,
            tipo='SALDO',
            estado='PENDIENTE',
            monto_usd=Decimal('100'),
            fecha_vencimiento=date.today() - timedelta(days=1),
        )
        excluded = Contenedor.objects.create(
            numero_contenedor='PENDING-OLD',
            orden=orden,
            proveedor=proveedor,
            naviera=naviera,
            producto=producto,
            valor_factura_usd=Decimal('50'),
            eta_actual=settings.ETA_MINIMA_CONTENEDORES,
        )
        Pago.objects.create(
            contenedor=excluded,
            tipo='SALDO',
            estado='PENDIENTE',
            monto_usd=Decimal('50'),
            fecha_vencimiento=date.today() - timedelta(days=1),
        )

        response = self.client.get('/pagos/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['today_date'], timezone.localdate())
        self.assertContains(response, proveedor.nombre)
        self.assertContains(response, naviera.nombre)
        self.assertNotContains(response, 'PENDING-OLD')
        self.assertContains(response, f'?contenedor={contenedor.pk}')
