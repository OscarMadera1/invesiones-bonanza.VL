from django.db import models


class Cliente(models.Model):
    identificacion = models.CharField(max_length=20, unique=True)
    nombre = models.CharField(max_length=150)
    apellido = models.CharField(max_length=150)
    codeudor = models.CharField(max_length=150)
    telefono = models.CharField(max_length=20)
    direccion = models.CharField(max_length=255)
    zona = models.ForeignKey('zonas.Zona', on_delete=models.SET_NULL, null=True)
    municipio = models.ForeignKey('inventario.Municipio', on_delete=models.SET_NULL, null=True)
    latitud = models.DecimalField(max_digits=9, decimal_places=7, null=True, blank=True)
    longitud = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)

    @property
    def coordenadas_efectivas(self):
        """
        Devuelve (lat, lon) como floats usando primero las coordenadas fijas del cliente
        y como respaldo la última venta con ubicación GPS registrada.
        """
        if self.latitud is not None and self.longitud is not None:
            return float(self.latitud), float(self.longitud)
        ultima_venta = (
            self.venta_set.filter(latitud__isnull=False, longitud__isnull=False)
            .order_by('-fecha_venta')
            .values_list('latitud', 'longitud')
            .first()
        )
        if ultima_venta:
            return float(ultima_venta[0]), float(ultima_venta[1])
        return None

    def __str__(self):
        return f'{self.nombre} {self.apellido}'
