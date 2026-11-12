"""Pruebas del servicio de tracking sin llamadas externas."""
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings

from core.models import Contenedor, Naviera, Orden, Producto, Proveedor
from core.services.tracking import actualizar_contenedor
from core.tracking.base import TrackingResult


@override_settings(NOTIFICACION_ARRIBO_EMAILS=[])
class TrackingServiceTest(TestCase):
    def setUp(self):
        proveedor = Proveedor.objects.create(nombre='Proveedor tracking')
        orden = Orden.objects.create(
            numero='ORD-TRACK', proveedor=proveedor, fecha=date.today(),
        )
        producto = Producto.objects.create(nombre='Producto tracking')
        self.contenedor = Contenedor.objects.create(
            numero_contenedor='TRACK000001',
            orden=orden,
            proveedor=proveedor,
            producto=producto,
            naviera=Naviera.objects.create(nombre='Sin adapter', codigo='UNKNOWN'),
            valor_factura_usd=Decimal('100'),
            eta_actual=date.today() - timedelta(days=1),
        )

    @patch('core.services.tracking.should_fetch', return_value=True)
    def test_simulador_aplica_arribo_y_guarda_tracking(self, _should_fetch):
        result = actualizar_contenedor(self.contenedor)
        self.contenedor.refresh_from_db()
        self.assertTrue(result['ok'])
        self.assertTrue(result['arribo_aplicado'])
        self.assertEqual(self.contenedor.estado, 'ARRIBADO')
        self.assertTrue(self.contenedor.tracking_actualizado)
        self.assertEqual(result['estado_anterior'], 'TRANSITO')
        self.assertEqual(result['estado_nuevo'], 'ARRIBADO')
        self.assertEqual(
            result['cambios'],
            ['Estado actualizado: TRANSITO → ARRIBADO'],
        )
        self.assertEqual(result['eta_anterior'], result['eta_nueva'])
        self.assertEqual(result['raw_response']['source'], 'simulator')

    @patch('core.services.tracking.should_fetch', return_value=True)
    @patch('core.services.tracking.get_adapter')
    def test_resultado_identifica_solicitud_nueva_y_es_apto_para_sesion(
        self, mock_get_adapter, _should_fetch,
    ):
        adapter = mock_get_adapter.return_value
        adapter.fetch.return_value = TrackingResult(
            eta=None,
            arribado=False,
            raw={
                'source': 'terminal49',
                'tracking_request': 'pending',
                'tracking_request_id': 'request-id',
            },
        )

        result = actualizar_contenedor(self.contenedor)

        self.assertTrue(result['ok'])
        self.assertTrue(result['recien_creado'])
        self.assertFalse(result['ya_existia'])
        self.assertEqual(result['eta_anterior'], result['eta_nueva'])
        self.assertEqual(result['raw_response']['tracking_request_id'], 'request-id')
