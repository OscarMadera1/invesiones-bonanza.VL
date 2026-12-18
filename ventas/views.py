import json
from collections import OrderedDict
from decimal import Decimal

import sweetify
from django.contrib import messages
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Sum
from django.db.models.functions import TruncDate
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import DeleteView, DetailView, ListView, TemplateView

from cobros.models import Cuota
from cobros.services import generar_plan_cuotas
from inventario.models import InventarioBodega, MovimientoInventario, Municipio, Producto
from usuarios.permissions import RoleRequiredMixin, get_empleado_vinculado, get_user_role, role_required
from zonas.models import Zona
from .forms import FiltroMapaVentasForm, VentaForm
from .models import Venta, VentaDetalle


def _extraer_detalles_post(post_data, field_suffix=''):
    """
    Parsea y consolida líneas de productos desde POST usando Decimal y
    calculando el precio unitario y subtotal de forma autoritativa en servidor.
    """
    productos = post_data.getlist(f'producto{field_suffix}')
    cantidades = post_data.getlist(f'cantidad{field_suffix}')

    agrupados = OrderedDict()
    for i in range(min(len(productos), len(cantidades))):
        try:
            producto = Producto.objects.get(pk=productos[i])
            cantidad = int(cantidades[i])
            if cantidad <= 0:
                continue
        except (Producto.DoesNotExist, ValueError, TypeError):
            continue

        if producto.id in agrupados:
            agrupados[producto.id]['cantidad'] += cantidad
        else:
            agrupados[producto.id] = {
                'producto': producto,
                'cantidad': cantidad,
                'precio': producto.precio_venta,
            }

    detalles = []
    for item in agrupados.values():
        subtotal = item['precio'] * Decimal(item['cantidad'])
        detalles.append({
            'producto': item['producto'],
            'cantidad': item['cantidad'],
            'precio': item['precio'],
            'subtotal': subtotal,
        })
    return detalles


@role_required('admin', 'vendedor')
def stock_disponible(request):
    producto_id = request.GET.get('producto_id')
    bodega_id = request.GET.get('bodega_id')

    if not producto_id or not bodega_id:
        return JsonResponse({'success': False, 'error': 'Datos incompletos'})

    try:
        inventario = InventarioBodega.objects.get(producto_id=producto_id, bodega_id=bodega_id)
        return JsonResponse({'success': True, 'stock': inventario.cantidad})
    except InventarioBodega.DoesNotExist:
        return JsonResponse({'success': True, 'stock': 0})


@role_required('admin', 'vendedor')
def cliente_estado_cartera(request):
    cliente_id = request.GET.get('cliente_id')
    if not cliente_id:
        return JsonResponse({'success': False, 'error': 'Cliente requerido'})

    hoy = timezone.localdate()
    cuotas = list(
        Cuota.objects.filter(cliente_id=cliente_id, pagado=False).prefetch_related('pagos')
    )
    saldo_pendiente = sum((c.saldo_pendiente for c in cuotas), Decimal('0.00'))
    cuotas_vencidas = sum(1 for c in cuotas if c.fecha_vencimiento < hoy)
    saldo_vencido = sum((c.saldo_pendiente for c in cuotas if c.fecha_vencimiento < hoy), Decimal('0.00'))

    return JsonResponse({
        'success': True,
        'en_mora': cuotas_vencidas > 0,
        'cuotas_pendientes': len(cuotas),
        'cuotas_vencidas': cuotas_vencidas,
        'saldo_pendiente': float(saldo_pendiente),
        'saldo_vencido': float(saldo_vencido),
        'detalle_url': reverse('bonanza_clientes:cliente_detail', args=[cliente_id]),
    })


class MapaVentasView(RoleRequiredMixin, TemplateView):
    allowed_roles = ('admin', 'vendedor')
    template_name = 'bonanza_ventas/mapa_ventas.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        form = FiltroMapaVentasForm(self.request.GET or None)
        ventas = Venta.objects.select_related('cliente', 'vendedor', 'municipio', 'zona').filter(
            latitud__isnull=False,
            longitud__isnull=False,
        )
        if get_user_role(self.request.user) == 'vendedor':
            empleado = get_empleado_vinculado(self.request.user)
            ventas = ventas.filter(vendedor=empleado)

        if form.is_valid():
            fecha_inicio = form.cleaned_data.get('fecha_inicio')
            fecha_fin = form.cleaned_data.get('fecha_fin')
            vendedor = form.cleaned_data.get('vendedor')
            municipio = form.cleaned_data.get('municipio')
            zona = form.cleaned_data.get('zona')

            if fecha_inicio:
                ventas = ventas.filter(fecha_venta__date__gte=fecha_inicio)
            if fecha_fin:
                ventas = ventas.filter(fecha_venta__date__lte=fecha_fin)
            if vendedor and get_user_role(self.request.user) == 'admin':
                ventas = ventas.filter(vendedor=vendedor)
            if municipio:
                try:
                    municipio_obj = Municipio.objects.get(id=municipio)
                    ventas = ventas.filter(municipio=municipio_obj)
                except (Municipio.DoesNotExist, ValueError):
                    pass
            if zona:
                try:
                    zona_obj = Zona.objects.get(id=zona)
                    ventas = ventas.filter(zona=zona_obj)
                except (Zona.DoesNotExist, ValueError):
                    pass

        total_ventas = ventas.count()
        suma_total = ventas.aggregate(total=Sum('total'))['total'] or Decimal('0')

        ventas_por_vendedor = list(
            ventas.values('vendedor__nombre')
            .annotate(total=Sum('total'))
            .order_by('-total')
        )
        labels_vendedor = [v['vendedor__nombre'] for v in ventas_por_vendedor]
        data_vendedor = [float(v['total'] or 0) for v in ventas_por_vendedor]

        ventas_por_fecha = list(
            ventas.annotate(fecha_dia=TruncDate('fecha_venta'))
            .values('fecha_dia')
            .annotate(total=Sum('total'))
            .order_by('fecha_dia')
        )
        labels_fecha = [v['fecha_dia'].strftime('%Y-%m-%d') for v in ventas_por_fecha if v['fecha_dia']]
        data_fecha = [float(v['total'] or 0) for v in ventas_por_fecha if v['fecha_dia']]

        ventas_serializadas = [
            {
                'id': v.id,
                'latitud': float(v.latitud),
                'longitud': float(v.longitud),
                'cliente': str(v.cliente),
                'vendedor': str(v.vendedor),
                'total': float(v.total or 0),
            }
            for v in ventas
            if v.latitud is not None and v.longitud is not None
        ]

        context.update({
            'form': form,
            'ventas': ventas,
            'total_ventas': total_ventas,
            'suma_total': suma_total,
            'ventas_por_vendedor': ventas_por_vendedor,
            'ventas_por_fecha': ventas_por_fecha,
            'labels_vendedor': json.dumps(labels_vendedor, cls=DjangoJSONEncoder),
            'data_vendedor': json.dumps(data_vendedor, cls=DjangoJSONEncoder),
            'labels_fecha': json.dumps(labels_fecha, cls=DjangoJSONEncoder),
            'data_fecha': json.dumps(data_fecha, cls=DjangoJSONEncoder),
            'ventas_json': json.dumps(ventas_serializadas, cls=DjangoJSONEncoder),
        })
        return context


class VentaListView(RoleRequiredMixin, ListView):
    allowed_roles = ('admin', 'vendedor')
    model = Venta
    template_name = 'bonanza_ventas/venta_list.html'
    context_object_name = 'ventas'

    def get_queryset(self):
        qs = Venta.objects.select_related('cliente', 'vendedor').prefetch_related('cuotas__pagos').order_by('-fecha_venta')
        if get_user_role(self.request.user) == 'vendedor':
            empleado = get_empleado_vinculado(self.request.user)
            qs = qs.filter(vendedor=empleado)
        return qs


class VentaCreateView(RoleRequiredMixin, View):
    allowed_roles = ('admin', 'vendedor')
    template_name = 'bonanza_ventas/venta_form.html'
    success_url = reverse_lazy('ventas:venta_list')

    def get(self, request, *args, **kwargs):
        initial = {}
        if get_user_role(request.user) == 'vendedor':
            empleado = get_empleado_vinculado(request.user)
            if empleado:
                initial['vendedor'] = empleado.pk
        form = VentaForm(initial=initial)
        productos = Producto.objects.all()
        zonas = Zona.objects.select_related('bodega').all()
        return render(request, self.template_name, {
            'form': form,
            'productos': productos,
            'zonas': zonas,
        })

    def post(self, request, *args, **kwargs):
        post_data = request.POST.copy()
        if get_user_role(request.user) == 'vendedor':
            empleado = get_empleado_vinculado(request.user)
            if empleado:
                post_data['vendedor'] = str(empleado.pk)

        form = VentaForm(post_data)
        productos = Producto.objects.all()
        zonas = Zona.objects.select_related('bodega').all()
        detalles = _extraer_detalles_post(post_data, field_suffix='[]')

        if form.is_valid() and detalles:
            zona = form.cleaned_data['zona']
            bodega = getattr(zona, 'bodega', None)
            if not bodega:
                sweetify.error(request, title="Error", text="La zona seleccionada no tiene una bodega asignada.")
                return render(request, self.template_name, {
                    'form': form,
                    'productos': productos,
                    'zonas': zonas,
                })

            total_bruto = sum((d['subtotal'] for d in detalles), Decimal('0.00'))
            descuento = form.cleaned_data.get('descuento') or Decimal('0.00')
            total_final = (total_bruto * (Decimal('1') - (descuento / Decimal('100')))).quantize(Decimal('0.01'))

            tipo_venta = form.cleaned_data.get('tipo_venta', 'contado')
            cuota_inicial = form.cleaned_data.get('cuota_inicial') or Decimal('0.00')
            if tipo_venta == 'credito' and cuota_inicial > total_final:
                form.add_error('cuota_inicial', f"La cuota inicial (${cuota_inicial:.2f}) no puede superar el total (${total_final:.2f}).")
                return render(request, self.template_name, {
                    'form': form,
                    'productos': productos,
                    'zonas': zonas,
                })

            errores_stock = []
            cuotas_creadas = []

            with transaction.atomic():
                inventarios_bloqueados = {}
                for d in detalles:
                    producto = d['producto']
                    cantidad = d['cantidad']

                    inventario = (
                        InventarioBodega.objects.select_for_update()
                        .filter(bodega=bodega, producto=producto)
                        .first()
                    )
                    if not inventario:
                        errores_stock.append(f"El producto '{producto.nombre}' no está en el inventario de la bodega.")
                    elif cantidad > inventario.cantidad:
                        errores_stock.append(
                            f"Stock insuficiente para '{producto.nombre}'. Disponible: {inventario.cantidad}, solicitado: {cantidad}."
                        )
                    else:
                        inventarios_bloqueados[producto.id] = inventario

                if not errores_stock:
                    venta = form.save(commit=False)
                    venta.total = total_final
                    if tipo_venta == 'contado':
                        venta.cuota_inicial = Decimal('0.00')
                        venta.numero_cuotas = 1
                    venta.save()

                    for d in detalles:
                        producto = d['producto']
                        cantidad = d['cantidad']

                        VentaDetalle.objects.create(
                            venta=venta,
                            producto=producto,
                            cantidad=cantidad,
                            precio_unitario=d['precio'],
                            subtotal=d['subtotal'],
                        )

                        inventario = inventarios_bloqueados[producto.id]
                        stock_anterior = inventario.cantidad
                        inventario.cantidad -= cantidad
                        inventario.save()

                        MovimientoInventario.objects.create(
                            bodega=bodega,
                            producto=producto,
                            tipo='salida_venta',
                            cantidad=cantidad,
                            stock_anterior=stock_anterior,
                            stock_nuevo=inventario.cantidad,
                            usuario=request.user,
                            venta=venta,
                            observacion=f'Salida por Venta #{venta.id}',
                        )

                    cuotas_creadas = generar_plan_cuotas(venta, regenerar=False)

                    # Guardar coordenadas en el cliente si aún no tenía ubicación fija
                    if (
                        venta.latitud is not None
                        and venta.longitud is not None
                        and (venta.cliente.latitud is None or venta.cliente.longitud is None)
                    ):
                        venta.cliente.latitud = venta.latitud
                        venta.cliente.longitud = venta.longitud
                        venta.cliente.save(update_fields=['latitud', 'longitud'])

            if errores_stock:
                sweetify.error(
                    request,
                    title="Stock insuficiente",
                    text="\n".join(errores_stock),
                    timer=6000,
                )
                return render(request, self.template_name, {
                    'form': form,
                    'productos': productos,
                    'zonas': zonas,
                })

            if cuotas_creadas:
                texto_exito = f"Venta registrada, inventario actualizado y plan de {len(cuotas_creadas)} cuotas generado."
            else:
                texto_exito = "La venta se registró y el inventario se actualizó."

            sweetify.success(request, title="¡Venta exitosa!", text=texto_exito, timer=4000)
            messages.success(request, texto_exito)
            return redirect(self.success_url)

        if not detalles:
            messages.error(request, "Debe agregar al menos un producto válido a la venta.")
        sweetify.error(
            request,
            title="Error en el formulario",
            text="Por favor revisa los campos.",
            timer=3000,
        )
        return render(request, self.template_name, {
            'form': form,
            'productos': productos,
            'zonas': zonas,
        })


class VentaUpdateView(RoleRequiredMixin, View):
    allowed_roles = ('admin', 'vendedor')
    template_name = 'bonanza_ventas/venta_edit.html'
    success_url = reverse_lazy('ventas:venta_list')

    def _get_venta_permitida(self, request, pk):
        qs = Venta.objects.select_related('zona__bodega')
        if get_user_role(request.user) == 'vendedor':
            empleado = get_empleado_vinculado(request.user)
            qs = qs.filter(vendedor=empleado)
        return get_object_or_404(qs, pk=pk)

    def get(self, request, pk, *args, **kwargs):
        venta = self._get_venta_permitida(request, pk)
        form = VentaForm(instance=venta)
        productos = Producto.objects.all()
        detalles_qs = VentaDetalle.objects.filter(venta=venta).select_related('producto')

        detalles = [
            {
                'producto_id': d.producto.id,
                'cantidad': d.cantidad,
                'precio': format(d.precio_unitario, '.2f'),
                'subtotal': format(d.subtotal, '.2f'),
            }
            for d in detalles_qs
        ]
        return render(request, self.template_name, {
            'form': form,
            'productos': productos,
            'detalles': detalles,
            'venta': venta,
        })

    def post(self, request, pk, *args, **kwargs):
        venta = self._get_venta_permitida(request, pk)
        if venta.tiene_pagos_registrados:
            messages.error(
                request,
                f"No se puede editar la Venta #{venta.id} porque ya tiene pagos registrados en sus cuotas.",
            )
            return redirect('ventas:venta_detalle', pk=venta.pk)

        post_data = request.POST.copy()
        if get_user_role(request.user) == 'vendedor':
            empleado = get_empleado_vinculado(request.user)
            if empleado:
                post_data['vendedor'] = str(empleado.pk)

        bodega_anterior = getattr(venta.zona, 'bodega', None)
        detalles_anteriores = list(VentaDetalle.objects.filter(venta=venta).select_related('producto'))

        form = VentaForm(post_data, instance=venta)
        productos = Producto.objects.all()
        detalles = _extraer_detalles_post(post_data, field_suffix='')

        if form.is_valid() and detalles:
            bodega_nueva = getattr(form.cleaned_data['zona'], 'bodega', None)
            if not bodega_nueva:
                sweetify.error(request, title="Error", text="La zona seleccionada no tiene una bodega asignada.")
                return render(request, self.template_name, {
                    'form': form,
                    'productos': productos,
                    'venta': venta,
                    'detalles': self._serializar_detalles_contexto(detalles),
                })

            total_bruto = sum((d['subtotal'] for d in detalles), Decimal('0.00'))
            descuento = form.cleaned_data.get('descuento') or Decimal('0.00')
            total_final = (total_bruto * (Decimal('1') - (descuento / Decimal('100')))).quantize(Decimal('0.01'))

            tipo_venta = form.cleaned_data.get('tipo_venta', 'contado')
            cuota_inicial = form.cleaned_data.get('cuota_inicial') or Decimal('0.00')
            if tipo_venta == 'credito' and cuota_inicial > total_final:
                form.add_error('cuota_inicial', f"La cuota inicial (${cuota_inicial:.2f}) no puede superar el total (${total_final:.2f}).")
                return render(request, self.template_name, {
                    'form': form,
                    'productos': productos,
                    'venta': venta,
                    'detalles': self._serializar_detalles_contexto(detalles),
                })

            errores_stock = []
            with transaction.atomic():
                if bodega_anterior:
                    for d_ant in detalles_anteriores:
                        inv_ant = (
                            InventarioBodega.objects.select_for_update()
                            .filter(bodega=bodega_anterior, producto=d_ant.producto)
                            .first()
                        )
                        if inv_ant:
                            stock_ant = inv_ant.cantidad
                            inv_ant.cantidad += d_ant.cantidad
                            inv_ant.save()
                            MovimientoInventario.objects.create(
                                bodega=bodega_anterior,
                                producto=d_ant.producto,
                                tipo='devolucion_venta',
                                cantidad=d_ant.cantidad,
                                stock_anterior=stock_ant,
                                stock_nuevo=inv_ant.cantidad,
                                usuario=request.user,
                                venta=venta,
                                observacion=f'Reversión por edición de Venta #{venta.id}',
                            )

                inventarios_nuevos = {}
                for d in detalles:
                    producto = d['producto']
                    cantidad = d['cantidad']
                    inv = (
                        InventarioBodega.objects.select_for_update()
                        .filter(bodega=bodega_nueva, producto=producto)
                        .first()
                    )
                    if not inv:
                        errores_stock.append(f"El producto '{producto.nombre}' no está en el inventario de la bodega.")
                    elif cantidad > inv.cantidad:
                        errores_stock.append(
                            f"Stock insuficiente para '{producto.nombre}'. Disponible: {inv.cantidad}, solicitado: {cantidad}."
                        )
                    else:
                        inventarios_nuevos[producto.id] = inv

                if errores_stock:
                    transaction.set_rollback(True)
                else:
                    venta = form.save(commit=False)
                    venta.total = total_final
                    if tipo_venta == 'contado':
                        venta.cuota_inicial = Decimal('0.00')
                        venta.numero_cuotas = 1
                    venta.save()

                    VentaDetalle.objects.filter(venta=venta).delete()
                    for d in detalles:
                        VentaDetalle.objects.create(
                            venta=venta,
                            producto=d['producto'],
                            cantidad=d['cantidad'],
                            precio_unitario=d['precio'],
                            subtotal=d['subtotal'],
                        )
                        inv = inventarios_nuevos[d['producto'].id]
                        stock_ant = inv.cantidad
                        inv.cantidad -= d['cantidad']
                        inv.save()
                        MovimientoInventario.objects.create(
                            bodega=bodega_nueva,
                            producto=d['producto'],
                            tipo='salida_venta',
                            cantidad=d['cantidad'],
                            stock_anterior=stock_ant,
                            stock_nuevo=inv.cantidad,
                            usuario=request.user,
                            venta=venta,
                            observacion=f'Salida actualizada por Venta #{venta.id}',
                        )

                    generar_plan_cuotas(venta, regenerar=True)

            if errores_stock:
                sweetify.error(
                    request,
                    title="Stock insuficiente",
                    text="\n".join(errores_stock),
                    timer=6000,
                )
                return render(request, self.template_name, {
                    'form': form,
                    'productos': productos,
                    'venta': venta,
                    'detalles': self._serializar_detalles_contexto(detalles),
                })

            sweetify.success(
                request,
                title="¡Venta actualizada!",
                text="La venta, el inventario y el plan de cuotas fueron actualizados correctamente.",
                timer=3000,
            )
            return redirect(self.success_url)

        sweetify.error(
            request,
            title="Error en el formulario",
            text="Por favor revisa los campos e intenta de nuevo.",
            timer=3000,
        )
        return render(request, self.template_name, {
            'form': form,
            'productos': productos,
            'venta': venta,
            'detalles': self._serializar_detalles_contexto(detalles),
        })

    @staticmethod
    def _serializar_detalles_contexto(detalles):
        return [
            {
                'producto_id': d['producto'].id,
                'cantidad': d['cantidad'],
                'precio': format(d['precio'], '.2f'),
                'subtotal': format(d['subtotal'], '.2f'),
            }
            for d in detalles
        ]


class VentaDeleteView(RoleRequiredMixin, DeleteView):
    allowed_roles = ('admin',)
    model = Venta
    template_name = 'bonanza_ventas/venta_confirm_delete.html'
    success_url = reverse_lazy('ventas:venta_list')

    def form_valid(self, form):
        venta = self.object
        venta_id = venta.id
        if venta.tiene_pagos_registrados:
            messages.error(
                self.request,
                f"No se puede eliminar la Venta #{venta_id} porque ya tiene pagos registrados en sus cuotas.",
            )
            return redirect(self.success_url)

        with transaction.atomic():
            bodega = getattr(venta.zona, 'bodega', None)
            detalles = list(VentaDetalle.objects.filter(venta=venta).select_related('producto'))

            # Solo restaurar stock si la venta no estaba ya cancelada (evitar doble reposición)
            if bodega and venta.estado != 'cancelada':
                for d in detalles:
                    inv = (
                        InventarioBodega.objects.select_for_update()
                        .filter(bodega=bodega, producto=d.producto)
                        .first()
                    )
                    if inv:
                        stock_ant = inv.cantidad
                        inv.cantidad += d.cantidad
                        inv.save()
                        MovimientoInventario.objects.create(
                            bodega=bodega,
                            producto=d.producto,
                            tipo='devolucion_venta',
                            cantidad=d.cantidad,
                            stock_anterior=stock_ant,
                            stock_nuevo=inv.cantidad,
                            usuario=self.request.user,
                            observacion=f'Devolución por eliminación de Venta #{venta_id}',
                        )

            venta.cuotas.all().delete()
            VentaDetalle.objects.filter(venta=venta).delete()
            response = super().form_valid(form)

        messages.success(self.request, f"Venta #{venta_id} eliminada correctamente.")
        return response


class VentaCancelarView(RoleRequiredMixin, View):
    """Cancelación / devolución formal de venta: reingresa stock, anula cuotas sin pagos y guarda auditoría."""
    allowed_roles = ('admin',)
    template_name = 'bonanza_ventas/venta_confirm_cancel.html'

    def get(self, request, pk, *args, **kwargs):
        venta = get_object_or_404(
            Venta.objects.select_related('cliente', 'vendedor', 'zona__bodega').prefetch_related('detalles__producto', 'cuotas__pagos'),
            pk=pk,
        )
        if venta.estado == 'cancelada':
            messages.info(request, f"La Venta #{venta.id} ya se encuentra cancelada.")
            return redirect('ventas:venta_detalle', pk=venta.pk)
        cuotas_anulables = venta.cuotas.filter(pagado=False, pagos__isnull=True).count()
        return render(request, self.template_name, {
            'venta': venta,
            'cuotas_anulables': cuotas_anulables,
        })

    def post(self, request, pk, *args, **kwargs):
        venta = get_object_or_404(
            Venta.objects.select_related('zona__bodega').prefetch_related('detalles__producto'),
            pk=pk,
        )
        if venta.estado == 'cancelada':
            messages.info(request, f"La Venta #{venta.id} ya estaba cancelada.")
            return redirect('ventas:venta_detalle', pk=venta.pk)

        motivo = (request.POST.get('motivo_cancelacion') or '').strip()
        if not motivo:
            messages.error(request, "Debe indicar el motivo de la cancelación o devolución.")
            cuotas_anulables = venta.cuotas.filter(pagado=False, pagos__isnull=True).count()
            return render(request, self.template_name, {
                'venta': venta,
                'cuotas_anulables': cuotas_anulables,
            })

        with transaction.atomic():
            bodega = getattr(venta.zona, 'bodega', None)
            if bodega:
                for d in venta.detalles.all():
                    inv = (
                        InventarioBodega.objects.select_for_update()
                        .filter(bodega=bodega, producto=d.producto)
                        .first()
                    )
                    if inv:
                        stock_ant = inv.cantidad
                        inv.cantidad += d.cantidad
                        inv.save(update_fields=['cantidad'])
                    else:
                        stock_ant = 0
                        inv = InventarioBodega.objects.create(
                            bodega=bodega,
                            producto=d.producto,
                            cantidad=d.cantidad,
                            cantidad_minima=1,
                        )
                    MovimientoInventario.objects.create(
                        bodega=bodega,
                        producto=d.producto,
                        tipo='devolucion_venta',
                        cantidad=d.cantidad,
                        stock_anterior=stock_ant,
                        stock_nuevo=inv.cantidad,
                        usuario=request.user,
                        venta=venta,
                        observacion=f'Devolución / Cancelación Venta #{venta.id}: {motivo[:120]}',
                    )

            cuotas_eliminadas, _ = venta.cuotas.filter(pagado=False, pagos__isnull=True).delete()
            venta.estado = 'cancelada'
            venta.motivo_cancelacion = motivo[:255]
            venta.fecha_cancelacion = timezone.now()
            venta.save(update_fields=['estado', 'motivo_cancelacion', 'fecha_cancelacion'])

        messages.success(
            request,
            f"Venta #{venta.id} cancelada: mercancía reingresada a inventario y {cuotas_eliminadas} cuota(s) pendiente(s) anulada(s).",
        )
        return redirect('ventas:venta_detalle', pk=venta.pk)


class VentaDetailView(RoleRequiredMixin, DetailView):
    allowed_roles = ('admin', 'vendedor')
    model = Venta
    template_name = 'bonanza_ventas/venta_detail.html'
    context_object_name = 'venta'

    def get_queryset(self):
        qs = Venta.objects.select_related('cliente', 'vendedor', 'municipio', 'zona').prefetch_related(
            'detalles__producto',
            'cuotas__pagos',
        )
        if get_user_role(self.request.user) == 'vendedor':
            empleado = get_empleado_vinculado(self.request.user)
            qs = qs.filter(vendedor=empleado)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['cuotas'] = self.object.cuotas.prefetch_related('pagos').order_by('numero_cuota')
        return context
