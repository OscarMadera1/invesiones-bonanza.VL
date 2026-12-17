from django.contrib import admin
from .models import CierreCaja, Cuota, Pago, RutaCobro, VisitaCobro

admin.site.register(RutaCobro)
admin.site.register(Cuota)
admin.site.register(Pago)
admin.site.register(VisitaCobro)
admin.site.register(CierreCaja)
