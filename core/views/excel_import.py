"""Importar Excel — flujo de 2 pasos sin re-subir."""
import uuid
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect, render

from core.decorators import role_required
from core.services.excel import importar_excel, parse_excel


IMPORT_TMP_DIR = Path(settings.MEDIA_ROOT) / 'imports' / 'tmp'
IMPORT_TMP_DIR.mkdir(parents=True, exist_ok=True)

SESSION_KEY = 'serrot_import_uuid'


@role_required('ADMIN', 'OPERADOR')
def importar_excel_view(request):
    if request.method != 'POST':
        _limpiar_temporal(request)
        return render(request, 'excel_import/upload.html')

    action = request.POST.get('action', '')

    # ─── CONFIRMAR: usar el archivo temporal guardado ─────
    if action == 'confirm':
        uuid_str = request.session.get(SESSION_KEY)
        if not uuid_str:
            messages.error(request, 'La sesión de importación expiró. Sube el archivo nuevamente.')
            return redirect('excel_importar')

        full_path = IMPORT_TMP_DIR / f'{uuid_str}.xlsx'
        if not full_path.exists():
            messages.error(request, 'El archivo ya no está disponible. Sube el Excel nuevamente.')
            request.session.pop(SESSION_KEY, None)
            return redirect('excel_importar')

        try:
            with open(full_path, 'rb') as f:
                result = importar_excel(
                    f,
                    usuario=request.user.username,
                    permitir_precios=request.user.perfil.rol == 'ADMIN',
                )

            # Limpieza
            _limpiar_temporal(request, full_path)

            if result.errores:
                for e in result.errores[:10]:
                    messages.error(request, e)
                    
            if result.duplicados:
                for d in result.duplicados[:5]:
                    messages.warning(request, d)

            messages.success(
                request,
                f'Importación completada: {result.creados} creados, '
                f'{result.actualizados} actualizados, {result.omitidos} omitidos, '
                f'{result.pagos_historicos} pagos históricos, '
                f'{result.pagos_pendientes} pagos pendientes.'
            )
            return redirect('contenedores_lista')
        except Exception as e:
            messages.error(request, f'Error al importar: {e}')
            return redirect('excel_importar')

    # ─── PREVIEW: guardar archivo + parsear ───────────────
    archivo = request.FILES.get('archivo')
    if not archivo:
        messages.error(request, 'Debes seleccionar un archivo.')
        return redirect('excel_importar')

    if not archivo.name.lower().endswith(('.xlsx', '.xlsm')):
        messages.error(request, 'Solo se aceptan archivos .xlsx o .xlsm.')
        return redirect('excel_importar')

    # Limpiar import anterior si existía
    _limpiar_temporal(request)

    # Guardar
    uuid_str = str(uuid.uuid4())
    full_path = IMPORT_TMP_DIR / f'{uuid_str}.xlsx'
    with open(full_path, 'wb') as dest:
        for chunk in archivo.chunks():
            dest.write(chunk)

    request.session[SESSION_KEY] = uuid_str

    # Parsear
    try:
        with open(full_path, 'rb') as f:
            parsed = parse_excel(f)
    except Exception as e:
        messages.error(request, f'No se pudo leer el archivo: {e}')
        _limpiar_temporal(request, full_path)
        return redirect('excel_importar')

    return render(request, 'excel_import/preview.html', {
        'filas': parsed.filas,
        'errores': parsed.errores,
        'duplicados': parsed.duplicados,
        'omitidos_eta': parsed.omitidos_eta,
        'filename': archivo.name,
        'total_creables': sum(
            1 for f in parsed.filas
            if f.get('numero_contenedor') and f.get('valor_factura_usd')
        ),
    })


def _limpiar_temporal(request, extra_path: Path | None = None):
    """Borra el archivo temporal anterior y limpia la session."""
    uuid_str = request.session.pop(SESSION_KEY, None)
    if uuid_str:
        path = IMPORT_TMP_DIR / f'{uuid_str}.xlsx'
        if path.exists():
            path.unlink(missing_ok=True)
    if extra_path and extra_path.exists():
        extra_path.unlink(missing_ok=True)