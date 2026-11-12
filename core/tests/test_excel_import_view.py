from decimal import Decimal
from io import BytesIO
from pathlib import Path
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import Workbook

from core.models import Contenedor
from core.views.excel_import import EXTENSION_KEY, SESSION_KEY


def build_excel_upload():
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.append([
        'Container', 'Número contrato', 'PRODUCTO', 'Marca', 'Costo',
    ])
    worksheet.append([
        'CMAU7654321', 'TEST-01', 'Pollo', 'Proveedor de prueba', 1200,
    ])
    content = BytesIO()
    workbook.save(content)
    return SimpleUploadedFile(
        'importacion.xlsx',
        content.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


class ExcelImportViewTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username='excel-operator', password='test-password')

    def setUp(self):
        self.temp_media = tempfile.TemporaryDirectory()
        self.settings_override = override_settings(MEDIA_ROOT=self.temp_media.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.addCleanup(self.temp_media.cleanup)
        self.client.force_login(self.user)

    def test_preview_then_confirm_uses_saved_upload_and_cleans_file(self):
        response = self.client.post(
            reverse('excel_importar'),
            {'archivo': build_excel_upload()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Vista previa')
        session = self.client.session
        identifier = session[SESSION_KEY]
        extension = session[EXTENSION_KEY]
        path = Path(self.temp_media.name) / 'imports' / 'tmp' / f'{identifier}{extension}'
        self.assertTrue(path.is_file())

        response = self.client.post(
            reverse('excel_importar'),
            {'action': 'confirm'},
        )

        self.assertRedirects(response, reverse('contenedores_lista'))
        self.assertFalse(path.exists())
        self.assertFalse(SESSION_KEY in self.client.session)
        self.assertTrue(Contenedor.objects.filter(
            numero_contenedor='CMAU7654321',
            valor_factura_usd=Decimal('1200.00'),
        ).exists())

    def test_get_cancel_removes_pending_temporary_file(self):
        self.client.post(
            reverse('excel_importar'),
            {'archivo': build_excel_upload()},
        )
        session = self.client.session
        identifier = session[SESSION_KEY]
        extension = session[EXTENSION_KEY]
        path = Path(self.temp_media.name) / 'imports' / 'tmp' / f'{identifier}{extension}'
        self.assertTrue(path.is_file())

        response = self.client.get(reverse('excel_importar'))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(path.exists())
        self.assertFalse(SESSION_KEY in self.client.session)

    def test_confirm_without_valid_session_does_not_read_arbitrary_path(self):
        session = self.client.session
        session[SESSION_KEY] = '..\\outside'
        session[EXTENSION_KEY] = '.xlsx'
        session.save()

        response = self.client.post(
            reverse('excel_importar'),
            {'action': 'confirm'},
        )

        self.assertRedirects(response, reverse('excel_importar'))
        self.assertFalse(SESSION_KEY in self.client.session)
