from decimal import Decimal
from django import forms
from django.forms import inlineformset_factory

from empleados.models import Empleado
from inventario.models import Municipio
from zonas.models import Zona
from .models import Venta, VentaDetalle


class VentaForm(forms.ModelForm):
    class Meta:
        model = Venta
        fields = [
            'cliente',
            'vendedor',
            'descuento',
            'latitud',
            'longitud',
            'municipio',
            'zona',
            'total',
            'estado',
            'tipo_venta',
            'cuota_inicial',
            'numero_cuotas',
            'periodicidad',
            'fecha_primer_pago',
        ]
        widgets = {
            'cliente': forms.Select(attrs={'class': 'form-select'}),
            'vendedor': forms.Select(attrs={'class': 'form-select'}),
            'descuento': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': 0, 'max': 100}),
            'municipio': forms.Select(attrs={'class': 'form-select'}),
            'zona': forms.Select(attrs={'class': 'form-select'}),
            'latitud': forms.NumberInput(attrs={'class': 'form-control', 'step': 'any', 'id': 'id_latitud', 'placeholder': 'Opcional (GPS)'}),
            'longitud': forms.NumberInput(attrs={'class': 'form-control', 'step': 'any', 'id': 'id_longitud', 'placeholder': 'Opcional (GPS)'}),
            'estado': forms.Select(attrs={'class': 'form-select'}),
            'total': forms.HiddenInput(),
            'tipo_venta': forms.Select(attrs={'class': 'form-select', 'id': 'id_tipo_venta'}),
            'cuota_inicial': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': 0, 'id': 'id_cuota_inicial'}),
            'numero_cuotas': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 120, 'id': 'id_numero_cuotas'}),
            'periodicidad': forms.Select(attrs={'class': 'form-select', 'id': 'id_periodicidad'}),
            'fecha_primer_pago': forms.DateInput(attrs={'type': 'date', 'class': 'form-control', 'id': 'id_fecha_primer_pago'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo_venta'].required = False
        self.fields['cuota_inicial'].required = False
        self.fields['numero_cuotas'].required = False
        self.fields['periodicidad'].required = False
        self.fields['fecha_primer_pago'].required = False

    def clean_descuento(self):
        descuento = self.cleaned_data.get('descuento')
        if descuento is None:
            return Decimal('0.00')
        if descuento < 0 or descuento > 100:
            raise forms.ValidationError("El descuento debe estar entre 0% y 100%.")
        return descuento

    def clean_tipo_venta(self):
        return self.cleaned_data.get('tipo_venta') or 'contado'

    def clean_cuota_inicial(self):
        cuota_inicial = self.cleaned_data.get('cuota_inicial')
        if cuota_inicial is None:
            return Decimal('0.00')
        if cuota_inicial < 0:
            raise forms.ValidationError("La cuota inicial no puede ser negativa.")
        return cuota_inicial

    def clean_numero_cuotas(self):
        numero_cuotas = self.cleaned_data.get('numero_cuotas')
        if numero_cuotas is None:
            return 1
        if numero_cuotas < 1 or numero_cuotas > 120:
            raise forms.ValidationError("El número de cuotas debe estar entre 1 y 120.")
        return numero_cuotas

    def clean_periodicidad(self):
        return self.cleaned_data.get('periodicidad') or 'semanal'

    def clean(self):
        cleaned_data = super().clean()
        lat = cleaned_data.get("latitud")
        lon = cleaned_data.get("longitud")

        if (lat is None) != (lon is None):
            raise forms.ValidationError("Debe ingresar tanto latitud como longitud, o dejar ambas vacías.")

        if lat is not None and lon is not None:
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise forms.ValidationError("Coordenadas GPS inválidas.")

        return cleaned_data


class VentaDetalleForm(forms.ModelForm):
    class Meta:
        model = VentaDetalle
        fields = ['producto', 'cantidad', 'precio_unitario', 'subtotal']
        widgets = {
            'producto': forms.Select(attrs={'class': 'form-select'}),
            'cantidad': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'step': '1'}),
            'precio_unitario': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': 0}),
            'subtotal': forms.NumberInput(attrs={'class': 'form-control', 'readonly': True}),
        }


class FiltroMapaVentasForm(forms.Form):
    fecha_inicio = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}))
    fecha_fin = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}))
    vendedor = forms.ModelChoiceField(queryset=Empleado.objects.all(), required=False)
    municipio = forms.ChoiceField(required=False)
    zona = forms.ChoiceField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        municipios_ids = Venta.objects.values_list('municipio', flat=True).distinct()
        zonas_ids = Venta.objects.values_list('zona', flat=True).distinct()

        municipios = Municipio.objects.filter(id__in=municipios_ids).order_by('nombre')
        zonas = Zona.objects.filter(id__in=zonas_ids).order_by('nombre')

        self.fields['municipio'].choices = [('', 'Todos')] + [(str(m.id), str(m)) for m in municipios]
        self.fields['zona'].choices = [('', 'Todas')] + [(str(z.id), str(z)) for z in zonas]

        self.fields['municipio'].widget.attrs.update({'class': 'form-select select2'})
        self.fields['zona'].widget.attrs.update({'class': 'form-select select2'})
        self.fields['vendedor'].widget.attrs.update({'class': 'form-select select2'})


VentaDetalleFormSet = inlineformset_factory(
    Venta,
    VentaDetalle,
    form=VentaDetalleForm,
    extra=1,
    can_delete=True,
)
