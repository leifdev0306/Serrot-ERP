"""Importar Excel con una sola subida y confirmación desde la sesión."""
import uuid
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.db import DatabaseError
from django.shortcuts import redirect, render

from core.decorators import role_required
from core.services.excel import importar_excel, parse_excel


SESSION_KEY = 'serrot_import_uuid'
EXTENSION_KEY = 'serrot_import_extension'
ALLOWED_EXTENSIONS = {'.xlsx', '.xlsm'}


def _import_tmp_dir() -> Path:
    return Path(settings.MEDIA_ROOT) / 'imports' / 'tmp'


def _session_file_path(request) -> Path | None:
    identifier = request.session.get(SESSION_KEY)
    extension = request.session.get(EXTENSION_KEY)
    if not identifier or extension not in ALLOWED_EXTENSIONS:
        return None
    try:
        safe_identifier = uuid.UUID(str(identifier)).hex
    except (ValueError, TypeError, AttributeError):
        return None
    return _import_tmp_dir() / f'{safe_identifier}{extension}'


def _limpiar_temporal(request, extra_path: Path | None = None) -> None:
    old_path = _session_file_path(request)
    request.session.pop(SESSION_KEY, None)
    request.session.pop(EXTENSION_KEY, None)

    paths = {old_path} if old_path else set()
    if extra_path:
        temp_dir = _import_tmp_dir().resolve()
        if extra_path.resolve().parent == temp_dir:
            paths.add(extra_path)
    for path in paths:
        path.unlink(missing_ok=True)


@role_required('ADMIN', 'OPERADOR')
def importar_excel_view(request):
    if request.method != 'POST':
        _limpiar_temporal(request)
        return render(request, 'excel_import/upload.html')

    if request.POST.get('action') == 'confirm':
        full_path = _session_file_path(request)
        if full_path is None:
            _limpiar_temporal(request)
            messages.error(request, 'La sesión de importación expiró. Sube el archivo nuevamente.')
            return redirect('excel_importar')
        if not full_path.is_file():
            _limpiar_temporal(request, full_path)
            messages.error(request, 'El archivo temporal ya no está disponible. Sube el Excel nuevamente.')
            return redirect('excel_importar')

        try:
            with full_path.open('rb') as uploaded_file:
                result = importar_excel(uploaded_file, usuario=request.user.username)
        except (OSError, DatabaseError) as exc:
            messages.error(request, f'No se pudo completar la importación: {exc}')
            return redirect('excel_importar')
        finally:
            _limpiar_temporal(request, full_path)

        for error in result.errores[:10]:
            messages.error(request, error)
        for duplicate in result.duplicados:
            messages.warning(request, duplicate)
        messages.success(
            request,
            f'Importación completada: {result.creados} creados, '
            f'{result.actualizados} actualizados, {result.omitidos} omitidos, '
            f'{result.pagos_historicos} pagos históricos y '
            f'{result.pagos_pendientes} pagos pendientes.',
        )
        return redirect('contenedores_lista')

    uploaded_file = request.FILES.get('archivo')
    if not uploaded_file:
        messages.error(request, 'Debes seleccionar un archivo.')
        return redirect('excel_importar')

    extension = Path(uploaded_file.name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        messages.error(request, 'Solo se aceptan archivos .xlsx o .xlsm.')
        return redirect('excel_importar')

    _limpiar_temporal(request)
    import_dir = _import_tmp_dir()
    full_path = None
    try:
        import_dir.mkdir(parents=True, exist_ok=True)
        identifier = uuid.uuid4().hex
        full_path = import_dir / f'{identifier}{extension}'
        with full_path.open('xb') as destination:
            for chunk in uploaded_file.chunks():
                destination.write(chunk)
    except OSError as exc:
        if full_path:
            _limpiar_temporal(request, full_path)
        messages.error(request, f'No se pudo guardar el archivo temporal: {exc}')
        return redirect('excel_importar')

    request.session[SESSION_KEY] = identifier
    request.session[EXTENSION_KEY] = extension
    try:
        with full_path.open('rb') as saved_file:
            parsed = parse_excel(saved_file)
    except OSError as exc:
        _limpiar_temporal(request, full_path)
        messages.error(request, f'No se pudo leer el archivo: {exc}')
        return redirect('excel_importar')

    return render(request, 'excel_import/preview.html', {
        'filas': parsed.filas,
        'errores': parsed.errores,
        'duplicados': parsed.duplicados,
        'header_row_index': parsed.header_row_index,
        'filename': uploaded_file.name,
    })
