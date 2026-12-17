from django.contrib.auth.models import User
from django.db import models
from proveedores.models import Proveedor


class Categoria(models.Model):
    nombre = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.nombre


class Producto(models.Model):
    nombre = models.CharField(max_length=100)
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, related_name='productos')
    descripcion = models.CharField(max_length=100)
    precio = models.DecimalField(max_digits=10, decimal_places=2)
    precio_venta = models.DecimalField(max_digits=10, decimal_places=2)
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name='productos')

    def __str__(self):
        return self.nombre


class Municipio(models.Model):
    nombre = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.nombre


class Bodega(models.Model):
    nombre = models.CharField(max_length=100)
    municipio = models.ForeignKey(Municipio, on_delete=models.PROTECT, related_name='bodegas')

    def __str__(self):
        return f'{self.nombre} ({self.municipio})'


class InventarioBodega(models.Model):
    bodega = models.ForeignKey(Bodega, on_delete=models.PROTECT, related_name='inventario')
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name='inventarios')
    cantidad = models.PositiveIntegerField()
    cantidad_minima = models.PositiveIntegerField()

    class Meta:
        unique_together = ('bodega', 'producto')

    def __str__(self):
        return f'{self.producto} en {self.bodega}: {self.cantidad}'


class MovimientoInventario(models.Model):
    TIPO_CHOICES = [
        ('entrada', 'Entrada / Compra'),
        ('salida_venta', 'Salida por Venta'),
        ('devolucion_venta', 'Devolución / Ajuste Venta'),
        ('ajuste', 'Ajuste Manual'),
        ('traslado_salida', 'Traslado (Salida)'),
        ('traslado_entrada', 'Traslado (Entrada)'),
    ]

    bodega = models.ForeignKey(Bodega, on_delete=models.PROTECT, related_name='movimientos')
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name='movimientos')
    tipo = models.CharField(max_length=25, choices=TIPO_CHOICES)
    cantidad = models.PositiveIntegerField()
    stock_anterior = models.PositiveIntegerField()
    stock_nuevo = models.PositiveIntegerField()
    usuario = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    venta = models.ForeignKey('ventas.Venta', on_delete=models.SET_NULL, null=True, blank=True, related_name='movimientos_inventario')
    observacion = models.CharField(max_length=255, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-id']

    def __str__(self):
        return f'{self.get_tipo_display()} - {self.producto} ({self.cantidad}) en {self.bodega}'
