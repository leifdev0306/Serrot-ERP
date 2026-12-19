"""Forms for import cost sheets and ONAT status."""
from django import forms

from core.models import ControlFiscalONAT, FichaCosto


class FichaCostoForm(forms.ModelForm):
    metodo = forms.ChoiceField(
        choices=FichaCosto.METODOS,
        label='Método de importación',
        widget=forms.Select(attrs={'id': 'id_metodo', 'class': 'custom-input'}),
    )

    class Meta:
        model = FichaCosto
        fields = [
            'actor_economico', 'puerto_entrada', 'tasa_cambio_cup_usd',
            'valor_fob_usd', 'factura_importadora_usd', 'factura_importadora_eur',
            'flete_internacional_usd', 'seguro_internacional_usd',
            'porcentaje_arancel', 'tasa_isv', 'tasa_servicios_aduaneros_usd',
            'gastos_portuarios_thc_usd', 'dias_almacenaje',
            'tarifa_almacenaje_diaria_usd', 'transporte_interno_usd',
            'otros_gastos_operativos_usd', 'agencia_importadora',
            'numero_resolucion_agencia', 'comision_agencia_estatal_usd',
            'moneda_original_comision', 'numero_facultad_mincex',
            'fecha_vigencia_facultad', 'costo_obtencion_facultad_usd',
            'honorarios_agente_aduanal_usd', 'costos_onat_usd',
            'moneda_original_honorarios', 'observaciones',
        ]
        labels = {
            'valor_fob_usd': 'Factura del contenedor / valor FOB (USD)',
            'factura_importadora_usd': 'Factura de la importadora (USD)',
            'factura_importadora_eur': 'Factura de la importadora (EUR)',
        }
        widgets = {
            'fecha_vigencia_facultad': forms.DateInput(attrs={'type': 'date'}),
            'observaciones': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.is_bound:
            metodo = self.data.get('metodo')
        elif self.instance.pk:
            metodo = self.instance.contenedor.metodo_importacion
        else:
            metodo = self.initial.get('metodo', 'AGENCIA_ESTATAL')
        self.fields['metodo'].initial = metodo

        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'custom-input')
            if isinstance(field, (forms.DecimalField, forms.IntegerField)):
                step = '1' if isinstance(field, forms.IntegerField) else '0.01'
                field.widget.attrs.setdefault('step', step)
                field.widget.attrs.setdefault('min', '0')

        agencia_fields = (
            'agencia_importadora', 'numero_resolucion_agencia',
            'comision_agencia_estatal_usd', 'moneda_original_comision',
        )
        mipyme_fields = (
            'numero_facultad_mincex', 'fecha_vigencia_facultad',
            'costo_obtencion_facultad_usd', 'honorarios_agente_aduanal_usd',
            'costos_onat_usd', 'moneda_original_honorarios',
        )
        for name in agencia_fields:
            self.fields[name].disabled = metodo != 'AGENCIA_ESTATAL'
        for name in mipyme_fields:
            self.fields[name].disabled = metodo != 'MIPYME_DIRECTA'

    def clean(self):
        cleaned = super().clean()
        metodo = cleaned.get('metodo')
        if metodo == 'AGENCIA_ESTATAL' and not cleaned.get('agencia_importadora'):
            self.add_error(
                'agencia_importadora',
                'Obligatorio cuando el método es Agencia Estatal.',
            )
        elif metodo == 'MIPYME_DIRECTA' and not cleaned.get('numero_facultad_mincex'):
            self.add_error(
                'numero_facultad_mincex',
                'Obligatorio cuando el método es MIPYME Directa.',
            )
        return cleaned


class ControlFiscalONATForm(forms.ModelForm):
    class Meta:
        model = ControlFiscalONAT
        fields = [
            'registro_onat_vigente', 'certificado_no_adeudo_vigente',
            'fecha_emision_certificado', 'fecha_vencimiento_certificado',
            'observaciones',
        ]
        widgets = {
            'fecha_emision_certificado': forms.DateInput(attrs={'type': 'date'}),
            'fecha_vencimiento_certificado': forms.DateInput(attrs={'type': 'date'}),
            'observaciones': forms.Textarea(attrs={'rows': 3}),
        }

    def clean(self):
        cleaned = super().clean()
        if (
            cleaned.get('certificado_no_adeudo_vigente')
            and not cleaned.get('fecha_vencimiento_certificado')
        ):
            raise forms.ValidationError(
                'Indica la fecha de vencimiento del certificado de no adeudo vigente.'
            )
        return cleaned


class PrecioVentaContenedorForm(forms.Form):
    precio_venta_usd = forms.DecimalField(
        max_digits=14, decimal_places=2, min_value=0, required=False,
        widget=forms.NumberInput(attrs={
            'class': 'custom-input', 'step': '0.01', 'min': '0',
        }),
    )
