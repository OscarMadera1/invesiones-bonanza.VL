from decimal import Decimal
from django.db import models
from django.db.models import Sum

from clientes.models import Cliente
from empleados.models import Empleado
from inventario.models import Producto


class Venta(models.Model):
    TIPO_VENTA_CHOICES = [
        ('contado', 'Contado'),
        ('credito', 'Crédito'),
    ]
    PERIODICIDAD_CHOICES = [
        ('diaria', 'Diaria'),
        ('semanal', 'Semanal'),
        ('quincenal', 'Quincenal'),
        ('mensual', 'Mensual'),
    ]
    ESTADO_CHOICES = [
        ('pendiente', 'Pendiente'),
        ('finalizada', 'Finalizada'),
        ('cancelada', 'Cancelada'),
    ]

    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT)
    vendedor = models.ForeignKey(Empleado, on_delete=models.PROTECT)
    fecha_venta = models.DateTimeField(auto_now_add=True)
    descuento = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    latitud = models.DecimalField(max_digits=9, decimal_places=7, null=True, blank=True)
    longitud = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    municipio = models.ForeignKey('inventario.municipio', on_delete=models.PROTECT)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'), blank=True, null=True)
    zona = models.ForeignKey('zonas.Zona', on_delete=models.PROTECT)
    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES, default='pendiente')

    # Condiciones de pago / crédito
    tipo_venta = models.CharField(max_length=15, choices=TIPO_VENTA_CHOICES, default='contado')
    cuota_inicial = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    numero_cuotas = models.PositiveIntegerField(default=1)
    periodicidad = models.CharField(max_length=15, choices=PERIODICIDAD_CHOICES, default='semanal')
    fecha_primer_pago = models.DateField(null=True, blank=True)
    motivo_cancelacion = models.CharField(max_length=255, blank=True, default='')
    fecha_cancelacion = models.DateTimeField(null=True, blank=True)

    @property
    def total_seguro(self):
        return self.total or Decimal('0.00')

    @property
    def subtotal_productos(self):
        res = self.detalles.aggregate(total=Sum('subtotal'))['total']
        return res or Decimal('0.00')

    @property
    def valor_descuento(self):
        return max(Decimal('0.00'), self.subtotal_productos - self.total_seguro)

    @property
    def costo_total_productos(self):
        total_costo = Decimal('0.00')
        for detalle in self.detalles.select_related('producto').all():
            total_costo += detalle.producto.precio * Decimal(detalle.cantidad)
        return total_costo

    @property
    def utilidad_estimada(self):
        if self.estado == 'cancelada':
            return Decimal('0.00')
        return self.total_seguro - self.costo_total_productos

    @property
    def monto_financiado(self):
        if self.tipo_venta != 'credito':
            return Decimal('0.00')
        return max(Decimal('0.00'), self.total_seguro - (self.cuota_inicial or Decimal('0.00')))

    @property
    def total_pagado_cuotas(self):
        from cobros.models import Pago
        res = Pago.objects.filter(cuota__venta=self).aggregate(total=Sum('monto_pagado'))['total']
        return res or Decimal('0.00')

    @property
    def total_abonado(self):
        if self.tipo_venta == 'contado':
            return self.total_seguro if self.estado == 'finalizada' else Decimal('0.00')
        return min(self.total_seguro, (self.cuota_inicial or Decimal('0.00')) + self.total_pagado_cuotas)

    @property
    def saldo_pendiente(self):
        if self.estado == 'cancelada':
            return Decimal('0.00')
        return max(Decimal('0.00'), self.total_seguro - self.total_abonado)

    @property
    def tiene_pagos_registrados(self):
        from cobros.models import Pago
        return Pago.objects.filter(cuota__venta=self).exists()

    def actualizar_estado_pago(self):
        if self.estado == 'cancelada':
            return
        if self.tipo_venta == 'credito':
            cuotas_qs = self.cuotas.all()
            if cuotas_qs.exists():
                nuevo_estado = 'finalizada' if not cuotas_qs.filter(pagado=False).exists() else 'pendiente'
            else:
                nuevo_estado = 'finalizada' if self.saldo_pendiente <= Decimal('0.00') else 'pendiente'
            if self.estado != nuevo_estado:
                self.estado = nuevo_estado
                self.save(update_fields=['estado'])

    def __str__(self):
        return f"Venta #{self.id} - Cliente: {self.cliente} - Total: {self.total}"


class VentaDetalle(models.Model):
    venta = models.ForeignKey(Venta, on_delete=models.PROTECT, related_name='detalles')
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name='detalles')
    cantidad = models.PositiveIntegerField()
    precio_unitario = models.DecimalField(max_digits=12, decimal_places=2)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f"{self.producto.nombre} x {self.cantidad} (Venta #{self.venta.id})"
