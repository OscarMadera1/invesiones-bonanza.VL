from decimal import Decimal
from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from .models import CierreCaja, Cuota, Pago, RutaCobro, VisitaCobro


class RutaCobroForm(forms.ModelForm):
    class Meta:
        model = RutaCobro
        fields = ['nombre', 'municipio', 'zona', 'cobrador', 'fecha_programada']
        widgets = {
            'fecha_programada': forms.DateInput(attrs={'type': 'date'}),
        }


class CuotaForm(forms.ModelForm):
    class Meta:
        model = Cuota
        fields = ['venta', 'numero_cuota', 'cliente', 'monto', 'fecha_vencimiento', 'pagado']
        widgets = {
            'fecha_vencimiento': forms.DateInput(attrs={'type': 'date'}),
        }

    def clean_monto(self):
        monto = self.cleaned_data['monto']
        if monto <= 0:
            raise ValidationError("El monto debe ser mayor que cero.")
        return monto

    def clean_fecha_vencimiento(self):
        fecha = self.cleaned_data['fecha_vencimiento']
        if not self.instance.pk and fecha < timezone.localdate():
            raise ValidationError("La fecha de vencimiento no puede ser en el pasado.")
        return fecha


class PagoForm(forms.ModelForm):
    EXTENSIONES_PERMITIDAS = ('.jpg', '.jpeg', '.png', '.webp', '.pdf')
    MAX_EVIDENCIA_BYTES = 5 * 1024 * 1024  # 5 MB

    class Meta:
        model = Pago
        fields = [
            'cuota',
            'cobrador',
            'monto_pagado',
            'metodo_pago',
            'comprobante',
            'evidencia',
            'fecha_pago',
            'latitud',
            'longitud',
            'observaciones',
        ]
        widgets = {
            'fecha_pago': forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
            'evidencia': forms.ClearableFileInput(attrs={'accept': '.jpg,.jpeg,.png,.webp,.pdf', 'class': 'form-control'}),
            'latitud': forms.NumberInput(attrs={'class': 'form-control', 'step': 'any', 'id': 'id_latitud', 'placeholder': 'Automático (GPS)'}),
            'longitud': forms.NumberInput(attrs={'class': 'form-control', 'step': 'any', 'id': 'id_longitud', 'placeholder': 'Automático (GPS)'}),
            'observaciones': forms.Textarea(attrs={'rows': 2}),
        }
        labels = {
            'evidencia': 'Foto / PDF del comprobante (opcional)',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['fecha_pago'].input_formats = ['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M']

        qs = Cuota.objects.select_related('cliente', 'venta').order_by('fecha_vencimiento', 'numero_cuota')
        if self.instance.pk and self.instance.cuota_id:
            qs = qs.filter(Q(pagado=False) | Q(pk=self.instance.cuota_id))
        else:
            qs = qs.filter(pagado=False)
        self.fields['cuota'].queryset = qs

    def clean_monto_pagado(self):
        monto = self.cleaned_data.get('monto_pagado')
        if monto is not None and monto <= Decimal('0.00'):
            raise ValidationError("El monto pagado debe ser mayor que cero.")
        return monto

    def clean_evidencia(self):
        archivo = self.cleaned_data.get('evidencia')
        if archivo and hasattr(archivo, 'name'):
            nombre = archivo.name.lower()
            if not nombre.endswith(self.EXTENSIONES_PERMITIDAS):
                raise ValidationError("Formato no permitido. Usa JPG, PNG, WEBP o PDF.")
            if getattr(archivo, 'size', 0) > self.MAX_EVIDENCIA_BYTES:
                raise ValidationError("El archivo de evidencia no puede superar 5 MB.")
        return archivo

    def clean(self):
        cleaned_data = super().clean()
        cuota = cleaned_data.get('cuota')
        monto_pagado = cleaned_data.get('monto_pagado')
        lat = cleaned_data.get('latitud')
        lon = cleaned_data.get('longitud')

        if (lat is None) != (lon is None):
            raise ValidationError("Debe ingresar tanto latitud como longitud, o dejar ambas vacías.")
        if lat is not None and lon is not None:
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValidationError("Coordenadas GPS inválidas.")

        if cuota and monto_pagado is not None:
            es_misma_cuota = bool(self.instance.pk and self.instance.cuota_id == cuota.id)
            if cuota.pagado and not es_misma_cuota:
                raise ValidationError("Esta cuota ya ha sido pagada en su totalidad.")

            saldo_disponible = cuota.saldo_pendiente
            if es_misma_cuota:
                pago_anterior = Pago.objects.filter(pk=self.instance.pk).values_list('monto_pagado', flat=True).first()
                saldo_disponible += pago_anterior or Decimal('0.00')

            if monto_pagado > saldo_disponible:
                raise ValidationError(
                    f"El monto pagado (${monto_pagado:.2f}) excede el saldo pendiente de la cuota (${saldo_disponible:.2f})."
                )

        return cleaned_data


class VisitaCobroForm(forms.ModelForm):
    class Meta:
        model = VisitaCobro
        fields = [
            'ruta',
            'cliente',
            'cuota',
            'cobrador',
            'resultado',
            'fecha_promesa',
            'observaciones',
            'latitud',
            'longitud',
        ]
        widgets = {
            'fecha_promesa': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'observaciones': forms.Textarea(attrs={'rows': 3, 'class': 'form-control', 'placeholder': 'Detalles de la visita o acuerdo con el cliente'}),
            'latitud': forms.NumberInput(attrs={'class': 'form-control', 'step': 'any', 'id': 'id_latitud', 'placeholder': 'Automático (GPS)'}),
            'longitud': forms.NumberInput(attrs={'class': 'form-control', 'step': 'any', 'id': 'id_longitud', 'placeholder': 'Automático (GPS)'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['cuota'].queryset = Cuota.objects.filter(pagado=False).select_related('cliente', 'venta')
        self.fields['ruta'].required = False
        self.fields['cuota'].required = False

    def clean(self):
        cleaned_data = super().clean()
        resultado = cleaned_data.get('resultado')
        fecha_promesa = cleaned_data.get('fecha_promesa')
        if resultado == 'promesa_pago' and not fecha_promesa:
            self.add_error('fecha_promesa', 'Debe indicar la fecha acordada para la promesa de pago.')
        return cleaned_data


class CierreCajaForm(forms.ModelForm):
    class Meta:
        model = CierreCaja
        fields = ['cobrador', 'fecha', 'gastos_ruta', 'efectivo_entregado', 'observaciones']
        widgets = {
            'fecha': forms.DateInput(attrs={'type': 'date', 'class': 'form-control', 'id': 'id_fecha'}),
            'gastos_ruta': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': 0, 'id': 'id_gastos_ruta'}),
            'efectivo_entregado': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': 0, 'id': 'id_efectivo_entregado'}),
            'observaciones': forms.Textarea(attrs={'rows': 2, 'class': 'form-control', 'placeholder': 'Detalle de gastos de ruta o novedades de caja'}),
        }

    def clean_gastos_ruta(self):
        val = self.cleaned_data.get('gastos_ruta')
        if val is None:
            return Decimal('0.00')
        if val < 0:
            raise ValidationError('Los gastos de ruta no pueden ser negativos.')
        return val

    def clean_efectivo_entregado(self):
        val = self.cleaned_data.get('efectivo_entregado')
        if val is None:
            return Decimal('0.00')
        if val < 0:
            raise ValidationError('El efectivo entregado no puede ser negativo.')
        return val

    def clean(self):
        cleaned_data = super().clean()
        cobrador = cleaned_data.get('cobrador')
        fecha = cleaned_data.get('fecha')
        if cobrador and fecha:
            qs = CierreCaja.objects.filter(cobrador=cobrador, fecha=fecha)
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise ValidationError(f'Ya existe un cierre de caja registrado para {cobrador} en la fecha {fecha}.')
        return cleaned_data
