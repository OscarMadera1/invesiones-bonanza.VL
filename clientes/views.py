import json
from decimal import Decimal
from django.contrib import messages
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from usuarios.permissions import role_required
from cobros.models import Cuota, Pago, VisitaCobro
from ventas.models import Venta
from zonas.models import Zona
from .forms import ClienteForm
from .models import Cliente


@role_required('admin', 'vendedor', 'cobrador')
def cliente_list(request):
    clientes = Cliente.objects.select_related('zona', 'municipio')
    return render(request, 'bonanza_clientes/cliente_list.html', {'clientes': clientes})


@role_required('admin', 'vendedor', 'cobrador')
def cliente_mapa(request):
    zona_id = request.GET.get('zona', '')
    clientes_qs = Cliente.objects.select_related('zona', 'municipio').all()
    if zona_id:
        clientes_qs = clientes_qs.filter(zona_id=zona_id)

    hoy = timezone.localdate()
    cuotas_pendientes = (
        Cuota.objects.filter(pagado=False, cliente__in=clientes_qs)
        .prefetch_related('pagos')
    )
    estado_por_cliente = {}
    for c in cuotas_pendientes:
        info = estado_por_cliente.setdefault(c.cliente_id, {'saldo': Decimal('0.00'), 'vencida': False})
        info['saldo'] += c.saldo_pendiente
        if c.fecha_vencimiento < hoy:
            info['vencida'] = True

    clientes_mapa = []
    sin_gps_count = 0
    for cli in clientes_qs:
        coords = cli.coordenadas_efectivas
        if not coords:
            sin_gps_count += 1
            continue
        info = estado_por_cliente.get(cli.id, {'saldo': Decimal('0.00'), 'vencida': False})
        estado = 'mora' if info['vencida'] else ('pendiente' if info['saldo'] > 0 else 'al_dia')
        clientes_mapa.append({
            'id': cli.id,
            'nombre': str(cli),
            'direccion': cli.direccion,
            'telefono': cli.telefono,
            'zona': str(cli.zona) if cli.zona else '-',
            'lat': coords[0],
            'lon': coords[1],
            'saldo': float(info['saldo']),
            'estado': estado,
            'detalle_url': reverse('bonanza_clientes:cliente_detail', args=[cli.id]),
        })

    return render(request, 'bonanza_clientes/cliente_mapa.html', {
        'zonas': Zona.objects.all(),
        'zona_filtro': zona_id,
        'clientes_con_gps': len(clientes_mapa),
        'clientes_sin_gps': sin_gps_count,
        'clientes_json': json.dumps(clientes_mapa, cls=DjangoJSONEncoder),
    })


@role_required('admin', 'vendedor', 'cobrador')
def cliente_detail(request, pk):
    cliente = get_object_or_404(Cliente.objects.select_related('zona', 'municipio'), pk=pk)
    ventas = (
        Venta.objects.filter(cliente=cliente)
        .select_related('vendedor', 'zona')
        .prefetch_related('cuotas__pagos')
        .order_by('-fecha_venta')
    )
    cuotas = (
        Cuota.objects.filter(cliente=cliente)
        .select_related('venta')
        .prefetch_related('pagos')
        .order_by('pagado', 'fecha_vencimiento', 'numero_cuota')
    )
    pagos = (
        Pago.objects.filter(cuota__cliente=cliente)
        .select_related('cuota', 'cuota__venta', 'cobrador')
        .order_by('-fecha_pago')
    )
    visitas = (
        VisitaCobro.objects.filter(cliente=cliente)
        .select_related('cobrador', 'cuota')
        .order_by('-fecha_visita')[:15]
    )

    hoy = timezone.localdate()
    total_comprado = sum((v.total_seguro for v in ventas if v.estado != 'cancelada'), Decimal('0.00'))
    total_abonado = sum((v.total_abonado for v in ventas if v.estado != 'cancelada'), Decimal('0.00'))
    saldo_pendiente_ventas = sum((v.saldo_pendiente for v in ventas if v.estado != 'cancelada'), Decimal('0.00'))
    # Incluir cuotas manuales sin venta asociada en el saldo total
    saldo_cuotas_manuales = sum(
        (c.saldo_pendiente for c in cuotas if c.venta_id is None and not c.pagado),
        Decimal('0.00'),
    )
    saldo_pendiente = saldo_pendiente_ventas + saldo_cuotas_manuales
    cuotas_vencidas_count = sum(1 for c in cuotas if (not c.pagado and c.fecha_vencimiento < hoy))

    return render(request, 'bonanza_clientes/cliente_detail.html', {
        'cliente': cliente,
        'ventas': ventas,
        'cuotas': cuotas,
        'pagos': pagos,
        'visitas': visitas,
        'total_comprado': total_comprado,
        'total_abonado': total_abonado,
        'saldo_pendiente': saldo_pendiente,
        'cuotas_vencidas_count': cuotas_vencidas_count,
    })


@role_required('admin', 'vendedor')
def cliente_create(request):
    form = ClienteForm(request.POST or None)
    if form.is_valid():
        form.save()
        messages.success(request, "Cliente creado correctamente.")
        return redirect('bonanza_clientes:cliente_list')
    return render(request, 'bonanza_clientes/cliente_form.html', {'form': form})


@role_required('admin', 'vendedor')
def cliente_update(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)
    form = ClienteForm(request.POST or None, instance=cliente)
    if form.is_valid():
        form.save()
        messages.success(request, "Cliente actualizado correctamente.")
        return redirect('bonanza_clientes:cliente_list')
    return render(request, 'bonanza_clientes/cliente_form.html', {'form': form})


@role_required('admin')
def cliente_delete(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)
    if request.method == 'POST':
        try:
            cliente.delete()
            messages.success(request, "Cliente eliminado correctamente.")
        except ProtectedError:
            messages.error(request, "No se puede eliminar este cliente porque tiene ventas o cuotas asociadas.")
        return redirect('bonanza_clientes:cliente_list')
    return render(request, 'bonanza_clientes/cliente_confirm_delete.html', {'cliente': cliente})
