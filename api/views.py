import base64
import json
from collections import OrderedDict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.contrib.auth import authenticate
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Sum
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.csrf import csrf_exempt

from clientes.models import Cliente
from cobros.models import CierreCaja, Cuota, Pago, RutaCobro, VisitaCobro
from cobros.services import generar_plan_cuotas
from empleados.models import Empleado
from inventario.models import Bodega, InventarioBodega, MovimientoInventario, Municipio, Producto
from usuarios.permissions import get_empleado_vinculado, get_user_role
from ventas.models import Venta, VentaDetalle
from zonas.models import Zona
from .models import ApiToken, SyncLog

EXTENSIONES_EVIDENCIA = ('.jpg', '.jpeg', '.png', '.webp', '.pdf')
MAX_EVIDENCIA_BYTES = 5 * 1024 * 1024


def _add_cors_headers(response):
    response['Access-Control-Allow-Origin'] = '*'
    response['Access-Control-Allow-Headers'] = 'Authorization, Content-Type'
    response['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
    return response


def _json_response(payload, status=200):
    return _add_cors_headers(JsonResponse(payload, status=status))


def _parse_json_body(request):
    try:
        raw = request.body.decode('utf-8') if request.body else '{}'
        return json.loads(raw or '{}')
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def _parse_decimal(val, default=Decimal('0.00')):
    if val is None or val == '':
        return default
    try:
        return Decimal(str(val))
    except InvalidOperation:
        return None


def _parse_coord(val):
    if val is None or val == '':
        return None
    try:
        return Decimal(str(round(float(val), 7)))
    except (ValueError, TypeError, InvalidOperation):
        return None


def _parse_dt(val):
    if not val:
        return timezone.now()
    dt = parse_datetime(str(val))
    if dt is None:
        return timezone.now()
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


def api_endpoint(allowed_methods=('GET',), auth_required=True, allowed_roles=('admin', 'vendedor', 'cobrador')):
    def decorator(view_func):
        @csrf_exempt
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if request.method == 'OPTIONS':
                return _add_cors_headers(HttpResponse(status=204))

            if request.method not in allowed_methods:
                return _json_response({'success': False, 'error': 'Método no permitido.'}, status=405)

            if auth_required:
                auth_header = request.headers.get('Authorization', '')
                token_key = ''
                if auth_header.startswith('Bearer '):
                    token_key = auth_header[7:].strip()
                elif auth_header.startswith('Token '):
                    token_key = auth_header[6:].strip()

                if not token_key:
                    return _json_response({'success': False, 'error': 'Token de autenticación requerido.'}, status=401)

                token = ApiToken.objects.select_related('user').filter(key=token_key, activo=True).first()
                if not token or not token.user.is_active:
                    return _json_response({'success': False, 'error': 'Token inválido o expirado.'}, status=401)

                role = get_user_role(token.user)
                if role not in allowed_roles:
                    return _json_response({'success': False, 'error': 'No tienes permisos para este recurso.'}, status=403)

                token.last_used_at = timezone.now()
                token.save(update_fields=['last_used_at'])

                request.api_token = token
                request.api_user = token.user
                request.api_role = role
                request.api_empleado = get_empleado_vinculado(token.user)

            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


def _serializar_usuario(user):
    role = get_user_role(user)
    emp = get_empleado_vinculado(user)
    return {
        'id': user.id,
        'username': user.username,
        'role': role,
        'empleado': {
            'id': emp.id,
            'identificacion': emp.identificacion,
            'nombre': emp.nombre,
            'apellido': emp.apellido,
            'tipo': emp.tipo,
            'activo': emp.activo,
        }
        if emp
        else None,
    }


@api_endpoint(allowed_methods=('POST',), auth_required=False)
def api_login(request):
    data = _parse_json_body(request)
    if data is None:
        return _json_response({'success': False, 'error': 'JSON inválido.'}, status=400)

    username = (data.get('username') or '').strip()
    password = data.get('password') or ''
    device_name = (data.get('device_name') or 'Móvil').strip()

    user = authenticate(request, username=username, password=password)
    if not user or not user.is_active:
        return _json_response({'success': False, 'error': 'Usuario o contraseña incorrectos.'}, status=401)

    role = get_user_role(user)
    if role == 'inactivo':
        return _json_response({'success': False, 'error': 'Tu cuenta de empleado está inactiva.'}, status=403)

    token = ApiToken.crear_para_usuario(user, device_name=device_name)
    return _json_response({
        'success': True,
        'token': token.key,
        'user': _serializar_usuario(user),
    })


@api_endpoint(allowed_methods=('POST',), auth_required=True)
def api_logout(request):
    request.api_token.activo = False
    request.api_token.save(update_fields=['activo'])
    return _json_response({'success': True})


@api_endpoint(allowed_methods=('GET',), auth_required=True)
def api_me(request):
    return _json_response({
        'success': True,
        'user': _serializar_usuario(request.api_user),
    })


@api_endpoint(allowed_methods=('GET',), auth_required=True, allowed_roles=('admin', 'vendedor', 'cobrador'))
def sync_pull(request):
    """Descarga el paquete completo necesario para trabajar 100% offline en SQLite móvil."""
    role = request.api_role
    empleado = request.api_empleado
    hoy = timezone.localdate()

    fecha_str = request.GET.get('fecha', '')
    try:
        fecha_jornada = date.fromisoformat(fecha_str) if fecha_str else hoy
    except ValueError:
        fecha_jornada = hoy

    # 1. Rutas y Cuotas (cobrador y admin)
    rutas_data = []
    cuotas_data = []
    pagos_hoy_data = []
    visitas_hoy_data = []

    if role in ('admin', 'cobrador'):
        rutas_qs = RutaCobro.objects.select_related('municipio', 'zona', 'cobrador').order_by('-fecha_programada')
        cuotas_qs = Cuota.objects.filter(pagado=False).select_related('cliente', 'cliente__zona', 'venta').prefetch_related('pagos')
        pagos_qs = Pago.objects.filter(fecha_pago__date=fecha_jornada).select_related('cuota', 'cuota__cliente', 'cobrador')
        visitas_qs = VisitaCobro.objects.filter(fecha_visita__date=fecha_jornada).select_related('cliente', 'cuota', 'cobrador')

        if role == 'cobrador' and empleado:
            rutas_qs = rutas_qs.filter(cobrador=empleado)
            cuotas_qs = cuotas_qs.filter(cliente__zona__cobrador_asignado=empleado)
            pagos_qs = pagos_qs.filter(cobrador=empleado)
            visitas_qs = visitas_qs.filter(cobrador=empleado)

        for r in rutas_qs:
            rutas_data.append({
                'id': r.id,
                'nombre': r.nombre,
                'municipio_id': r.municipio_id,
                'municipio_nombre': r.municipio.nombre,
                'zona_id': r.zona_id,
                'zona_nombre': r.zona.nombre if r.zona else '',
                'cobrador_id': r.cobrador_id,
                'cobrador_nombre': str(r.cobrador),
                'fecha_programada': r.fecha_programada.isoformat(),
            })

        for c in cuotas_qs.order_by('fecha_vencimiento', 'numero_cuota'):
            cuotas_data.append({
                'id': c.id,
                'venta_id': c.venta_id,
                'numero_cuota': c.numero_cuota,
                'cliente_id': c.cliente_id,
                'monto': float(c.monto),
                'total_pagado': float(c.total_pagado),
                'saldo_pendiente': float(c.saldo_pendiente),
                'fecha_vencimiento': c.fecha_vencimiento.isoformat(),
                'pagado': c.pagado,
                'esta_vencida': c.esta_vencida,
            })

        for p in pagos_qs:
            pagos_hoy_data.append({
                'id': p.id,
                'cuota_id': p.cuota_id,
                'cliente_id': p.cuota.cliente_id,
                'cliente_nombre': str(p.cuota.cliente),
                'monto_pagado': float(p.monto_pagado),
                'metodo_pago': p.metodo_pago,
                'fecha_pago': p.fecha_pago.isoformat(),
            })

        for v in visitas_qs:
            visitas_hoy_data.append({
                'id': v.id,
                'ruta_id': v.ruta_id,
                'cliente_id': v.cliente_id,
                'cliente_nombre': str(v.cliente),
                'cuota_id': v.cuota_id,
                'resultado': v.resultado,
                'resultado_label': v.get_resultado_display(),
                'fecha_promesa': v.fecha_promesa.isoformat() if v.fecha_promesa else None,
                'observaciones': v.observaciones,
                'fecha_visita': v.fecha_visita.isoformat(),
            })

    # 2. Clientes (todos para admin/vendedor; clientes de sus zonas para cobrador)
    clientes_qs = Cliente.objects.select_related('zona', 'municipio').all()
    if role == 'cobrador' and empleado:
        clientes_qs = clientes_qs.filter(zona__cobrador_asignado=empleado)

    # Calcular saldos y mora por cliente para alerta en ventas/cobros
    saldos_cliente = {}
    for c in Cuota.objects.filter(pagado=False, cliente__in=clientes_qs).prefetch_related('pagos'):
        info = saldos_cliente.setdefault(c.cliente_id, {'saldo': Decimal('0.00'), 'en_mora': False})
        info['saldo'] += c.saldo_pendiente
        if c.fecha_vencimiento < hoy:
            info['en_mora'] = True

    clientes_data = []
    for cli in clientes_qs.order_by('nombre', 'apellido'):
        coords = cli.coordenadas_efectivas
        info_saldo = saldos_cliente.get(cli.id, {'saldo': Decimal('0.00'), 'en_mora': False})
        clientes_data.append({
            'id': cli.id,
            'identificacion': cli.identificacion,
            'nombre': cli.nombre,
            'apellido': cli.apellido,
            'codeudor': cli.codeudor,
            'telefono': cli.telefono,
            'direccion': cli.direccion,
            'zona_id': cli.zona_id,
            'zona_nombre': cli.zona.nombre if cli.zona else '',
            'municipio_id': cli.municipio_id,
            'municipio_nombre': cli.municipio.nombre if cli.municipio else '',
            'lat': coords[0] if coords else None,
            'lon': coords[1] if coords else None,
            'saldo_pendiente': float(info_saldo['saldo']),
            'en_mora': info_saldo['en_mora'],
        })

    # 3. Catálogo de productos, stock, zonas y municipios (para vendedor y admin)
    productos_data = []
    inventario_data = []
    zonas_data = []
    municipios_data = []

    if role in ('admin', 'vendedor'):
        for prod in Producto.objects.select_related('categoria').order_by('nombre'):
            productos_data.append({
                'id': prod.id,
                'nombre': prod.nombre,
                'descripcion': prod.descripcion,
                'categoria': prod.categoria.nombre,
                'precio_venta': float(prod.precio_venta),
            })
        for inv in InventarioBodega.objects.select_related('bodega', 'producto').all():
            inventario_data.append({
                'bodega_id': inv.bodega_id,
                'producto_id': inv.producto_id,
                'cantidad': inv.cantidad,
                'cantidad_minima': inv.cantidad_minima,
            })

    for z in Zona.objects.select_related('bodega').order_by('nombre'):
        zonas_data.append({
            'id': z.id,
            'nombre': z.nombre,
            'municipio': z.municipio,
            'bodega_id': z.bodega_id,
            'bodega_nombre': z.bodega.nombre,
            'cobrador_id': z.cobrador_asignado_id,
        })

    for m in Municipio.objects.order_by('nombre'):
        municipios_data.append({'id': m.id, 'nombre': m.nombre})

    return _json_response({
        'success': True,
        'server_timestamp': timezone.now().isoformat(),
        'fecha_jornada': fecha_jornada.isoformat(),
        'user': _serializar_usuario(request.api_user),
        'rutas': rutas_data,
        'clientes': clientes_data,
        'cuotas': cuotas_data,
        'pagos_hoy': pagos_hoy_data,
        'visitas_hoy': visitas_hoy_data,
        'productos': productos_data,
        'inventario': inventario_data,
        'zonas': zonas_data,
        'municipios': municipios_data,
    })


def _resolver_cobrador(request, item_cobrador_id=None):
    if request.api_role == 'cobrador' and request.api_empleado:
        return request.api_empleado
    if item_cobrador_id:
        emp = Empleado.objects.filter(pk=item_cobrador_id, tipo='cobrador').first()
        if emp:
            return emp
    return Empleado.objects.filter(tipo='cobrador', activo=True).first()


def _resolver_vendedor(request, item_vendedor_id=None):
    if request.api_role == 'vendedor' and request.api_empleado:
        return request.api_empleado
    if item_vendedor_id:
        emp = Empleado.objects.filter(pk=item_vendedor_id, tipo='vendedor').first()
        if emp:
            return emp
    return Empleado.objects.filter(tipo='vendedor', activo=True).first()


@api_endpoint(allowed_methods=('POST',), auth_required=True, allowed_roles=('admin', 'vendedor', 'cobrador'))
def sync_push(request):
    """
    Recibe en lote pagos, visitas, ventas y clientes creados offline en SQLite móvil.
    Cada registro se procesa con idempotencia (client_uuid) y transacción independiente.
    """
    payload = _parse_json_body(request)
    if payload is None:
        return _json_response({'success': False, 'error': 'JSON inválido.'}, status=400)

    resultados = {
        'clientes_nuevos': [],
        'pagos': [],
        'visitas': [],
        'ventas': [],
    }
    resumen = {'synced': 0, 'duplicates': 0, 'errors': 0}
    mapa_clientes_uuid = {}

    # 1. Clientes nuevos (admin / vendedor)
    for item in payload.get('clientes_nuevos') or []:
        cid = (item.get('client_uuid') or '').strip()
        if not cid:
            resumen['errors'] += 1
            resultados['clientes_nuevos'].append({'client_uuid': '', 'status': 'error', 'error': 'client_uuid requerido.'})
            continue

        if request.api_role not in ('admin', 'vendedor'):
            resumen['errors'] += 1
            resultados['clientes_nuevos'].append({'client_uuid': cid, 'status': 'error', 'error': 'Sin permiso para crear clientes.'})
            continue

        existente = SyncLog.objects.filter(client_uuid=cid).first()
        if existente:
            mapa_clientes_uuid[cid] = existente.server_id
            resumen['duplicates'] += 1
            resultados['clientes_nuevos'].append({'client_uuid': cid, 'status': 'duplicate', 'server_id': existente.server_id})
            continue

        try:
            with transaction.atomic():
                cli = Cliente.objects.create(
                    identificacion=(item.get('identificacion') or '').strip(),
                    nombre=(item.get('nombre') or '').strip(),
                    apellido=(item.get('apellido') or '').strip(),
                    codeudor=(item.get('codeudor') or 'N/A').strip(),
                    telefono=(item.get('telefono') or '').strip(),
                    direccion=(item.get('direccion') or '').strip(),
                    zona_id=item.get('zona_id') or None,
                    municipio_id=item.get('municipio_id') or None,
                    latitud=_parse_coord(item.get('latitud')),
                    longitud=_parse_coord(item.get('longitud')),
                )
                SyncLog.objects.create(client_uuid=cid, entidad='cliente', server_id=cli.id, usuario=request.api_user)
                mapa_clientes_uuid[cid] = cli.id
            resumen['synced'] += 1
            resultados['clientes_nuevos'].append({'client_uuid': cid, 'status': 'synced', 'server_id': cli.id})
        except Exception as exc:
            resumen['errors'] += 1
            resultados['clientes_nuevos'].append({'client_uuid': cid, 'status': 'error', 'error': str(exc)})

    # 2. Pagos (admin / cobrador)
    for item in payload.get('pagos') or []:
        cid = (item.get('client_uuid') or '').strip()
        if not cid:
            resumen['errors'] += 1
            resultados['pagos'].append({'client_uuid': '', 'status': 'error', 'error': 'client_uuid requerido.'})
            continue

        if request.api_role not in ('admin', 'cobrador'):
            resumen['errors'] += 1
            resultados['pagos'].append({'client_uuid': cid, 'status': 'error', 'error': 'Sin permiso para registrar pagos.'})
            continue

        existente = SyncLog.objects.filter(client_uuid=cid).first()
        if existente:
            resumen['duplicates'] += 1
            resultados['pagos'].append({'client_uuid': cid, 'status': 'duplicate', 'server_id': existente.server_id})
            continue

        try:
            with transaction.atomic():
                cuota = Cuota.objects.select_for_update().filter(pk=item.get('cuota_id')).first()
                if not cuota:
                    raise ValueError('Cuota no encontrada.')

                monto = _parse_decimal(item.get('monto_pagado'), default=None)
                if monto is None or monto <= Decimal('0.00'):
                    raise ValueError('Monto pagado inválido.')

                saldo_actual = cuota.saldo_pendiente
                if cuota.pagado or saldo_actual <= Decimal('0.00'):
                    raise ValueError('Esta cuota ya fue saldada.')
                if monto > saldo_actual:
                    raise ValueError(f'El monto (${monto:.2f}) excede el saldo pendiente (${saldo_actual:.2f}).')

                cobrador = _resolver_cobrador(request, item.get('cobrador_id'))
                if not cobrador:
                    raise ValueError('No hay cobrador válido asignado.')

                metodo = item.get('metodo_pago') or 'efectivo'
                metodos_validos = {m[0] for m in Pago.METODO_PAGO_CHOICES}
                if metodo not in metodos_validos:
                    metodo = 'efectivo'

                pago = Pago(
                    cuota=cuota,
                    cobrador=cobrador,
                    monto_pagado=monto,
                    metodo_pago=metodo,
                    comprobante=(item.get('comprobante') or '')[:50] or None,
                    fecha_pago=_parse_dt(item.get('fecha_pago')),
                    latitud=_parse_coord(item.get('latitud')),
                    longitud=_parse_coord(item.get('longitud')),
                    observaciones=item.get('observaciones') or '',
                )

                evidencia_b64 = item.get('evidencia_base64')
                evidencia_nombre = (item.get('evidencia_nombre') or 'evidencia.jpg').strip()
                if evidencia_b64:
                    if not evidencia_nombre.lower().endswith(EXTENSIONES_EVIDENCIA):
                        raise ValueError('Formato de evidencia no permitido.')
                    if ',' in evidencia_b64:
                        evidencia_b64 = evidencia_b64.split(',', 1)[1]
                    raw_bytes = base64.b64decode(evidencia_b64)
                    if len(raw_bytes) > MAX_EVIDENCIA_BYTES:
                        raise ValueError('La evidencia supera el límite de 5 MB.')
                    pago.evidencia.save(evidencia_nombre, ContentFile(raw_bytes), save=False)

                pago.save()
                SyncLog.objects.create(client_uuid=cid, entidad='pago', server_id=pago.id, usuario=request.api_user)

            resumen['synced'] += 1
            resultados['pagos'].append({
                'client_uuid': cid,
                'status': 'synced',
                'server_id': pago.id,
                'cuota_pagada': cuota.pagado,
                'saldo_restante': float(cuota.saldo_pendiente),
            })
        except Exception as exc:
            resumen['errors'] += 1
            resultados['pagos'].append({'client_uuid': cid, 'status': 'error', 'error': str(exc)})

    # 3. Visitas / Promesas (admin / cobrador)
    for item in payload.get('visitas') or []:
        cid = (item.get('client_uuid') or '').strip()
        if not cid:
            resumen['errors'] += 1
            resultados['visitas'].append({'client_uuid': '', 'status': 'error', 'error': 'client_uuid requerido.'})
            continue

        if request.api_role not in ('admin', 'cobrador'):
            resumen['errors'] += 1
            resultados['visitas'].append({'client_uuid': cid, 'status': 'error', 'error': 'Sin permiso para registrar visitas.'})
            continue

        existente = SyncLog.objects.filter(client_uuid=cid).first()
        if existente:
            resumen['duplicates'] += 1
            resultados['visitas'].append({'client_uuid': cid, 'status': 'duplicate', 'server_id': existente.server_id})
            continue

        try:
            with transaction.atomic():
                cliente = Cliente.objects.filter(pk=item.get('cliente_id')).first()
                if not cliente:
                    raise ValueError('Cliente no encontrado.')

                cobrador = _resolver_cobrador(request, item.get('cobrador_id'))
                if not cobrador:
                    raise ValueError('No hay cobrador válido asignado.')

                resultado = item.get('resultado') or 'otro'
                resultados_validos = {r[0] for r in VisitaCobro.RESULTADO_CHOICES}
                if resultado not in resultados_validos:
                    raise ValueError('Resultado de visita inválido.')

                fecha_promesa = None
                if item.get('fecha_promesa'):
                    fecha_promesa = date.fromisoformat(str(item['fecha_promesa'])[:10])
                if resultado == 'promesa_pago' and not fecha_promesa:
                    raise ValueError('Debe indicar fecha_promesa para una promesa de pago.')

                visita = VisitaCobro.objects.create(
                    ruta_id=item.get('ruta_id') or None,
                    cliente=cliente,
                    cuota_id=item.get('cuota_id') or None,
                    cobrador=cobrador,
                    resultado=resultado,
                    fecha_promesa=fecha_promesa,
                    observaciones=item.get('observaciones') or '',
                    latitud=_parse_coord(item.get('latitud')),
                    longitud=_parse_coord(item.get('longitud')),
                    fecha_visita=_parse_dt(item.get('fecha_visita')),
                )
                SyncLog.objects.create(client_uuid=cid, entidad='visita', server_id=visita.id, usuario=request.api_user)

            resumen['synced'] += 1
            resultados['visitas'].append({'client_uuid': cid, 'status': 'synced', 'server_id': visita.id})
        except Exception as exc:
            resumen['errors'] += 1
            resultados['visitas'].append({'client_uuid': cid, 'status': 'error', 'error': str(exc)})

    # 4. Ventas (admin / vendedor)
    for item in payload.get('ventas') or []:
        cid = (item.get('client_uuid') or '').strip()
        if not cid:
            resumen['errors'] += 1
            resultados['ventas'].append({'client_uuid': '', 'status': 'error', 'error': 'client_uuid requerido.'})
            continue

        if request.api_role not in ('admin', 'vendedor'):
            resumen['errors'] += 1
            resultados['ventas'].append({'client_uuid': cid, 'status': 'error', 'error': 'Sin permiso para registrar ventas.'})
            continue

        existente = SyncLog.objects.filter(client_uuid=cid).first()
        if existente:
            resumen['duplicates'] += 1
            resultados['ventas'].append({'client_uuid': cid, 'status': 'duplicate', 'server_id': existente.server_id})
            continue

        try:
            with transaction.atomic():
                cliente_id = item.get('cliente_id')
                if not cliente_id and item.get('cliente_client_uuid'):
                    cliente_id = mapa_clientes_uuid.get(item['cliente_client_uuid'])
                cliente = Cliente.objects.filter(pk=cliente_id).first()
                if not cliente:
                    raise ValueError('Cliente no encontrado.')

                vendedor = _resolver_vendedor(request, item.get('vendedor_id'))
                if not vendedor:
                    raise ValueError('No hay vendedor válido asignado.')

                zona = Zona.objects.select_related('bodega').filter(pk=item.get('zona_id')).first()
                if not zona or not zona.bodega:
                    raise ValueError('Zona o bodega inválida.')

                municipio = Municipio.objects.filter(pk=item.get('municipio_id')).first() or cliente.municipio or zona.bodega.municipio
                if not municipio:
                    raise ValueError('Municipio inválido.')

                # Consolidar líneas y calcular precios autoritativamente en servidor
                detalles_raw = item.get('detalles') or []
                agrupados = OrderedDict()
                for d in detalles_raw:
                    prod = Producto.objects.filter(pk=d.get('producto_id')).first()
                    cant = int(d.get('cantidad') or 0)
                    if not prod or cant <= 0:
                        continue
                    if prod.id in agrupados:
                        agrupados[prod.id]['cantidad'] += cant
                    else:
                        agrupados[prod.id] = {'producto': prod, 'cantidad': cant, 'precio': prod.precio_venta}

                if not agrupados:
                    raise ValueError('La venta debe incluir al menos un producto válido.')

                inventarios_bloqueados = {}
                for pid, info in agrupados.items():
                    inv = InventarioBodega.objects.select_for_update().filter(
                        bodega=zona.bodega, producto_id=pid
                    ).first()
                    if not inv or inv.cantidad < info['cantidad']:
                        disp = inv.cantidad if inv else 0
                        raise ValueError(f"Stock insuficiente para '{info['producto'].nombre}' (disponible: {disp}).")
                    inventarios_bloqueados[pid] = inv

                descuento = _parse_decimal(item.get('descuento'), default=Decimal('0.00'))
                if descuento is None or descuento < 0 or descuento > 100:
                    raise ValueError('Descuento debe estar entre 0 y 100.')

                subtotal_total = sum(
                    (info['precio'] * Decimal(info['cantidad']) for info in agrupados.values()),
                    Decimal('0.00'),
                )
                total_final = (subtotal_total * (Decimal('1') - (descuento / Decimal('100')))).quantize(Decimal('0.01'))

                tipo_venta = item.get('tipo_venta') if item.get('tipo_venta') in ('contado', 'credito') else 'contado'
                cuota_inicial = _parse_decimal(item.get('cuota_inicial'), default=Decimal('0.00'))
                if cuota_inicial is None or cuota_inicial < 0:
                    raise ValueError('Cuota inicial inválida.')
                if tipo_venta == 'credito' and cuota_inicial > total_final:
                    raise ValueError('La cuota inicial no puede superar el total de la venta.')

                num_cuotas = max(1, min(120, int(item.get('numero_cuotas') or 1)))
                periodicidad = item.get('periodicidad') if item.get('periodicidad') in ('diaria', 'semanal', 'quincenal', 'mensual') else 'semanal'
                fecha_primer_pago = None
                if item.get('fecha_primer_pago'):
                    fecha_primer_pago = date.fromisoformat(str(item['fecha_primer_pago'])[:10])

                lat = _parse_coord(item.get('latitud'))
                lon = _parse_coord(item.get('longitud'))

                venta = Venta.objects.create(
                    cliente=cliente,
                    vendedor=vendedor,
                    descuento=descuento,
                    latitud=lat,
                    longitud=lon,
                    municipio=municipio,
                    zona=zona,
                    total=total_final,
                    estado='pendiente',
                    tipo_venta=tipo_venta,
                    cuota_inicial=cuota_inicial if tipo_venta == 'credito' else Decimal('0.00'),
                    numero_cuotas=num_cuotas if tipo_venta == 'credito' else 1,
                    periodicidad=periodicidad,
                    fecha_primer_pago=fecha_primer_pago,
                )

                for pid, info in agrupados.items():
                    subtotal = info['precio'] * Decimal(info['cantidad'])
                    VentaDetalle.objects.create(
                        venta=venta,
                        producto=info['producto'],
                        cantidad=info['cantidad'],
                        precio_unitario=info['precio'],
                        subtotal=subtotal,
                    )
                    inv = inventarios_bloqueados[pid]
                    stock_ant = inv.cantidad
                    inv.cantidad -= info['cantidad']
                    inv.save(update_fields=['cantidad'])
                    MovimientoInventario.objects.create(
                        bodega=zona.bodega,
                        producto=info['producto'],
                        tipo='salida_venta',
                        cantidad=info['cantidad'],
                        stock_anterior=stock_ant,
                        stock_nuevo=inv.cantidad,
                        usuario=request.api_user,
                        venta=venta,
                        observacion=f'Salida móvil Venta #{venta.id}',
                    )

                cuotas_creadas = generar_plan_cuotas(venta, regenerar=False)

                if lat is not None and lon is not None and (cliente.latitud is None or cliente.longitud is None):
                    cliente.latitud = lat
                    cliente.longitud = lon
                    cliente.save(update_fields=['latitud', 'longitud'])

                SyncLog.objects.create(client_uuid=cid, entidad='venta', server_id=venta.id, usuario=request.api_user)

            resumen['synced'] += 1
            resultados['ventas'].append({
                'client_uuid': cid,
                'status': 'synced',
                'server_id': venta.id,
                'total': float(venta.total),
                'cuotas_creadas': len(cuotas_creadas),
            })
        except Exception as exc:
            resumen['errors'] += 1
            resultados['ventas'].append({'client_uuid': cid, 'status': 'error', 'error': str(exc)})

    return _json_response({
        'success': True,
        'resumen': resumen,
        'resultados': resultados,
    })


@api_endpoint(allowed_methods=('POST',), auth_required=True, allowed_roles=('admin', 'cobrador'))
def api_cierre_crear(request):
    data = _parse_json_body(request)
    if data is None:
        return _json_response({'success': False, 'error': 'JSON inválido.'}, status=400)

    cobrador = _resolver_cobrador(request, data.get('cobrador_id'))
    if not cobrador:
        return _json_response({'success': False, 'error': 'Cobrador no encontrado.'}, status=400)

    try:
        fecha_obj = date.fromisoformat(str(data.get('fecha') or timezone.localdate().isoformat())[:10])
    except ValueError:
        return _json_response({'success': False, 'error': 'Fecha inválida.'}, status=400)

    if CierreCaja.objects.filter(cobrador=cobrador, fecha=fecha_obj).exists():
        return _json_response({'success': False, 'error': 'Ya existe un cierre de caja para esta fecha.'}, status=409)

    gastos = _parse_decimal(data.get('gastos_ruta'), default=Decimal('0.00'))
    entregado = _parse_decimal(data.get('efectivo_entregado'), default=Decimal('0.00'))
    if gastos is None or gastos < 0 or entregado is None or entregado < 0:
        return _json_response({'success': False, 'error': 'Valores de caja inválidos.'}, status=400)

    pagos_qs = Pago.objects.filter(cobrador=cobrador, fecha_pago__date=fecha_obj)
    total_efectivo = pagos_qs.filter(metodo_pago='efectivo').aggregate(t=Sum('monto_pagado'))['t'] or Decimal('0.00')
    total_digital = pagos_qs.exclude(metodo_pago='efectivo').aggregate(t=Sum('monto_pagado'))['t'] or Decimal('0.00')

    cierre = CierreCaja.objects.create(
        cobrador=cobrador,
        fecha=fecha_obj,
        total_efectivo=total_efectivo,
        total_digital=total_digital,
        total_recaudado=total_efectivo + total_digital,
        gastos_ruta=gastos,
        efectivo_entregado=entregado,
        observaciones=data.get('observaciones') or '',
    )
    return _json_response({
        'success': True,
        'cierre': {
            'id': cierre.id,
            'fecha': cierre.fecha.isoformat(),
            'total_efectivo': float(cierre.total_efectivo),
            'total_digital': float(cierre.total_digital),
            'total_recaudado': float(cierre.total_recaudado),
            'efectivo_esperado': float(cierre.efectivo_esperado),
            'diferencia': float(cierre.diferencia),
            'estado': cierre.estado,
        },
    }, status=201)
