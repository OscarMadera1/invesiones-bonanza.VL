from django import forms
from .models import Cliente


class ClienteForm(forms.ModelForm):
    class Meta:
        model = Cliente
        fields = [
            'identificacion',
            'nombre',
            'apellido',
            'telefono',
            'codeudor',
            'direccion',
            'zona',
            'municipio',
            'latitud',
            'longitud',
        ]
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'apellido': forms.TextInput(attrs={'class': 'form-control'}),
            'identificacion': forms.TextInput(attrs={'class': 'form-control'}),
            'telefono': forms.TextInput(attrs={'class': 'form-control'}),
            'codeudor': forms.TextInput(attrs={'class': 'form-control'}),
            'direccion': forms.TextInput(attrs={'class': 'form-control'}),
            'zona': forms.Select(attrs={'class': 'form-select'}),
            'municipio': forms.Select(attrs={'class': 'form-select'}),
            'latitud': forms.NumberInput(attrs={'class': 'form-control', 'step': 'any', 'placeholder': 'Ej. 8.7479840'}),
            'longitud': forms.NumberInput(attrs={'class': 'form-control', 'step': 'any', 'placeholder': 'Ej. -75.8814280'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        lat = cleaned_data.get('latitud')
        lon = cleaned_data.get('longitud')
        if (lat is None) != (lon is None):
            raise forms.ValidationError('Debe ingresar tanto latitud como longitud, o dejar ambas vacías.')
        if lat is not None and lon is not None:
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise forms.ValidationError('Coordenadas GPS inválidas.')
        return cleaned_data
