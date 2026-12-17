from django.urls import path
from . import views

app_name = 'bonanza_cobros'

urlpatterns = [
    # Rutas de RutaCobro
    path('rutas/', views.RutaCobroListView.as_view(), name='ruta_list'),
    path('rutas/crear/', views.RutaCobroCreateView.as_view(), name='ruta_create'),
    path('rutas/<int:pk>/hoja/', views.RutaCobroDetailView.as_view(), name='ruta_hoja'),
    path('rutas/editar/<int:pk>/', views.RutaCobroUpdateView.as_view(), name='ruta_update'),
    path('rutas/eliminar/<int:pk>/', views.RutaCobroDeleteView.as_view(), name='ruta_delete'),

    # Rutas de Cuota
    path('cuotas/', views.CuotaListView.as_view(), name='cuota_list'),
    path('cuotas/crear/', views.CuotaCreateView.as_view(), name='cuota_create'),
    path('cuotas/editar/<int:pk>/', views.CuotaUpdateView.as_view(), name='cuota_update'),
    path('cuotas/eliminar/<int:pk>/', views.CuotaDeleteView.as_view(), name='cuota_delete'),

    # Rutas de Pago
    path('pagos/', views.PagoListView.as_view(), name='pago_list'),
    path('pagos/crear/', views.PagoCreateView.as_view(), name='pago_create'),
    path('pagos/editar/<int:pk>/', views.PagoUpdateView.as_view(), name='pago_update'),
    path('pagos/eliminar/<int:pk>/', views.PagoDeleteView.as_view(), name='pago_delete'),
    path('pagos/<int:pk>/recibo/', views.PagoReciboView.as_view(), name='pago_recibo'),

    # Visitas y Novedades de Cobro
    path('visitas/', views.VisitaCobroListView.as_view(), name='visita_list'),
    path('visitas/registrar/', views.VisitaCobroCreateView.as_view(), name='visita_create'),

    # Cierres de Caja Diarios
    path('cierres/', views.CierreCajaListView.as_view(), name='cierre_list'),
    path('cierres/crear/', views.CierreCajaCreateView.as_view(), name='cierre_create'),
    path('cierres/<int:pk>/estado/', views.cierre_cambiar_estado, name='cierre_cambiar_estado'),
    path('api/resumen-cierre/', views.cierre_resumen_api, name='cierre_resumen_api'),
]
