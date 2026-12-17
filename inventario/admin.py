from django.contrib import admin
from .models import Bodega, Categoria, InventarioBodega, MovimientoInventario, Municipio, Producto

admin.site.register(Municipio)
admin.site.register(InventarioBodega)
admin.site.register(Bodega)
admin.site.register(Producto)
admin.site.register(Categoria)
admin.site.register(MovimientoInventario)
