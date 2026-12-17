import csv
import json
from collections import OrderedDict
from datetime import date
from decimal import Decimal

from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Count, Sum
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from cobros.models import Cuota, Pago
from empleados.models import Empleado
from inventario.models import InventarioBodega
from usuarios.permissions import role_required
from ventas.models import Venta


def _parse_rango_fechas(request):
    hoy = timezone.localdate()
    inicio_default = hoy.replace(day=1)

    try:
        fecha_inicio = date.fromisoformat(request.GET.get('fecha_inicio', ''))
    except ValueError:
        fecha_inicio = inicio_default

    try:
        fecha_fin = date.fromisoformat(request.GET.get('fecha_fin', ''))
    except ValueError:
        fecha_fin = hoy

    if fecha_inicio > fecha_fin:
        fecha_inicio, fecha_fin = fecha_fin, fecha_inicio

    return fecha_inicio, fecha_fin


def _bucket_edad_mora(dias_mora):
    if dias_mora <= 0:
        return 'al_dia', 'Al día (no vencida)'
    if dias_mora <= 15:
        return '1_15', '1 a 15 días de mora'
    if dias_mora <= 30:
        return '16_30', '16 a 30 días de mora'
    if dias_mora <= 60:
        return '31_60', '31 a 60 días de mora'
    return 'mas_60', 'Más de 60 días de mora'


def _calcular_cartera_por_edades():
    hoy = timezone.localdate()
    buckets = OrderedDict([
        ('al_dia', {'label': 'Al día (no vencida)', 'cuotas': 0, 'monto': Decimal('0.00')}),
        ('1_15', {'label': '1 a 15 días de mora', 'cuotas': 0, 'monto': Decimal('0.00')}),
        ('16_30', {'label': '16 a 30 días de mora', 'cuotas': 0, 'monto': Decimal('0.00')}),
        ('31_60', {'label': '31 a 60 días de mora', 'cuotas': 0, 'monto': Decimal('0.00')}),
        ('mas_60', {'label': 'Más de 60 días de mora', 'cuotas': 0, 'monto': Decimal('0.00')}),
    ])

    cuotas_pendientes = (
        Cuota.objects.filter(pagado=False)
        .select_related('cliente', 'cliente__zona', 'venta')
        .prefetch_related('pagos')
        .order_by('fecha_vencimiento')
    )
    detalle_cuotas = []

    for c in cuotas_pendientes:
        saldo = c.saldo_pendiente
        dias_mora = max(0, (hoy - c.fecha_vencimiento).days)
        key, label = _bucket_edad_mora(dias_mora)
        buckets[key]['cuotas'] += 1
        buckets[key]['monto'] += saldo
        detalle_cuotas.append({
            'cuota': c,
            'saldo': saldo,
            'dias_mora': dias_mora,
            'rango': label,
        })

    return buckets, detalle_cuotas


def _calcular_comisiones(fecha_inicio, fecha_fin):
    ventas_qs = Venta.objects.exclude(estado='cancelada').filter(
        fecha_venta__date__gte=fecha_inicio,
        fecha_venta__date__lte=fecha_fin,
    )
    ventas_por_vendedor = {
        row['vendedor_id']: row
        for row in ventas_qs.values('vendedor_id').annotate(
            cantidad=Count('id'),
            monto=Sum('total'),
        )
    }

    pagos_qs = Pago.objects.filter(
        fecha_pago__date__gte=fecha_inicio,
        fecha_pago__date__lte=fecha_fin,
    )
    pagos_por_cobrador = {
        row['cobrador_id']: row
        for row in pagos_qs.values('cobrador_id').annotate(
            cantidad=Count('id'),
            monto=Sum('monto_pagado'),
        )
    }

    comisiones_vendedores = []
    for emp in Empleado.objects.filter(tipo='vendedor').order_by('nombre', 'apellido'):
        info = ventas_por_vendedor.get(emp.id, {'cantidad': 0, 'monto': Decimal('0.00')})
        base = info['monto'] or Decimal('0.00')
        comision = (base * (emp.porcentaje_comision / Decimal('100'))).quantize(Decimal('0.01'))
        comisiones_vendedores.append({
            'empleado': emp,
            'cantidad': info['cantidad'],
            'base': base,
            'porcentaje': emp.porcentaje_comision,
            'comision': comision,
        })

    comisiones_cobradores = []
    for emp in Empleado.objects.filter(tipo='cobrador').order_by('nombre', 'apellido'):
        info = pagos_por_cobrador.get(emp.id, {'cantidad': 0, 'monto': Decimal('0.00')})
        base = info['monto'] or Decimal('0.00')
        comision = (base * (emp.porcentaje_comision / Decimal('100'))).quantize(Decimal('0.01'))
        comisiones_cobradores.append({
            'empleado': emp,
            'cantidad': info['cantidad'],
            'base': base,
            'porcentaje': emp.porcentaje_comision,
            'comision': comision,
        })

    return comisiones_vendedores, comisiones_cobradores


def _crear_respuesta_csv(nombre_archivo):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'
    # BOM UTF-8 para que Microsoft Excel abra tildes y ñ correctamente
    response.write('\ufeff')
    return response


@role_required('admin')
def reportes_panel(request):
    fecha_inicio, fecha_fin = _parse_rango_fechas(request)

    ventas_periodo = list(
        Venta.objects.exclude(estado='cancelada')
        .filter(fecha_venta__date__gte=fecha_inicio, fecha_venta__date__lte=fecha_fin)
        .select_related('cliente', 'vendedor')
        .prefetch_related('detalles__producto')
    )

    total_vendido = sum((v.total_seguro for v in ventas_periodo), Decimal('0.00'))
    costo_mercancia = sum((v.costo_total_productos for v in ventas_periodo), Decimal('0.00'))
    utilidad_bruta = total_vendido - costo_mercancia
    margen_pct = ((utilidad_bruta / total_vendido) * Decimal('100')).quantize(Decimal('0.01')) if total_vendido > 0 else Decimal('0.00')
    total_descuentos = sum((v.valor_descuento for v in ventas_periodo), Decimal('0.00'))

    total_recaudado = (
        Pago.objects.filter(fecha_pago__date__gte=fecha_inicio, fecha_pago__date__lte=fecha_fin)
        .aggregate(t=Sum('monto_pagado'))['t']
        or Decimal('0.00')
    )

    cartera_edades, _ = _calcular_cartera_por_edades()
    comisiones_vendedores, comisiones_cobradores = _calcular_comisiones(fecha_inicio, fecha_fin)
    total_comisiones = sum((c['comision'] for c in comisiones_vendedores), Decimal('0.00')) + sum(
        (c['comision'] for c in comisiones_cobradores), Decimal('0.00')
    )

    edades_labels = [b['label'] for b in cartera_edades.values()]
    edades_valores = [float(b['monto']) for b in cartera_edades.values()]

    return render(request, 'reportes/panel_reportes.html', {
        'fecha_inicio': fecha_inicio.isoformat(),
        'fecha_fin': fecha_fin.isoformat(),
        'cantidad_ventas': len(ventas_periodo),
        'total_vendido': total_vendido,
        'costo_mercancia': costo_mercancia,
        'utilidad_bruta': utilidad_bruta,
        'margen_pct': margen_pct,
        'total_descuentos': total_descuentos,
        'total_recaudado': total_recaudado,
        'total_comisiones': total_comisiones,
        'cartera_edades': cartera_edades.values(),
        'comisiones_vendedores': comisiones_vendedores,
        'comisiones_cobradores': comisiones_cobradores,
        'edades_labels_json': json.dumps(edades_labels, cls=DjangoJSONEncoder),
        'edades_valores_json': json.dumps(edades_valores, cls=DjangoJSONEncoder),
    })


@role_required('admin')
def exportar_ventas_csv(request):
    fecha_inicio, fecha_fin = _parse_rango_fechas(request)
    response = _crear_respuesta_csv(f'ventas_{fecha_inicio}_{fecha_fin}.csv')
    writer = csv.writer(response, delimiter=';')

    writer.writerow([
        'ID Venta', 'Fecha', 'Cliente', 'Vendedor', 'Tipo', 'Estado',
        'Subtotal', 'Descuento (%)', 'Descuento ($)', 'Total Venta',
        'Costo Mercancía', 'Utilidad Bruta', 'Total Abonado', 'Saldo Pendiente',
    ])

    ventas = (
        Venta.objects.filter(fecha_venta__date__gte=fecha_inicio, fecha_venta__date__lte=fecha_fin)
        .select_related('cliente', 'vendedor')
        .prefetch_related('detalles__producto', 'cuotas__pagos')
        .order_by('-fecha_venta')
    )
    for v in ventas:
        writer.writerow([
            v.id,
            v.fecha_venta.strftime('%Y-%m-%d %H:%M'),
            str(v.cliente),
            str(v.vendedor),
            v.get_tipo_venta_display(),
            v.get_estado_display(),
            f'{v.subtotal_productos:.2f}',
            f'{v.descuento:.2f}',
            f'{v.valor_descuento:.2f}',
            f'{v.total_seguro:.2f}',
            f'{v.costo_total_productos:.2f}',
            f'{v.utilidad_estimada:.2f}',
            f'{v.total_abonado:.2f}',
            f'{v.saldo_pendiente:.2f}',
        ])
    return response


@role_required('admin')
def exportar_cartera_csv(request):
    hoy = timezone.localdate()
    response = _crear_respuesta_csv(f'cartera_edades_{hoy}.csv')
    writer = csv.writer(response, delimiter=';')

    writer.writerow([
        'ID Cuota', 'Venta', 'N° Cuota', 'Cliente', 'Teléfono', 'Zona',
        'Vencimiento', 'Días de Mora', 'Rango', 'Monto Cuota', 'Pagado', 'Saldo Pendiente',
    ])

    _, detalle_cuotas = _calcular_cartera_por_edades()
    for item in detalle_cuotas:
        c = item['cuota']
        writer.writerow([
            c.id,
            f'#{c.venta_id}' if c.venta_id else 'Manual',
            c.numero_cuota,
            str(c.cliente),
            c.cliente.telefono,
            str(c.cliente.zona) if c.cliente.zona else '-',
            c.fecha_vencimiento.strftime('%Y-%m-%d'),
            item['dias_mora'],
            item['rango'],
            f'{c.monto:.2f}',
            f'{c.total_pagado:.2f}',
            f'{item["saldo"]:.2f}',
        ])
    return response


@role_required('admin')
def exportar_comisiones_csv(request):
    fecha_inicio, fecha_fin = _parse_rango_fechas(request)
    response = _crear_respuesta_csv(f'comisiones_{fecha_inicio}_{fecha_fin}.csv')
    writer = csv.writer(response, delimiter=';')

    writer.writerow(['Rol', 'Identificación', 'Empleado', 'Operaciones', 'Monto Base', 'Comisión (%)', 'Total Comisión'])
    vendedores, cobradores = _calcular_comisiones(fecha_inicio, fecha_fin)
    for grupo in (vendedores, cobradores):
        for item in grupo:
            emp = item['empleado']
            writer.writerow([
                emp.get_tipo_display(),
                emp.identificacion,
                f'{emp.nombre} {emp.apellido}',
                item['cantidad'],
                f'{item["base"]:.2f}',
                f'{item["porcentaje"]:.2f}',
                f'{item["comision"]:.2f}',
            ])
    return response


@role_required('admin')
def exportar_inventario_csv(request):
    hoy = timezone.localdate()
    response = _crear_respuesta_csv(f'inventario_{hoy}.csv')
    writer = csv.writer(response, delimiter=';')

    writer.writerow([
        'Bodega', 'Municipio', 'Producto', 'Categoría', 'Proveedor',
        'Stock Actual', 'Stock Mínimo', 'Estado', 'Costo Unit.', 'Precio Venta',
        'Valorización Costo', 'Valorización Venta',
    ])

    items = InventarioBodega.objects.select_related(
        'bodega', 'bodega__municipio', 'producto', 'producto__categoria', 'producto__proveedor'
    ).order_by('bodega__nombre', 'producto__nombre')

    for inv in items:
        estado = 'STOCK BAJO' if inv.cantidad <= inv.cantidad_minima else 'OK'
        val_costo = inv.producto.precio * inv.cantidad
        val_venta = inv.producto.precio_venta * inv.cantidad
        writer.writerow([
            inv.bodega.nombre,
            inv.bodega.municipio.nombre,
            inv.producto.nombre,
            inv.producto.categoria.nombre,
            inv.producto.proveedor.nombre,
            inv.cantidad,
            inv.cantidad_minima,
            estado,
            f'{inv.producto.precio:.2f}',
            f'{inv.producto.precio_venta:.2f}',
            f'{val_costo:.2f}',
            f'{val_venta:.2f}',
        ])
    return response
