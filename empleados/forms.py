from django import forms
from .models import Empleado


class EmpleadoForm(forms.ModelForm):
    class Meta:
        model = Empleado
        fields = [
            'usuario',
            'identificacion',
            'nombre',
            'apellido',
            'telefono',
            'direccion',
            'tipo',
            'porcentaje_comision',
            'activo',
        ]
        widgets = {
            'usuario': forms.Select(attrs={'class': 'form-select'}),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'porcentaje_comision': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': 0, 'max': 100}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
