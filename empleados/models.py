from decimal import Decimal
from django.contrib.auth.models import User
from django.db import models


class Empleado(models.Model):
    TIPO_CHOICES = (
        ('vendedor', 'Vendedor'),
        ('cobrador', 'Cobrador'),
    )

    usuario = models.OneToOneField(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='empleado',
    )
    identificacion = models.CharField(max_length=20, unique=True)
    nombre = models.CharField(max_length=100)
    apellido = models.CharField(max_length=100)
    telefono = models.CharField(max_length=15, blank=True, null=True)
    direccion = models.CharField(max_length=255, blank=True, null=True)
    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES)
    porcentaje_comision = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('5.00'),
        help_text='Porcentaje de comisión sobre ventas (vendedor) o recaudo (cobrador).',
    )
    activo = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.nombre} {self.apellido} ({self.get_tipo_display()})"
