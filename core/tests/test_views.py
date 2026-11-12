"""Smoke tests de rutas y pantallas principales autenticadas."""
import json
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.utils import timezone

from core.forms import ContenedorForm
from core.models import (
    Contenedor, CuentaEmpresa, MovimientoCaja, Orden, Pago, Producto, Proveedor,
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
        )
        Pago.objects.create(
            contenedor=contenedor,
            tipo='SALDO',
            estado='PENDIENTE',
            monto_usd=Decimal('100'),
            fecha_vencimiento=date.today() - timedelta(days=1),
        )

        response = self.client.get('/api/notificaciones/')

        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertEqual(data['total'], 1)
        self.assertEqual(data['danger'], 1)
        self.assertEqual(data['items'][0]['severidad'], 'danger')
        self.assertIn('contenedor=', data['items'][0]['accion']['url'])

        dashboard = self.client.get('/')
        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.context['notificaciones']['total'], 1)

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
