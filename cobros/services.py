import calendar
from datetime import timedelta
from decimal import Decimal, ROUND_DOWN

from django.db import transaction
from django.utils import timezone

from .models import Cuota


def _sumar_meses(fecha, meses):
    mes_total = fecha.month - 1 + meses
    anio = fecha.year + mes_total // 12
    mes = mes_total % 12 + 1
    ultimo_dia = calendar.monthrange(anio, mes)[1]
    dia = min(fecha.day, ultimo_dia)
    return fecha.replace(year=anio, month=mes, day=dia)


def _avanzar_periodo(fecha_base, pasos, periodicidad):
    if pasos == 0:
        return fecha_base
    if periodicidad == 'diaria':
        return fecha_base + timedelta(days=pasos)
    if periodicidad == 'semanal':
        return fecha_base + timedelta(weeks=pasos)
    if periodicidad == 'quincenal':
        return fecha_base + timedelta(days=15 * pasos)
    if periodicidad == 'mensual':
        return _sumar_meses(fecha_base, pasos)
    return fecha_base + timedelta(weeks=pasos)


@transaction.atomic
def generar_plan_cuotas(venta, regenerar=False):
    """
    Genera (o regenera si no existen pagos) el plan de cuotas de una venta.
    - Venta de contado: finaliza la venta (si no está cancelada) y elimina cuotas sin pagos si regenerar=True.
    - Venta a crédito: divide exactamente el saldo financiado en `numero_cuotas` ajustando el redondeo
      en la última cuota para que la suma coincida al centavo.
    """
    if venta.estado == 'cancelada':
        return []

    if regenerar:
        if venta.tiene_pagos_registrados:
            raise ValueError(
                'No se puede regenerar el plan de cuotas porque esta venta ya tiene pagos registrados.'
            )
        venta.cuotas.all().delete()

    if venta.tipo_venta == 'contado':
        if venta.estado != 'finalizada':
            venta.estado = 'finalizada'
            venta.save(update_fields=['estado'])
        return []

    monto_financiar = venta.monto_financiado
    if monto_financiar <= Decimal('0.00'):
        if venta.estado != 'finalizada':
            venta.estado = 'finalizada'
            venta.save(update_fields=['estado'])
        return []

    num_cuotas = max(1, int(venta.numero_cuotas or 1))
    cuota_base = (monto_financiar / Decimal(num_cuotas)).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
    residuo = monto_financiar - (cuota_base * num_cuotas)

    hoy = timezone.localdate()
    fecha_inicio = venta.fecha_primer_pago or _avanzar_periodo(hoy, 1, venta.periodicidad)

    cuotas_nuevas = []
    for idx in range(num_cuotas):
        monto_cuota = cuota_base + (residuo if idx == num_cuotas - 1 else Decimal('0.00'))
        fecha_venc = _avanzar_periodo(fecha_inicio, idx, venta.periodicidad)
        cuotas_nuevas.append(
            Cuota(
                venta=venta,
                numero_cuota=idx + 1,
                cliente=venta.cliente,
                monto=monto_cuota,
                fecha_vencimiento=fecha_venc,
                pagado=False,
            )
        )

    Cuota.objects.bulk_create(cuotas_nuevas)

    if venta.estado != 'pendiente':
        venta.estado = 'pendiente'
        venta.save(update_fields=['estado'])

    return list(venta.cuotas.order_by('numero_cuota'))
