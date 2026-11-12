"""Pruebas de supervisión y sincronización manual del tracking."""
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth.models import User
from django.template.defaultfilters import date as format_date
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.admin import ContenedorAdmin
from core.models import (
    Contenedor, Naviera, Orden, PerfilUsuario, Producto, Proveedor,
)


class TrackingUITest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='tracking-operator',
            password='test-password',
        )
        self.profile, _ = PerfilUsuario.objects.update_or_create(
            usuario=self.user,
            defaults={'rol': 'ADMIN'},
        )
        self.proveedor = Proveedor.objects.create(nombre='Proveedor UI tracking')
        self.orden = Orden.objects.create(
            numero='ORD-TRACK-UI',
            proveedor=self.proveedor,
            fecha=date.today(),
        )
        self.producto = Producto.objects.create(nombre='Producto UI tracking')
        self.contenedor = Contenedor.objects.create(
            numero_contenedor='TRACKUI00001',
            orden=self.orden,
            proveedor=self.proveedor,
            naviera=Naviera.objects.create(nombre='CMA CGM', codigo='CMA'),
            producto=self.producto,
            valor_factura_usd=Decimal('100'),
            tracking_actualizado=timezone.now(),
        )
        self.client.force_login(self.user)

    def test_detalle_muestra_sincronizacion_y_fecha_de_tracking(self):
        response = self.client.get(
            reverse('contenedor_detalle', args=[self.contenedor.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Sincronizar Tracking')
        self.assertContains(response, 'Último tracking')
        self.assertContains(
            response,
            format_date(
                timezone.localtime(self.contenedor.tracking_actualizado),
                'd M Y H:i',
            ),
        )

    def test_detalle_indica_cuando_nunca_se_consulto_tracking(self):
        self.contenedor.tracking_actualizado = None
        self.contenedor.save(update_fields=['tracking_actualizado'])

        response = self.client.get(
            reverse('contenedor_detalle', args=[self.contenedor.pk])
        )

        self.assertContains(response, 'Nunca')

    @patch(
        'core.views.contenedores.actualizar_contenedor',
        return_value={
            'ok': True,
            'cambios': [
                'ETA actualizada: 2026-11-01 → 2026-11-12',
                'Estado actualizado: TRANSITO → ARRIBADO',
            ],
            'recien_creado': False,
            'ya_existia': False,
            'eta_anterior': '2026-11-01',
            'eta_nueva': '2026-11-12',
            'estado_anterior': 'TRANSITO',
            'estado_nuevo': 'ARRIBADO',
            'estado_anterior_label': 'En tránsito',
            'estado_nuevo_label': 'Arribado',
            'arribo_aplicado': True,
            'raw_response': {
                'source': 'terminal49',
                'message': '</script><script>alert(1)</script>',
            },
        },
    )
    def test_post_sincroniza_y_muestra_modal_seguro_con_diferencias(self, mock_sync):
        response = self.client.post(
            reverse('contenedor_sync_tracking', args=[self.contenedor.pk])
        )

        self.assertRedirects(
            response,
            reverse('contenedor_detalle', args=[self.contenedor.pk]),
            fetch_redirect_response=False,
        )
        mock_sync.assert_called_once()
        self.assertIn(
            f'tracking_result_{self.contenedor.pk}',
            response.wsgi_request.session,
        )
        detail = self.client.get(response.url)
        self.assertIsNotNone(detail.context['tracking_result'])
        self.assertContains(detail, 'Resultado de sincronización')
        self.assertContains(detail, 'En tránsito')
        self.assertContains(detail, 'Arribado')
        self.assertContains(detail, '2026-11-01')
        self.assertContains(detail, '2026-11-12')
        self.assertContains(detail, 'tracking-raw-data')
        self.assertNotContains(detail, '<script>alert(1)</script>')

        next_detail = self.client.get(response.url)
        self.assertNotContains(next_detail, 'Resultado de sincronización')

    @patch(
        'core.views.contenedores.actualizar_contenedor',
        return_value={
            'ok': True,
            'cambios': [],
            'recien_creado': True,
            'ya_existia': False,
            'eta_anterior': None,
            'eta_nueva': None,
            'estado_anterior': 'TRANSITO',
            'estado_nuevo': 'TRANSITO',
            'estado_anterior_label': 'En tránsito',
            'estado_nuevo_label': 'En tránsito',
            'arribo_aplicado': False,
            'raw_response': {
                'source': 'terminal49',
                'tracking_request': 'pending',
                'tracking_request_id': 'request-id',
            },
        },
    )
    def test_modal_explains_que_el_tracking_nuevo_es_asincrono(self, _mock_sync):
        response = self.client.post(
            reverse('contenedor_sync_tracking', args=[self.contenedor.pk])
        )
        detail = self.client.get(response.url)

        self.assertContains(detail, 'Seguimiento registrado en Terminal49.')
        self.assertContains(detail, 'puede tardar en publicar los datos')
        self.assertContains(detail, 'request-id')

    @patch('core.views.contenedores.actualizar_contenedor')
    def test_sincronizacion_rechaza_get_y_roles_sin_permiso(self, mock_sync):
        url = reverse('contenedor_sync_tracking', args=[self.contenedor.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        mock_sync.assert_not_called()

        self.profile.rol = 'CONTADOR'
        self.profile.save(update_fields=['rol'])
        self.assertEqual(self.client.post(url).status_code, 403)
        mock_sync.assert_not_called()

    def test_sincronizacion_no_permite_contenedores_archivados(self):
        self.contenedor.archivado = True
        self.contenedor.save(update_fields=['archivado'])

        response = self.client.post(
            reverse('contenedor_sync_tracking', args=[self.contenedor.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_admin_muestra_tracking_como_solo_lectura_y_colapsable(self):
        model_admin = admin.site._registry[Contenedor]
        fields = {
            field
            for _, options in model_admin.fieldsets
            for field in options['fields']
        }
        tracking_fieldset = next(
            options for title, options in model_admin.fieldsets
            if title == 'Tracking (solo lectura)'
        )

        self.assertIsInstance(model_admin, ContenedorAdmin)
        self.assertIn('tracking_actualizado', model_admin.list_display)
        self.assertIn('tracking_actualizado', model_admin.readonly_fields)
        self.assertIn('tracking_raw', model_admin.readonly_fields)
        self.assertTrue({'tracking_actualizado', 'tracking_raw'} <= fields)
        self.assertIn('collapse', tracking_fieldset['classes'])
