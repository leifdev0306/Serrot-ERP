"""Formulario de creación y edición de contenedores."""
from decimal import Decimal

from django import forms
from django.utils import timezone

from core.models import Contenedor


class ContenedorForm(forms.ModelForm):
    class Meta:
        model = Contenedor
        fields = [
            'numero_contenedor', 'orden', 'proveedor', 'naviera', 'producto',
            'bl', 'swb', 'precinto', 'numero_manifiesto',
            'barco', 'ship_period', 'ets', 'consignatario', 'notify',
            'responsable', 'estado_documental', 'telex_release', 'courier_number',
            'fecha_zarpe', 'eta_actual',
            'valor_factura_usd', 'valor_factura_eur',
            'flete_usd', 'seguro_usd', 'gastos_extra_usd',
            'metodo_importacion', 'porcentaje_arancel',
            'cliente_final', 'destino',
        ]
        widgets = {
            'numero_contenedor': forms.TextInput(attrs={'class': 'custom-input'}),
            'orden': forms.Select(attrs={'class': 'custom-input'}),
            'proveedor': forms.Select(attrs={'class': 'custom-input'}),
            'naviera': forms.Select(attrs={'class': 'custom-input'}),
            'producto': forms.Select(attrs={'class': 'custom-input'}),
            'cliente_final': forms.Select(attrs={'class': 'custom-input'}),
            'bl': forms.TextInput(attrs={'class': 'custom-input'}),
            'swb': forms.TextInput(attrs={'class': 'custom-input'}),
            'precinto': forms.TextInput(attrs={'class': 'custom-input'}),
            'numero_manifiesto': forms.TextInput(attrs={'class': 'custom-input'}),
            'barco': forms.TextInput(attrs={'class': 'custom-input'}),
            'ship_period': forms.TextInput(attrs={'class': 'custom-input'}),
            'ets': forms.DateInput(attrs={'type': 'date', 'class': 'custom-input'}, format='%Y-%m-%d'),
            'consignatario': forms.TextInput(attrs={'class': 'custom-input'}),
            'notify': forms.TextInput(attrs={'class': 'custom-input'}),
            'responsable': forms.TextInput(attrs={'class': 'custom-input'}),
            'estado_documental': forms.TextInput(attrs={'class': 'custom-input'}),
            'telex_release': forms.TextInput(attrs={'class': 'custom-input'}),
            'courier_number': forms.TextInput(attrs={'class': 'custom-input'}),
            'metodo_importacion': forms.Select(attrs={'class': 'custom-input'}),
            'porcentaje_arancel': forms.NumberInput(
                attrs={'class': 'custom-input', 'step': '0.01', 'min': '0'},
            ),
            'fecha_zarpe': forms.DateInput(
                attrs={'type': 'date', 'class': 'custom-input'},
                format='%Y-%m-%d',
            ),
            'eta_actual': forms.DateInput(
                attrs={'type': 'date', 'class': 'custom-input'},
                format='%Y-%m-%d',
            ),
            'valor_factura_usd': forms.NumberInput(
                attrs={'class': 'custom-input', 'step': '0.01'},
            ),
            'valor_factura_eur': forms.NumberInput(
                attrs={'class': 'custom-input', 'step': '0.01'},
            ),
            'flete_usd': forms.NumberInput(
                attrs={'class': 'custom-input', 'step': '0.01'},
            ),
            'seguro_usd': forms.NumberInput(
                attrs={'class': 'custom-input', 'step': '0.01'},
            ),
            'gastos_extra_usd': forms.NumberInput(
                attrs={'class': 'custom-input', 'step': '0.01'},
            ),
            'destino': forms.TextInput(attrs={'class': 'custom-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.fields['fecha_zarpe'].initial = timezone.localdate()
        self.fields['fecha_zarpe'].input_formats = ['%Y-%m-%d']
        self.fields['eta_actual'].input_formats = ['%Y-%m-%d']
        self.fields['ets'].input_formats = ['%Y-%m-%d']

    def clean(self):
        data = super().clean()
        proveedor = data.get('proveedor')
        if proveedor and proveedor.requiere_naviera and not data.get('naviera'):
            raise forms.ValidationError(
                f'El proveedor {proveedor.nombre} requiere naviera.'
            )
        metodo = data.get('metodo_importacion')
        if metodo == 'NACIONALIZADO':
            data['porcentaje_arancel'] = Decimal('6.00')
        elif metodo in ('NO_NACIONALIZADO', 'TRANSITO'):
            data['porcentaje_arancel'] = Decimal('0.00')
        return data
