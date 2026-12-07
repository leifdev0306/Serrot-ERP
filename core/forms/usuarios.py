"""Formularios de gestión de usuarios."""
from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from core.models import PerfilUsuario


class UsuarioRoleFormMixin:
    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        users = User.objects.filter(username__iexact=username)
        if self.instance.pk:
            users = users.exclude(pk=self.instance.pk)
        if users.exists():
            raise forms.ValidationError('Ya existe un usuario con ese nombre.')
        return username

    def clean(self):
        data = super().clean()
        password = data.get('password')
        password_confirm = data.get('password_confirm')
        if password and password_confirm and password != password_confirm:
            self.add_error('password_confirm', 'Las contraseñas no coinciden.')
        if password:
            password_user = User(
                username=data.get('username', ''),
                first_name=data.get('first_name', ''),
                last_name=data.get('last_name', ''),
                email=data.get('email', ''),
            )
            try:
                validate_password(password, user=password_user)
            except ValidationError as error:
                self.add_error('password', error)
        return data

    def save(self, commit=True):
        user = super().save(commit=False)
        password = self.cleaned_data.get('password')
        if password:
            user.set_password(password)
        if commit:
            with transaction.atomic():
                user.save()
                perfil, _ = PerfilUsuario.objects.get_or_create(usuario=user)
                perfil.rol = self.cleaned_data['rol']
                perfil.save(update_fields=['rol'])
        return user


class UsuarioCreateForm(UsuarioRoleFormMixin, forms.ModelForm):
    password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={'class': 'custom-input', 'placeholder': 'Contraseña'},
        ),
        label='Contraseña',
    )
    password_confirm = forms.CharField(
        widget=forms.PasswordInput(
            attrs={'class': 'custom-input', 'placeholder': 'Confirmar contraseña'},
        ),
        label='Confirmar contraseña',
    )
    rol = forms.ChoiceField(
        choices=PerfilUsuario.ROLES,
        widget=forms.Select(attrs={'class': 'custom-input'}),
    )

    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name', 'email']
        widgets = {
            'username': forms.TextInput(
                attrs={'class': 'custom-input', 'placeholder': 'usuario'},
            ),
            'first_name': forms.TextInput(
                attrs={'class': 'custom-input', 'placeholder': 'Nombre'},
            ),
            'last_name': forms.TextInput(
                attrs={'class': 'custom-input', 'placeholder': 'Apellido'},
            ),
            'email': forms.EmailInput(
                attrs={'class': 'custom-input', 'placeholder': 'correo@ejemplo.com'},
            ),
        }


class UsuarioEditForm(UsuarioRoleFormMixin, forms.ModelForm):
    password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={
                'class': 'custom-input',
                'placeholder': 'Dejar en blanco para no cambiar',
            },
        ),
        required=False,
        label='Nueva contraseña',
    )
    rol = forms.ChoiceField(
        choices=PerfilUsuario.ROLES,
        widget=forms.Select(attrs={'class': 'custom-input'}),
    )

    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name', 'email', 'is_active']
        widgets = {
            'username': forms.TextInput(attrs={'class': 'custom-input'}),
            'first_name': forms.TextInput(attrs={'class': 'custom-input'}),
            'last_name': forms.TextInput(attrs={'class': 'custom-input'}),
            'email': forms.EmailInput(attrs={'class': 'custom-input'}),
            'is_active': forms.CheckboxInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            try:
                self.fields['rol'].initial = self.instance.perfil.rol
            except PerfilUsuario.DoesNotExist:
                self.fields['rol'].initial = 'OPERADOR'
