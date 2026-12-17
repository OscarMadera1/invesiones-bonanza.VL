from django import template

from cobros.whatsapp import url_whatsapp_recibo, url_whatsapp_recordatorio_cuota

register = template.Library()


@register.filter
def whatsapp_recibo_url(pago):
    return url_whatsapp_recibo(pago)


@register.filter
def whatsapp_cuota_url(cuota):
    return url_whatsapp_recordatorio_cuota(cuota)
