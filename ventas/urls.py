from django.urls import path
from .views import (
    VentaListView,
    VentaCreateView,
    VentaUpdateView,
    VentaDeleteView,
    VentaCancelarView,
    VentaDetailView,
    MapaVentasView,
    stock_disponible,
    cliente_estado_cartera,
)

app_name = 'ventas'

urlpatterns = [
    path('', VentaListView.as_view(), name='venta_list'),
    path('crear/', VentaCreateView.as_view(), name='venta_crear'),
    path('editar/<int:pk>/', VentaUpdateView.as_view(), name='venta_editar'),
    path('eliminar/<int:pk>/', VentaDeleteView.as_view(), name='venta_eliminar'),
    path('cancelar/<int:pk>/', VentaCancelarView.as_view(), name='venta_cancelar'),
    path('detalle/<int:pk>/', VentaDetailView.as_view(), name='venta_detalle'),
    path('mapa/', MapaVentasView.as_view(), name='mapa_ventas'),
    path('api/stock-disponible/', stock_disponible, name='stock_disponible'),
    path('api/cliente-estado/', cliente_estado_cartera, name='cliente_estado_cartera'),

]