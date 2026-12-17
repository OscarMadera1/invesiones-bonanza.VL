from django import forms
from .models import Bodega, Categoria, InventarioBodega, Municipio, Producto


class ProductoForm(forms.ModelForm):
    class Meta:
        model = Producto
        fields = ['nombre', 'categoria', 'descripcion', 'precio', 'precio_venta', 'proveedor']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre del producto'}),
            'categoria': forms.Select(attrs={'class': 'form-select'}),
            'descripcion': forms.TextInput(attrs={'class': 'form-control'}),
            'precio': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Precio base'}),
            'precio_venta': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Precio de venta'}),
            'proveedor': forms.Select(attrs={'class': 'form-select'}),
        }


class CategoriaForm(forms.ModelForm):
    class Meta:
        model = Categoria
        fields = ['nombre']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre de la categoría'}),
        }


class MunicipioForm(forms.ModelForm):
    class Meta:
        model = Municipio
        fields = ['nombre']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre del municipio'}),
        }


class BodegaForm(forms.ModelForm):
    class Meta:
        model = Bodega
        fields = ['nombre', 'municipio']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre de la bodega'}),
            'municipio': forms.Select(attrs={'class': 'form-select'}),
        }


class InventarioBodegaForm(forms.ModelForm):
    class Meta:
        model = InventarioBodega
        fields = ['producto', 'cantidad', 'cantidad_minima']
        widgets = {
            'producto': forms.Select(attrs={'class': 'form-select'}),
            'cantidad': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Cantidad en stock'}),
            'cantidad_minima': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Cantidad mínima en stock'}),
        }


class MovimientoInventarioForm(forms.Form):
    OPERACION_CHOICES = [
        ('entrada', 'Entrada de Mercancía / Compra'),
        ('ajuste', 'Ajuste Manual (definir stock exacto)'),
        ('traslado', 'Traslado entre Bodegas'),
    ]

    operacion = forms.ChoiceField(
        choices=OPERACION_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_operacion'}),
    )
    bodega = forms.ModelChoiceField(
        queryset=Bodega.objects.select_related('municipio').all(),
        label='Bodega (o Bodega Origen)',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    bodega_destino = forms.ModelChoiceField(
        queryset=Bodega.objects.select_related('municipio').all(),
        required=False,
        label='Bodega Destino (solo traslados)',
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_bodega_destino'}),
    )
    producto = forms.ModelChoiceField(
        queryset=Producto.objects.all(),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    cantidad = forms.IntegerField(
        min_value=0,
        label='Cantidad (o stock final si es ajuste)',
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
    )
    observacion = forms.CharField(
        max_length=255,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. Compra factura #123'}),
    )

    def clean(self):
        cleaned_data = super().clean()
        operacion = cleaned_data.get('operacion')
        bodega = cleaned_data.get('bodega')
        bodega_destino = cleaned_data.get('bodega_destino')
        cantidad = cleaned_data.get('cantidad')

        if operacion in ('entrada', 'traslado') and (cantidad is None or cantidad <= 0):
            self.add_error('cantidad', 'La cantidad debe ser mayor que cero.')

        if operacion == 'traslado':
            if not bodega_destino:
                self.add_error('bodega_destino', 'Debe seleccionar una bodega destino para el traslado.')
            elif bodega and bodega_destino and bodega.id == bodega_destino.id:
                self.add_error('bodega_destino', 'La bodega destino debe ser diferente a la de origen.')

        return cleaned_data
