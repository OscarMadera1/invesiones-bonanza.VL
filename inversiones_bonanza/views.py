import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import F, Sum
from django.http import HttpResponse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.generic import TemplateView

from clientes.models import Cliente
from cobros.models import Cuota, Pago
from inventario.models import InventarioBodega, Producto
from ventas.models import Venta


def pwa_manifest(request):
    manifest_path = Path(settings.BASE_DIR) / 'static' / 'manifest.json'
    return HttpResponse(manifest_path.read_text(encoding='utf-8'), content_type='application/manifest+json')


def pwa_service_worker(request):
    sw_path = Path(settings.BASE_DIR) / 'static' / 'sw.js'
    response = HttpResponse(sw_path.read_text(encoding='utf-8'), content_type='application/javascript')
    response['Service-Worker-Allowed'] = '/'
    return response


@method_decorator(login_required, name='dispatch')
class Home(TemplateView):
    template_name = "index.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        hoy = timezone.localdate()
        inicio_mes = hoy.replace(day=1)

        ventas_activas = Venta.objects.exclude(estado='cancelada')
        ventas_hoy_qs = ventas_activas.filter(fecha_venta__date=hoy)
        ventas_mes_qs = ventas_activas.filter(fecha_venta__date__gte=inicio_mes)

        pagos_hoy_monto = Pago.objects.filter(fecha_pago__date=hoy).aggregate(t=Sum('monto_pagado'))['t'] or Decimal('0.00')
        pagos_mes_monto = Pago.objects.filter(fecha_pago__date__gte=inicio_mes).aggregate(t=Sum('monto_pagado'))['t'] or Decimal('0.00')

        cuotas_pendientes_qs = Cuota.objects.filter(pagado=False).select_related('cliente', 'venta').prefetch_related('pagos')
        cartera_pendiente = Decimal('0.00')
        cartera_vencida = Decimal('0.00')
        cuotas_vencidas_count = 0

        for cuota in cuotas_pendientes_qs:
            saldo = cuota.saldo_pendiente
            cartera_pendiente += saldo
            if cuota.fecha_vencimiento < hoy:
                cartera_vencida += saldo
                cuotas_vencidas_count += 1

        cartera_al_dia = max(Decimal('0.00'), cartera_pendiente - cartera_vencida)

        # Serie de últimos 7 días: Ventas vs Recaudo
        dias = [hoy - timedelta(days=offset) for offset in range(6, -1, -1)]
        labels_7d = [d.strftime('%d/%m') for d in dias]
        ventas_7d = []
        recaudo_7d = []
        for d in dias:
            v_dia = ventas_activas.filter(fecha_venta__date=d).aggregate(t=Sum('total'))['t'] or Decimal('0.00')
            p_dia = Pago.objects.filter(fecha_pago__date=d).aggregate(t=Sum('monto_pagado'))['t'] or Decimal('0.00')
            ventas_7d.append(float(v_dia))
            recaudo_7d.append(float(p_dia))

        stock_bajo_qs = (
            InventarioBodega.objects.filter(cantidad__lte=F('cantidad_minima'))
            .select_related('bodega', 'producto')
            .order_by('cantidad')
        )

        proximas_cuotas = cuotas_pendientes_qs.order_by('fecha_vencimiento', 'numero_cuota')[:8]

        context.update({
            'total_clientes': Cliente.objects.count(),
            'total_productos': Producto.objects.count(),
            'ventas_hoy_count': ventas_hoy_qs.count(),
            'ventas_hoy_monto': ventas_hoy_qs.aggregate(t=Sum('total'))['t'] or Decimal('0.00'),
            'ventas_mes_monto': ventas_mes_qs.aggregate(t=Sum('total'))['t'] or Decimal('0.00'),
            'recaudo_hoy_monto': pagos_hoy_monto,
            'recaudo_mes_monto': pagos_mes_monto,
            'cartera_pendiente': cartera_pendiente,
            'cartera_vencida': cartera_vencida,
            'cartera_al_dia': cartera_al_dia,
            'cuotas_pendientes': cuotas_pendientes_qs.count(),
            'cuotas_vencidas_count': cuotas_vencidas_count,
            'stock_bajo': stock_bajo_qs.count(),
            'stock_bajo_items': stock_bajo_qs[:5],
            'proximas_cuotas': proximas_cuotas,
            'labels_7d': json.dumps(labels_7d, cls=DjangoJSONEncoder),
            'ventas_7d': json.dumps(ventas_7d, cls=DjangoJSONEncoder),
            'recaudo_7d': json.dumps(recaudo_7d, cls=DjangoJSONEncoder),
            'cartera_chart': json.dumps([float(cartera_al_dia), float(cartera_vencida)], cls=DjangoJSONEncoder),
        })
        return context
