"""Pruebas del adapter y webhook Terminal49 sin llamadas externas."""
import hashlib
import hmac
import json
from datetime import date
from decimal import Decimal
from unittest.mock import Mock, patch

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import Contenedor, Naviera, Orden, Producto, Proveedor
from core.tracking.factory import get_adapter
from core.tracking.terminal49 import Terminal49Adapter


@override_settings(
    TRACKING={
        'TERMINAL49_TOKEN': 'test-token',
        'TERMINAL49_WEBHOOK_SECRET': 'test-webhook-secret',
    },
    DEFAULT_FROM_EMAIL='tracking@example.test',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    NOTIFICACION_ARRIBO_EMAILS=['logistica@example.test'],
)
class Terminal49TrackingTest(TestCase):
    def setUp(self):
        self.proveedor = Proveedor.objects.create(nombre='Proveedor Terminal49')
        self.orden = Orden.objects.create(
            numero='ORD-T49', proveedor=self.proveedor, fecha=date.today(),
        )
        self.producto = Producto.objects.create(nombre='Producto Terminal49')
        self.naviera = Naviera.objects.create(nombre='CMA CGM', codigo='CMA')
        self.contenedor = Contenedor.objects.create(
            numero_contenedor='CMAU1234567',
            orden=self.orden,
            proveedor=self.proveedor,
            producto=self.producto,
            naviera=self.naviera,
            valor_factura_usd=Decimal('100'),
        )

    @patch('core.tracking.terminal49.requests.get')
    def test_adapter_parsea_eta_y_arribo_de_recursos_jsonapi(self, mock_get):
        response = Mock(status_code=200)
        response.json.return_value = {
            'data': [{
                'id': 'container-id',
                'type': 'container',
                'attributes': {'number': 'CMAU-1234567', 'current_status': 'available'},
                'relationships': {'shipment': {'data': {'id': 'shipment-id'}}},
            }],
            'included': [{
                'id': 'shipment-id',
                'type': 'shipment',
                'attributes': {'pod_eta_at': '2026-11-20T08:00:00Z'},
            }],
        }
        mock_get.return_value = response

        result = Terminal49Adapter().fetch(self.contenedor)

        self.assertEqual(result.eta, date(2026, 11, 20))
        self.assertTrue(result.arribado)
        self.assertEqual(
            mock_get.call_args.kwargs['headers']['Authorization'],
            'Token test-token',
        )
        self.assertEqual(
            mock_get.call_args.kwargs['params']['filter[number]'],
            'CMAU1234567',
        )

    @patch('core.tracking.terminal49.requests.post')
    @patch('core.tracking.terminal49.requests.get')
    def test_adapter_crea_tracking_request_con_endpoint_y_scac_correctos(
        self, mock_get, mock_post,
    ):
        list_response = Mock(status_code=200)
        list_response.json.return_value = {'data': [], 'included': []}
        mock_get.return_value = list_response
        create_response = Mock(status_code=201)
        create_response.json.return_value = {
            'data': {
                'id': 'request-id',
                'attributes': {'status': 'pending'},
            }
        }
        mock_post.return_value = create_response

        result = get_adapter(self.naviera).fetch(self.contenedor)

        self.assertEqual(result.raw['tracking_request'], 'pending')
        self.assertTrue(mock_post.call_args.args[0].endswith('/tracking_requests'))
        self.assertEqual(
            mock_post.call_args.kwargs['json']['data']['attributes'],
            {
                'request_type': 'container',
                'request_number': 'CMAU1234567',
                'scac': 'CMDU',
            },
        )
        self.assertEqual(
            mock_post.call_args.kwargs['headers']['Content-Type'],
            'application/vnd.api+json',
        )

    @override_settings(TRACKING={
        'TERMINAL49_TOKEN': '',
        'TERMINAL49_WEBHOOK_SECRET': 'test-webhook-secret',
    })
    def test_adapter_no_simula_si_falta_api_token(self):
        with self.assertRaisesMessage(RuntimeError, 'TERMINAL49_API_TOKEN'):
            get_adapter(self.naviera)

    def _post_signed_webhook(self, payload, secret='test-webhook-secret'):
        body = json.dumps(payload).encode('utf-8')
        signature = hmac.new(
            secret.encode('utf-8'), body, hashlib.sha256,
        ).hexdigest()
        return self.client.post(
            reverse('tracking_webhook'),
            data=body,
            content_type='application/json',
            HTTP_X_T49_WEBHOOK_SIGNATURE=signature,
        )

    def test_webhook_actualiza_eta_estado_y_notifica_arribo_idempotente(self):
        payload = {
            'data': {
                'id': 'notification-id',
                'type': 'webhook_notification',
                'attributes': {'event': 'container.transport.vessel_arrived'},
            },
            'included': [
                {
                    'id': 'container-id',
                    'type': 'container',
                    'attributes': {'number': self.contenedor.numero_contenedor},
                },
                {
                    'id': 'shipment-id',
                    'type': 'shipment',
                    'attributes': {'pod_eta_at': '2026-11-21T08:00:00Z'},
                },
            ],
        }

        response = self._post_signed_webhook(payload)
        self.contenedor.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.contenedor.eta_actual, date(2026, 11, 21))
        self.assertEqual(self.contenedor.estado, 'ARRIBADO')
        self.assertEqual(len(mail.outbox), 1)

        repeated = self._post_signed_webhook(payload)
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)

    def test_webhook_rechaza_firma_invalida(self):
        response = self._post_signed_webhook(
            {'data': {'attributes': {'event': 'container.transport.vessel_arrived'}}},
            secret='wrong-secret',
        )

        self.assertEqual(response.status_code, 401)
        self.contenedor.refresh_from_db()
        self.assertEqual(self.contenedor.estado, 'TRANSITO')

    def test_webhook_eta_de_shipment_actualiza_por_bill_of_lading(self):
        self.contenedor.bl = 'BOL-T49-001'
        self.contenedor.save(update_fields=['bl'])
        payload = {
            'data': {
                'id': 'eta-notification',
                'attributes': {'event': 'shipment.estimated.arrival'},
            },
            'included': [
                {
                    'type': 'shipment',
                    'attributes': {'bill_of_lading_number': 'BOL-T49-001'},
                },
                {
                    'type': 'estimated_event',
                    'attributes': {'timestamp': '2026-11-25T10:00:00Z'},
                },
            ],
        }

        response = self._post_signed_webhook(payload)

        self.contenedor.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.contenedor.eta_actual, date(2026, 11, 25))
        self.assertEqual(self.contenedor.estado, 'TRANSITO')

    @override_settings(
        DEBUG=False,
        TRACKING={
            'TERMINAL49_TOKEN': 'test-token',
            'TERMINAL49_WEBHOOK_SECRET': '',
        },
    )
    def test_webhook_en_produccion_requiere_secreto_configurado(self):
        response = self.client.post(
            reverse('tracking_webhook'),
            data='{}',
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 503)
