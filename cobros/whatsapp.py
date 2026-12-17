import re
from urllib.parse import quote


def normalizar_telefono_whatsapp(telefono, prefijo_pais='57'):
    """Normaliza un número telefónico a formato internacional sin '+' para wa.me."""
    if not telefono:
        return ''
    digitos = re.sub(r'\D+', '', str(telefono))
    if len(digitos) < 7:
        return ''
    if len(digitos) == 10 and not digitos.startswith(prefijo_pais):
        digitos = f'{prefijo_pais}{digitos}'
    return digitos


def _formatear_pesos(valor):
    return f"${valor:,.2f}".replace(',', '_').replace('.', ',').replace('_', '.')


def url_whatsapp_recibo(pago):
    cliente = pago.cuota.cliente
    numero = normalizar_telefono_whatsapp(cliente.telefono)
    if not numero:
        return ''

    referencia_venta = f"Venta #{pago.cuota.venta_id} - " if pago.cuota.venta_id else ''
    lineas = [
        f"Hola {cliente.nombre}, gracias por tu pago en *Inversiones Bonanza*.",
        f"*Recibo N°:* {pago.id:06d}",
        f"*Fecha:* {pago.fecha_pago.strftime('%d/%m/%Y %H:%M')}",
        f"*Concepto:* {referencia_venta}Cuota #{pago.cuota.numero_cuota}",
        f"*Valor pagado:* {_formatear_pesos(pago.monto_pagado)} ({pago.get_metodo_pago_display()})",
        f"*Saldo restante cuota:* {_formatear_pesos(pago.cuota.saldo_pendiente)}",
    ]
    if pago.cuota.venta_id:
        lineas.append(f"*Saldo total venta:* {_formatear_pesos(pago.cuota.venta.saldo_pendiente)}")
    lineas.append("¡Gracias por confiar en nosotros!")

    mensaje = '\n'.join(lineas)
    return f"https://wa.me/{numero}?text={quote(mensaje)}"


def url_whatsapp_recordatorio_cuota(cuota):
    cliente = cuota.cliente
    numero = normalizar_telefono_whatsapp(cliente.telefono)
    if not numero:
        return ''

    referencia_venta = f" de tu Venta #{cuota.venta_id}" if cuota.venta_id else ''
    fecha_str = cuota.fecha_vencimiento.strftime('%d/%m/%Y')
    saldo_str = _formatear_pesos(cuota.saldo_pendiente)

    if cuota.esta_vencida:
        mensaje = (
            f"Hola {cliente.nombre}, te saludamos de *Inversiones Bonanza*. "
            f"Te recordamos que la *Cuota #{cuota.numero_cuota}*{referencia_venta} "
            f"con vencimiento el {fecha_str} presenta un saldo pendiente de *{saldo_str}*. "
            f"Por favor indícanos en qué horario podemos pasar a recoger tu pago o si deseas pagar por Nequi/Transferencia."
        )
    else:
        mensaje = (
            f"Hola {cliente.nombre}, te saludamos de *Inversiones Bonanza*. "
            f"Te recordamos amablemente tu *Cuota #{cuota.numero_cuota}*{referencia_venta} "
            f"por valor de *{saldo_str}*, con fecha de vencimiento el {fecha_str}. "
            f"¡Quedamos atentos!"
        )

    return f"https://wa.me/{numero}?text={quote(mensaje)}"
