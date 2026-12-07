"""Gestión de usuarios — solo ADMIN."""
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from core.decorators import role_required
from core.forms.usuarios import UsuarioCreateForm, UsuarioEditForm


@role_required('ADMIN')
def usuarios_list(request):
    users = User.objects.select_related('perfil').order_by('-is_active', 'username')
    query = request.GET.get('q', '').strip()
    if query:
        users = users.filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
        )
    page_obj = Paginator(users, 20).get_page(request.GET.get('page'))
    extra_qs = urlencode({key: value for key, value in request.GET.items() if key != 'page'})
    if extra_qs:
        extra_qs += '&'
    return render(request, 'usuarios/list.html', {
        'page_obj': page_obj,
        'extra_qs': extra_qs,
        'q': query,
    })


@role_required('ADMIN')
def usuario_crear(request):
    form = UsuarioCreateForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        messages.success(
            request,
            f'Usuario "{user.username}" creado con rol {user.perfil.get_rol_display()}.',
        )
        return redirect('usuarios_list')
    return render(request, 'usuarios/create.html', {'form': form})


@role_required('ADMIN')
def usuario_editar(request, pk):
    user = get_object_or_404(User, pk=pk)
    form = UsuarioEditForm(request.POST or None, instance=user)
    if request.method == 'POST' and form.is_valid():
        if user == request.user and not form.cleaned_data['is_active']:
            form.add_error('is_active', 'No puedes desactivar tu propio usuario.')
        elif user == request.user and form.cleaned_data['rol'] != 'ADMIN':
            form.add_error('rol', 'No puedes cambiar tu propio rol.')
        else:
            form.save()
            messages.success(request, f'Usuario "{user.username}" actualizado.')
            return redirect('usuarios_list')
    return render(request, 'usuarios/edit.html', {'form': form, 'usuario': user})


@role_required('ADMIN')
@require_POST
def usuario_toggle_activo(request, pk):
    user = get_object_or_404(User, pk=pk)
    if user == request.user:
        messages.error(request, 'No puedes desactivar tu propio usuario.')
        return redirect('usuarios_list')
    user.is_active = not user.is_active
    user.save(update_fields=['is_active'])
    action = 'activado' if user.is_active else 'desactivado'
    messages.success(request, f'Usuario "{user.username}" {action}.')
    return redirect('usuarios_list')
