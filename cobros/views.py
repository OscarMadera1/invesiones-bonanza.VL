import json
from datetime import date
from decimal import Decimal
from django.contrib import messages
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Sum
from django.db.models.deletion import ProtectedError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from usuarios.permissions import RoleRequiredMixin, get_empleado_vinculado, get_user_role, role_required
from .forms import CierreCajaForm, CuotaForm, PagoForm, RutaCobroForm, VisitaCobroForm
from .models import CierreCaja, Cuota, Pago, RutaCobro, VisitaCobro
from .routing import construir_paradas_ruta


def _calcular_totales_cierre(cobrador_id, fecha):
    pagos_qs = Pago.objects.filter(cobrador_id=cobrador_id, fecha_pago__date=fecha)
    total_efectivo = pagos_qs.filter(metodo_pago='efectivo').aggregate(t=Sum('monto_pagado'))['t'] or Decimal('0.00')
    total_digital = pagos_qs.exclude(metodo_pago='efectivo').aggregate(t=Sum('monto_pagado'))['t'] or Decimal('0.00')
    total_recaudado = total_efectivo + total_digital
    return {
        'total_efectivo': total_efectivo,
        'total_digital': total_digital,
        'total_recaudado': total_recaudado,
        'cantidad_pagos': pagos_qs.count(),
    }


# --- RutaCobro ---
class RutaCobroListView(RoleRequiredMixin, ListView):
    allowed_roles = ('admin', 'cobrador')
    model = RutaCobro
    template_name = 'bonanza_cobros/ruta_list.html'
    context_object_name = 'rutas'

    def get_queryset(self):
        qs = RutaCobro.objects.select_related('municipio', 'zona', 'cobrador').order_by('-fecha_programada')
        if get_user_role(self.request.user) == 'cobrador':
            empleado = get_empleado_vinculado(self.request.user)
            qs = qs.filter(cobrador=empleado)
        return qs


class RutaCobroDetailView(RoleRequiredMixin, DetailView):
    """Hoja de ruta diaria de cobro: cuotas pendientes, recorrido optimizado, pagos y visitas de la jornada."""
    allowed_roles = ('admin', 'cobrador')
    model = RutaCobro
    template_name = 'bonanza_cobros/ruta_hoja.html'
    context_object_name = 'ruta'

    def get_queryset(self):
        qs = RutaCobro.objects.select_related('municipio', 'zona', 'cobrador')
        if get_user_role(self.request.user) == 'cobrador':
            empleado = get_empleado_vinculado(self.request.user)
            qs = qs.filter(cobrador=empleado)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        ruta = self.object

        cuotas_qs = (
            Cuota.objects.filter(pagado=False)
            .select_related('cliente', 'cliente__zona', 'venta')
            .prefetch_related('pagos')
        )
        if ruta.zona_id:
            cuotas_qs = cuotas_qs.filter(cliente__zona=ruta.zona)
        else:
            cuotas_qs = cuotas_qs.filter(cliente__municipio=ruta.municipio)

        cuotas_pendientes = list(cuotas_qs.order_by('fecha_vencimiento', 'cliente__nombre', 'numero_cuota'))
        total_por_cobrar = sum((c.saldo_pendiente for c in cuotas_pendientes), Decimal('0.00'))
        cuotas_vencidas_count = sum(1 for c in cuotas_pendientes if c.esta_vencida)

        # Fecha de jornada: hoy por defecto, o la fecha seleccionada vía ?fecha=YYYY-MM-DD
        fecha_str = self.request.GET.get('fecha', '')
        try:
            fecha_jornada = date.fromisoformat(fecha_str) if fecha_str else timezone.localdate()
        except ValueError:
            fecha_jornada = timezone.localdate()

        pagos_jornada_qs = (
            Pago.objects.filter(
                cobrador=ruta.cobrador,
                fecha_pago__date=fecha_jornada,
            )
            .select_related('cuota', 'cuota__cliente', 'cuota__venta')
            .order_by('-fecha_pago')
        )
        if ruta.zona_id:
            pagos_jornada_qs = pagos_jornada_qs.filter(cuota__cliente__zona=ruta.zona)

        pagos_jornada = list(pagos_jornada_qs)
        total_recaudado_jornada = sum((p.monto_pagado for p in pagos_jornada), Decimal('0.00'))

        visitas_jornada_qs = (
            VisitaCobro.objects.filter(
                cobrador=ruta.cobrador,
                fecha_visita__date=fecha_jornada,
            )
            .select_related('cliente', 'cuota')
            .order_by('-fecha_visita')
        )
        if ruta.zona_id:
            visitas_jornada_qs = visitas_jornada_qs.filter(cliente__zona=ruta.zona)
        visitas_jornada = list(visitas_jornada_qs)

        # Clientes ya gestionados en esta jornada (por pago o por visita/promesa)
        gestionados_por_cliente = {}
        for pago in pagos_jornada:
            cli = pago.cuota.cliente
            if cli.id not in gestionados_por_cliente:
                gestionados_por_cliente[cli.id] = {
                    'cliente': cli,
                    'tipo': 'pago',
                    'etiqueta': f"Pago registrado (${pago.monto_pagado:.2f})",
                    'monto_pagado': pago.monto_pagado,
                    'hora': pago.fecha_pago,
                }
            else:
                gestionados_por_cliente[cli.id]['monto_pagado'] += pago.monto_pagado
                gestionados_por_cliente[cli.id]['etiqueta'] = (
                    f"Pago registrado (${gestionados_por_cliente[cli.id]['monto_pagado']:.2f})"
                )

        for visita in visitas_jornada:
            cli = visita.cliente
            if cli.id not in gestionados_por_cliente:
                etiqueta = visita.get_resultado_display()
                if visita.fecha_promesa:
                    etiqueta += f" ({visita.fecha_promesa.strftime('%d/%m/%Y')})"
                gestionados_por_cliente[cli.id] = {
                    'cliente': cli,
                    'tipo': 'visita',
                    'etiqueta': etiqueta,
                    'monto_pagado': Decimal('0.00'),
                    'hora': visita.fecha_visita,
                }

        clientes_gestionados_ids = set(gestionados_por_cliente.keys())

        # El recorrido dinámico solo incluye clientes aún pendientes por gestionar en la jornada
        cuotas_por_visitar = [c for c in cuotas_pendientes if c.cliente_id not in clientes_gestionados_ids]
        clientes_pendientes = len({c.cliente_id for c in cuotas_por_visitar})
        clientes_gestionados_count = len(clientes_gestionados_ids)
        total_clientes_jornada = clientes_pendientes + clientes_gestionados_count
        progreso_jornada_pct = (
            round((clientes_gestionados_count / total_clientes_jornada) * 100)
            if total_clientes_jornada > 0
            else 0
        )

        # Punto de inicio opcional desde GPS del cobrador (?origin_lat=...&origin_lon=...)
        punto_inicio = None
        try:
            origin_lat = self.request.GET.get('origin_lat')
            origin_lon = self.request.GET.get('origin_lon')
            if origin_lat and origin_lon:
                lat_val = float(origin_lat)
                lon_val = float(origin_lon)
                if -90 <= lat_val <= 90 and -180 <= lon_val <= 180:
                    punto_inicio = (lat_val, lon_val)
        except (TypeError, ValueError):
            punto_inicio = None

        plan_ruta = construir_paradas_ruta(cuotas_por_visitar, punto_inicio=punto_inicio)

        next_ruta_url = self.request.get_full_path()
        paradas_serializadas = [
            {
                'orden': p['orden'],
                'cliente_id': p['cliente'].id,
                'cliente': str(p['cliente']),
                'direccion': p['cliente'].direccion,
                'telefono': p['cliente'].telefono,
                'lat': p['lat'],
                'lon': p['lon'],
                'saldo_total': float(p['saldo_total']),
                'cantidad_cuotas': len(p['cuotas']),
                'tiene_vencida': p['tiene_vencida'],
                'distancia_tramo_km': p['distancia_tramo_km'],
                'cobrar_url': f"{reverse('bonanza_cobros:pago_create')}?cuota={p['cuota_principal'].id}&next={next_ruta_url}",
                'visita_url': f"{reverse('bonanza_cobros:visita_create')}?ruta={ruta.id}&cliente={p['cliente'].id}&cuota={p['cuota_principal'].id}&next={next_ruta_url}",
                'cliente_url': reverse('bonanza_clientes:cliente_detail', args=[p['cliente'].id]),
            }
            for p in plan_ruta['paradas_ordenadas']
        ]

        gestionados_mapa = []
        for g in gestionados_por_cliente.values():
            coords = g['cliente'].coordenadas_efectivas
            if coords:
                gestionados_mapa.append({
                    'cliente_id': g['cliente'].id,
                    'cliente': str(g['cliente']),
                    'direccion': g['cliente'].direccion,
                    'lat': coords[0],
                    'lon': coords[1],
                    'tipo': g['tipo'],
                    'etiqueta': g['etiqueta'],
                    'cliente_url': reverse('bonanza_clientes:cliente_detail', args=[g['cliente'].id]),
                })

        context.update({
            'fecha_jornada': fecha_jornada,
            'fecha_jornada_iso': fecha_jornada.isoformat(),
            'cuotas_pendientes': cuotas_pendientes,
            'cuotas_por_visitar': cuotas_por_visitar,
            'total_por_cobrar': total_por_cobrar,
            'cuotas_vencidas_count': cuotas_vencidas_count,
            'clientes_pendientes': clientes_pendientes,
            'clientes_gestionados_count': clientes_gestionados_count,
            'total_clientes_jornada': total_clientes_jornada,
            'progreso_jornada_pct': progreso_jornada_pct,
            'gestionados_hoy': list(gestionados_por_cliente.values()),
            'clientes_gestionados_ids': clientes_gestionados_ids,
            'pagos_jornada': pagos_jornada,
            'total_recaudado_jornada': total_recaudado_jornada,
            'visitas_jornada': visitas_jornada,
            'paradas_ordenadas': plan_ruta['paradas_ordenadas'],
            'paradas_sin_gps': plan_ruta['paradas_sin_gps'],
            'distancia_total_km': plan_ruta['distancia_total_km'],
            'google_maps_url': plan_ruta['google_maps_url'],
            'punto_inicio': punto_inicio,
            'paradas_json': json.dumps(paradas_serializadas, cls=DjangoJSONEncoder),
            'gestionados_json': json.dumps(gestionados_mapa, cls=DjangoJSONEncoder),
            'origin_json': json.dumps(
                {'lat': punto_inicio[0], 'lon': punto_inicio[1]} if punto_inicio else None,
                cls=DjangoJSONEncoder,
            ),
        })
        return context


class RutaCobroCreateView(RoleRequiredMixin, CreateView):
    allowed_roles = ('admin',)
    model = RutaCobro
    form_class = RutaCobroForm
    template_name = 'bonanza_cobros/ruta_form.html'
    success_url = reverse_lazy('bonanza_cobros:ruta_list')

    def get_initial(self):
        initial = super().get_initial()
        initial['fecha_programada'] = timezone.localdate().isoformat()
        return initial

    def form_valid(self, form):
        messages.success(self.request, 'Ruta de cobro creada correctamente.')
        return super().form_valid(form)


class RutaCobroUpdateView(RoleRequiredMixin, UpdateView):
    allowed_roles = ('admin',)
    model = RutaCobro
    form_class = RutaCobroForm
    template_name = 'bonanza_cobros/ruta_form.html'
    success_url = reverse_lazy('bonanza_cobros:ruta_list')

    def form_valid(self, form):
        messages.success(self.request, 'Ruta de cobro actualizada correctamente.')
        return super().form_valid(form)


class RutaCobroDeleteView(RoleRequiredMixin, DeleteView):
    allowed_roles = ('admin',)
    model = RutaCobro
    template_name = 'bonanza_cobros/ruta_confirm_delete.html'
    success_url = reverse_lazy('bonanza_cobros:ruta_list')

    def form_valid(self, form):
        try:
            response = super().form_valid(form)
            messages.success(self.request, 'Ruta de cobro eliminada correctamente.')
            return response
        except ProtectedError:
            messages.error(self.request, 'No se puede eliminar esta ruta porque tiene registros asociados.')
            return redirect(self.success_url)


# --- Cuota ---
class CuotaListView(RoleRequiredMixin, ListView):
    allowed_roles = ('admin', 'cobrador')
    model = Cuota
    template_name = 'bonanza_cobros/cuota_list.html'
    context_object_name = 'cuotas'

    def get_queryset(self):
        qs = Cuota.objects.select_related('cliente', 'cliente__zona', 'venta').prefetch_related('pagos').order_by(
            'pagado', 'fecha_vencimiento', 'numero_cuota'
        )
        if get_user_role(self.request.user) == 'cobrador':
            empleado = get_empleado_vinculado(self.request.user)
            qs = qs.filter(cliente__zona__cobrador_asignado=empleado)

        estado = self.request.GET.get('estado', 'todas')
        hoy = timezone.localdate()
        if estado == 'pendientes':
            qs = qs.filter(pagado=False)
        elif estado == 'vencidas':
            qs = qs.filter(pagado=False, fecha_vencimiento__lt=hoy)
        elif estado == 'pagadas':
            qs = qs.filter(pagado=True)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['estado_filtro'] = self.request.GET.get('estado', 'todas')
        return context


class CuotaCreateView(RoleRequiredMixin, CreateView):
    allowed_roles = ('admin',)
    model = Cuota
    form_class = CuotaForm
    template_name = 'bonanza_cobros/cuota_form.html'
    success_url = reverse_lazy('bonanza_cobros:cuota_list')

    def form_valid(self, form):
        messages.success(self.request, 'Cuota registrada correctamente.')
        return super().form_valid(form)


class CuotaUpdateView(RoleRequiredMixin, UpdateView):
    allowed_roles = ('admin',)
    model = Cuota
    form_class = CuotaForm
    template_name = 'bonanza_cobros/cuota_form.html'
    success_url = reverse_lazy('bonanza_cobros:cuota_list')

    def form_valid(self, form):
        messages.success(self.request, 'Cuota actualizada correctamente.')
        return super().form_valid(form)


class CuotaDeleteView(RoleRequiredMixin, DeleteView):
    allowed_roles = ('admin',)
    model = Cuota
    template_name = 'bonanza_cobros/cuota_confirm_delete.html'
    success_url = reverse_lazy('bonanza_cobros:cuota_list')

    def form_valid(self, form):
        try:
            response = super().form_valid(form)
            messages.success(self.request, 'Cuota eliminada correctamente.')
            return response
        except ProtectedError:
            messages.error(self.request, 'No se puede eliminar esta cuota porque ya tiene pagos registrados.')
            return redirect(self.success_url)


# --- Pago ---
class PagoListView(RoleRequiredMixin, ListView):
    allowed_roles = ('admin', 'cobrador')
    model = Pago
    template_name = 'bonanza_cobros/pago_list.html'
    context_object_name = 'pagos'

    def get_queryset(self):
        qs = Pago.objects.select_related('cuota', 'cuota__cliente', 'cuota__venta', 'cobrador').order_by('-fecha_pago')
        if get_user_role(self.request.user) == 'cobrador':
            empleado = get_empleado_vinculado(self.request.user)
            qs = qs.filter(cobrador=empleado)
        return qs


class PagoCreateView(RoleRequiredMixin, CreateView):
    allowed_roles = ('admin', 'cobrador')
    model = Pago
    form_class = PagoForm
    template_name = 'bonanza_cobros/pago_form.html'
    success_url = reverse_lazy('bonanza_cobros:pago_list')

    def get_initial(self):
        initial = super().get_initial()
        initial['fecha_pago'] = timezone.localtime().strftime('%Y-%m-%dT%H:%M')
        if get_user_role(self.request.user) == 'cobrador':
            empleado = get_empleado_vinculado(self.request.user)
            if empleado:
                initial['cobrador'] = empleado.pk

        cuota_id = self.request.GET.get('cuota')
        if cuota_id:
            cuota = Cuota.objects.select_related('cliente__zona__cobrador_asignado').filter(
                pk=cuota_id, pagado=False
            ).first()
            if cuota:
                initial['cuota'] = cuota.pk
                initial['monto_pagado'] = cuota.saldo_pendiente
                if 'cobrador' not in initial and (
                    cuota.cliente
                    and cuota.cliente.zona
                    and cuota.cliente.zona.cobrador_asignado
                    and cuota.cliente.zona.cobrador_asignado.tipo == 'cobrador'
                ):
                    initial['cobrador'] = cuota.cliente.zona.cobrador_asignado_id
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['next_url'] = self.request.GET.get('next') or self.request.POST.get('next', '')
        return context

    def get_success_url(self):
        next_url = self.request.POST.get('next') or self.request.GET.get('next')
        if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={self.request.get_host()}):
            return next_url
        return super().get_success_url()

    def form_valid(self, form):
        if get_user_role(self.request.user) == 'cobrador':
            empleado = get_empleado_vinculado(self.request.user)
            if empleado:
                form.instance.cobrador = empleado

        with transaction.atomic():
            response = super().form_valid(form)
            cuota = self.object.cuota
            cuota.refresh_from_db()
        if cuota.pagado:
            messages.success(self.request, f'Pago registrado. La cuota #{cuota.id} quedó saldada por completo.')
        else:
            messages.success(
                self.request,
                f'Abono registrado correctamente. Saldo restante en cuota #{cuota.id}: ${cuota.saldo_pendiente:.2f}.',
            )
        return response


class PagoUpdateView(RoleRequiredMixin, UpdateView):
    allowed_roles = ('admin',)
    model = Pago
    form_class = PagoForm
    template_name = 'bonanza_cobros/pago_form.html'
    success_url = reverse_lazy('bonanza_cobros:pago_list')

    def form_valid(self, form):
        with transaction.atomic():
            response = super().form_valid(form)
        messages.success(self.request, 'Pago actualizado y saldo de cuota recalculado correctamente.')
        return response


class PagoDeleteView(RoleRequiredMixin, DeleteView):
    allowed_roles = ('admin',)
    model = Pago
    template_name = 'bonanza_cobros/pago_confirm_delete.html'
    success_url = reverse_lazy('bonanza_cobros:pago_list')

    def form_valid(self, form):
        with transaction.atomic():
            response = super().form_valid(form)
        messages.success(self.request, 'Pago eliminado y saldo de cuota recalculado correctamente.')
        return response


class PagoReciboView(RoleRequiredMixin, DetailView):
    allowed_roles = ('admin', 'cobrador')
    model = Pago
    template_name = 'bonanza_cobros/pago_recibo.html'
    context_object_name = 'pago'

    def get_queryset(self):
        qs = Pago.objects.select_related('cuota', 'cuota__cliente', 'cuota__venta', 'cobrador')
        if get_user_role(self.request.user) == 'cobrador':
            empleado = get_empleado_vinculado(self.request.user)
            qs = qs.filter(cobrador=empleado)
        return qs


# --- Visitas y Promesas de Pago ---
class VisitaCobroListView(RoleRequiredMixin, ListView):
    allowed_roles = ('admin', 'cobrador')
    model = VisitaCobro
    template_name = 'bonanza_cobros/visita_list.html'
    context_object_name = 'visitas'

    def get_queryset(self):
        qs = VisitaCobro.objects.select_related('cliente', 'cuota', 'cobrador', 'ruta').order_by('-fecha_visita')
        if get_user_role(self.request.user) == 'cobrador':
            empleado = get_empleado_vinculado(self.request.user)
            qs = qs.filter(cobrador=empleado)
        return qs


class VisitaCobroCreateView(RoleRequiredMixin, CreateView):
    allowed_roles = ('admin', 'cobrador')
    model = VisitaCobro
    form_class = VisitaCobroForm
    template_name = 'bonanza_cobros/visita_form.html'
    success_url = reverse_lazy('bonanza_cobros:visita_list')

    def get_initial(self):
        initial = super().get_initial()
        if get_user_role(self.request.user) == 'cobrador':
            empleado = get_empleado_vinculado(self.request.user)
            if empleado:
                initial['cobrador'] = empleado.pk
        if self.request.GET.get('ruta'):
            initial['ruta'] = self.request.GET.get('ruta')
        if self.request.GET.get('cliente'):
            initial['cliente'] = self.request.GET.get('cliente')
        if self.request.GET.get('cuota'):
            initial['cuota'] = self.request.GET.get('cuota')
            cuota = Cuota.objects.select_related('cliente__zona__cobrador_asignado').filter(
                pk=self.request.GET.get('cuota')
            ).first()
            if cuota:
                initial.setdefault('cliente', cuota.cliente_id)
                if 'cobrador' not in initial and cuota.cliente.zona and cuota.cliente.zona.cobrador_asignado:
                    if cuota.cliente.zona.cobrador_asignado.tipo == 'cobrador':
                        initial['cobrador'] = cuota.cliente.zona.cobrador_asignado_id
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['next_url'] = self.request.GET.get('next') or self.request.POST.get('next', '')
        return context

    def get_success_url(self):
        next_url = self.request.POST.get('next') or self.request.GET.get('next')
        if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={self.request.get_host()}):
            return next_url
        return super().get_success_url()

    def form_valid(self, form):
        if get_user_role(self.request.user) == 'cobrador':
            empleado = get_empleado_vinculado(self.request.user)
            if empleado:
                form.instance.cobrador = empleado
        response = super().form_valid(form)
        messages.success(self.request, f'Visita registrada ({self.object.get_resultado_display()}).')
        return response


# --- Cierres de Caja Diarios ---
@role_required('admin', 'cobrador')
def cierre_resumen_api(request):
    cobrador_id = request.GET.get('cobrador_id')
    fecha_str = request.GET.get('fecha')

    if get_user_role(request.user) == 'cobrador':
        empleado = get_empleado_vinculado(request.user)
        cobrador_id = str(empleado.pk) if empleado else ''

    if not cobrador_id or not fecha_str:
        return JsonResponse({'success': False, 'error': 'Seleccione cobrador y fecha.'})

    try:
        fecha_obj = date.fromisoformat(fecha_str)
    except ValueError:
        return JsonResponse({'success': False, 'error': 'Fecha inválida.'})

    totales = _calcular_totales_cierre(cobrador_id, fecha_obj)
    return JsonResponse({
        'success': True,
        'total_efectivo': float(totales['total_efectivo']),
        'total_digital': float(totales['total_digital']),
        'total_recaudado': float(totales['total_recaudado']),
        'cantidad_pagos': totales['cantidad_pagos'],
    })


class CierreCajaListView(RoleRequiredMixin, ListView):
    allowed_roles = ('admin', 'cobrador')
    model = CierreCaja
    template_name = 'bonanza_cobros/cierre_list.html'
    context_object_name = 'cierres'

    def get_queryset(self):
        qs = CierreCaja.objects.select_related('cobrador', 'aprobado_por').order_by('-fecha', '-id')
        if get_user_role(self.request.user) == 'cobrador':
            empleado = get_empleado_vinculado(self.request.user)
            qs = qs.filter(cobrador=empleado)
        return qs


class CierreCajaCreateView(RoleRequiredMixin, CreateView):
    allowed_roles = ('admin', 'cobrador')
    model = CierreCaja
    form_class = CierreCajaForm
    template_name = 'bonanza_cobros/cierre_form.html'
    success_url = reverse_lazy('bonanza_cobros:cierre_list')

    def get_initial(self):
        initial = super().get_initial()
        initial['fecha'] = timezone.localdate().isoformat()
        if get_user_role(self.request.user) == 'cobrador':
            empleado = get_empleado_vinculado(self.request.user)
            if empleado:
                initial['cobrador'] = empleado.pk
        return initial

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        if self.request.method == 'POST' and get_user_role(self.request.user) == 'cobrador':
            empleado = get_empleado_vinculado(self.request.user)
            if empleado:
                data = self.request.POST.copy()
                data['cobrador'] = str(empleado.pk)
                kwargs['data'] = data
        return kwargs

    def form_valid(self, form):
        cierre = form.save(commit=False)
        if get_user_role(self.request.user) == 'cobrador':
            empleado = get_empleado_vinculado(self.request.user)
            if empleado:
                cierre.cobrador = empleado

        totales = _calcular_totales_cierre(cierre.cobrador_id, cierre.fecha)
        cierre.total_efectivo = totales['total_efectivo']
        cierre.total_digital = totales['total_digital']
        cierre.total_recaudado = totales['total_recaudado']
        cierre.save()
        self.object = cierre

        messages.success(
            self.request,
            f'Cierre de caja registrado para {cierre.cobrador} ({cierre.fecha}). Total recaudado: ${cierre.total_recaudado:.2f}.',
        )
        return redirect(self.success_url)


@require_POST
@role_required('admin')
def cierre_cambiar_estado(request, pk):
    cierre = get_object_or_404(CierreCaja, pk=pk)
    accion = request.POST.get('estado')
    if accion in ('aprobado', 'observado'):
        cierre.estado = accion
        cierre.aprobado_por = request.user
        cierre.fecha_aprobacion = timezone.now()
        cierre.save(update_fields=['estado', 'aprobado_por', 'fecha_aprobacion'])
        messages.success(request, f'Cierre #{cierre.id} marcado como "{cierre.get_estado_display()}".')
    return redirect('bonanza_cobros:cierre_list')
