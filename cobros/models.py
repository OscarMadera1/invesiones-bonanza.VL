from decimal import Decimal
from django.contrib.auth.models import User
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from clientes.models import Cliente
from empleados.models import Empleado


class RutaCobro(models.Model):
    nombre = models.CharField(max_length=100)
    municipio = models.ForeignKey('inventario.Municipio', on_delete=models.CASCADE)
    zona = models.ForeignKey('zonas.Zona', on_delete=models.SET_NULL, null=True, blank=True)
    cobrador = models.ForeignKey(Empleado, on_delete=models.PROTECT, limit_choices_to={'tipo': 'cobrador'})
    fecha_programada = models.DateField()

    def __str__(self):
        return f"{self.nombre} - {self.fecha_programada}"


class Cuota(models.Model):
    venta = models.ForeignKey(
        'ventas.Venta',
        on_delete=models.CASCADE,
        related_name='cuotas',
        null=True,
        blank=True,
    )
    numero_cuota = models.PositiveIntegerField(default=1)
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT)
    monto = models.DecimalField(max_digits=10, decimal_places=2)
    fecha_vencimiento = models.DateField()
    pagado = models.BooleanField(default=False)

    @property
    def total_pagado(self):
        res = self.pagos.aggregate(total=Sum('monto_pagado'))['total']
        return res or Decimal('0.00')

    @property
    def saldo_pendiente(self):
        return max(Decimal('0.00'), self.monto - self.total_pagado)

    @property
    def esta_vencida(self):
        return (not self.pagado) and self.fecha_vencimiento < timezone.localdate()

    def recalcular_estado(self):
        nuevo_pagado = self.total_pagado >= self.monto
        if self.pagado != nuevo_pagado:
            self.pagado = nuevo_pagado
            self.save(update_fields=['pagado'])
        if self.venta_id:
            self.venta.actualizar_estado_pago()

    def __str__(self):
        origen = f"Venta #{self.venta_id} - Cuota {self.numero_cuota}" if self.venta_id else f"Cuota #{self.id}"
        estado = 'Pagado' if self.pagado else f"Saldo: ${self.saldo_pendiente:.2f}"
        return f"{origen} ({self.cliente}) - {estado}"


class Pago(models.Model):
    METODO_PAGO_CHOICES = [
        ('efectivo', 'Efectivo'),
        ('transferencia', 'Transferencia'),
        ('nequi', 'Nequi / Daviplata'),
        ('otro', 'Otro'),
    ]

    cuota = models.ForeignKey(Cuota, on_delete=models.PROTECT, related_name='pagos')
    cobrador = models.ForeignKey(Empleado, on_delete=models.CASCADE, limit_choices_to={'tipo': 'cobrador'})
    monto_pagado = models.DecimalField(max_digits=10, decimal_places=2)
    metodo_pago = models.CharField(max_length=20, choices=METODO_PAGO_CHOICES, default='efectivo')
    comprobante = models.CharField(max_length=50, blank=True, null=True)
    evidencia = models.FileField(upload_to='comprobantes_pagos/%Y/%m/', blank=True, null=True)
    latitud = models.DecimalField(max_digits=9, decimal_places=7, null=True, blank=True)
    longitud = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    fecha_pago = models.DateTimeField(default=timezone.now)
    observaciones = models.TextField(blank=True, null=True)

    @property
    def evidencia_es_imagen(self):
        if not self.evidencia or not self.evidencia.name:
            return False
        nombre = self.evidencia.name.lower()
        return nombre.endswith(('.jpg', '.jpeg', '.png', '.webp', '.gif'))

    def save(self, *args, **kwargs):
        cuota_anterior_id = None
        if self.pk:
            cuota_anterior_id = (
                Pago.objects.filter(pk=self.pk).values_list('cuota_id', flat=True).first()
            )
        super().save(*args, **kwargs)
        self.cuota.recalcular_estado()
        if cuota_anterior_id and cuota_anterior_id != self.cuota_id:
            cuota_anterior = Cuota.objects.filter(pk=cuota_anterior_id).first()
            if cuota_anterior:
                cuota_anterior.recalcular_estado()

    def delete(self, *args, **kwargs):
        cuota = self.cuota
        result = super().delete(*args, **kwargs)
        cuota.recalcular_estado()
        return result

    def __str__(self):
        return f"Pago #{self.id} de ${self.monto_pagado} ({self.get_metodo_pago_display()}) el {self.fecha_pago.date()}"


class VisitaCobro(models.Model):
    RESULTADO_CHOICES = [
        ('no_estaba', 'Cliente no se encontraba'),
        ('promesa_pago', 'Promesa de pago'),
        ('reprogramado', 'Reprogramado'),
        ('sin_dinero', 'Sin disponibilidad de pago'),
        ('otro', 'Otro'),
    ]

    ruta = models.ForeignKey(RutaCobro, on_delete=models.SET_NULL, null=True, blank=True, related_name='visitas')
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name='visitas_cobro')
    cuota = models.ForeignKey(Cuota, on_delete=models.SET_NULL, null=True, blank=True, related_name='visitas')
    cobrador = models.ForeignKey(Empleado, on_delete=models.PROTECT, limit_choices_to={'tipo': 'cobrador'})
    resultado = models.CharField(max_length=25, choices=RESULTADO_CHOICES)
    fecha_promesa = models.DateField(null=True, blank=True)
    observaciones = models.TextField(blank=True)
    latitud = models.DecimalField(max_digits=9, decimal_places=7, null=True, blank=True)
    longitud = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    fecha_visita = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-fecha_visita']

    def __str__(self):
        return f"Visita a {self.cliente} ({self.get_resultado_display()}) - {self.fecha_visita.date()}"


class CierreCaja(models.Model):
    ESTADO_CHOICES = [
        ('pendiente', 'Pendiente de aprobación'),
        ('aprobado', 'Aprobado'),
        ('observado', 'Con observación'),
    ]

    cobrador = models.ForeignKey(Empleado, on_delete=models.PROTECT, limit_choices_to={'tipo': 'cobrador'})
    fecha = models.DateField(default=timezone.localdate)
    total_efectivo = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    total_digital = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    total_recaudado = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    gastos_ruta = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    efectivo_entregado = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    observaciones = models.TextField(blank=True)
    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES, default='pendiente')
    aprobado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='cierres_aprobados')
    fecha_aprobacion = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('cobrador', 'fecha')
        ordering = ['-fecha', '-id']

    @property
    def efectivo_esperado(self):
        return max(Decimal('0.00'), self.total_efectivo - self.gastos_ruta)

    @property
    def diferencia(self):
        return self.efectivo_entregado - self.efectivo_esperado

    def __str__(self):
        return f"Cierre {self.cobrador} ({self.fecha}) - ${self.total_recaudado}"
