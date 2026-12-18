from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from . import reports, views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.Home.as_view(), name='home'),
    path('manifest.json', views.pwa_manifest, name='pwa_manifest'),
    path('sw.js', views.pwa_service_worker, name='pwa_service_worker'),
    path('reportes/', reports.reportes_panel, name='reportes_panel'),
    path('reportes/exportar/ventas/', reports.exportar_ventas_csv, name='exportar_ventas_csv'),
    path('reportes/exportar/cartera/', reports.exportar_cartera_csv, name='exportar_cartera_csv'),
    path('reportes/exportar/comisiones/', reports.exportar_comisiones_csv, name='exportar_comisiones_csv'),
    path('reportes/exportar/inventario/', reports.exportar_inventario_csv, name='exportar_inventario_csv'),
    path('account/', include('django.contrib.auth.urls')),
    path('api/v1/', include('api.urls')),
    path('clientes/', include('clientes.urls')),
    path('cobros/', include('cobros.urls')),
    path('empleados/', include('empleados.urls')),
    path('inventario/', include('inventario.urls')),
    path('ventas/', include('ventas.urls')),
    path('proveedores/', include('proveedores.urls', namespace='proveedores')),
    path('zonas/', include('zonas.urls', namespace='zonas')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
