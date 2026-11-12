"""Decoradores de autorización."""
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

from core.models import PerfilUsuario


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')
            try:
                rol = request.user.perfil.rol
            except PerfilUsuario.DoesNotExist:
                raise PermissionDenied('Sin perfil asignado.')
            if rol not in roles:
                raise PermissionDenied(f'Rol "{rol}" no autorizado para esta acción.')
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator


def logistica_required(view_func):
    return role_required('ADMIN', 'LOGISTICA', 'GESTOR_ADUANAL')(view_func)
