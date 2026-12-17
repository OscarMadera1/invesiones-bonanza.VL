from django.db import transaction

from .models import InventarioBodega, MovimientoInventario


@transaction.atomic
def registrar_entrada(bodega, producto, cantidad, usuario=None, observacion='', cantidad_minima=1):
    if cantidad <= 0:
        raise ValueError('La cantidad de entrada debe ser mayor que cero.')

    inv = InventarioBodega.objects.select_for_update().filter(bodega=bodega, producto=producto).first()
    if inv is None:
        stock_anterior = 0
        inv = InventarioBodega.objects.create(
            bodega=bodega,
            producto=producto,
            cantidad=cantidad,
            cantidad_minima=cantidad_minima,
        )
    else:
        stock_anterior = inv.cantidad
        inv.cantidad += cantidad
        inv.save(update_fields=['cantidad'])

    return MovimientoInventario.objects.create(
        bodega=bodega,
        producto=producto,
        tipo='entrada',
        cantidad=cantidad,
        stock_anterior=stock_anterior,
        stock_nuevo=inv.cantidad,
        usuario=usuario,
        observacion=observacion or 'Entrada de mercancía',
    )


@transaction.atomic
def registrar_ajuste(bodega, producto, nuevo_stock, usuario=None, observacion=''):
    if nuevo_stock < 0:
        raise ValueError('El nuevo stock no puede ser negativo.')

    inv = InventarioBodega.objects.select_for_update().filter(bodega=bodega, producto=producto).first()
    if inv is None:
        stock_anterior = 0
        inv = InventarioBodega.objects.create(
            bodega=bodega,
            producto=producto,
            cantidad=nuevo_stock,
            cantidad_minima=1,
        )
    else:
        stock_anterior = inv.cantidad
        inv.cantidad = nuevo_stock
        inv.save(update_fields=['cantidad'])

    return MovimientoInventario.objects.create(
        bodega=bodega,
        producto=producto,
        tipo='ajuste',
        cantidad=abs(nuevo_stock - stock_anterior),
        stock_anterior=stock_anterior,
        stock_nuevo=nuevo_stock,
        usuario=usuario,
        observacion=observacion or 'Ajuste manual de inventario',
    )


@transaction.atomic
def trasladar_stock(bodega_origen, bodega_destino, producto, cantidad, usuario=None, observacion=''):
    if bodega_origen.id == bodega_destino.id:
        raise ValueError('La bodega de origen y destino deben ser diferentes.')
    if cantidad <= 0:
        raise ValueError('La cantidad a trasladar debe ser mayor que cero.')

    inv_origen = InventarioBodega.objects.select_for_update().filter(
        bodega=bodega_origen, producto=producto
    ).first()
    if not inv_origen or inv_origen.cantidad < cantidad:
        disponible = inv_origen.cantidad if inv_origen else 0
        raise ValueError(
            f"Stock insuficiente en '{bodega_origen.nombre}'. Disponible: {disponible}, solicitado: {cantidad}."
        )

    stock_ant_origen = inv_origen.cantidad
    inv_origen.cantidad -= cantidad
    inv_origen.save(update_fields=['cantidad'])

    inv_destino = InventarioBodega.objects.select_for_update().filter(
        bodega=bodega_destino, producto=producto
    ).first()
    if inv_destino is None:
        stock_ant_destino = 0
        inv_destino = InventarioBodega.objects.create(
            bodega=bodega_destino,
            producto=producto,
            cantidad=cantidad,
            cantidad_minima=inv_origen.cantidad_minima,
        )
    else:
        stock_ant_destino = inv_destino.cantidad
        inv_destino.cantidad += cantidad
        inv_destino.save(update_fields=['cantidad'])

    nota_base = observacion or f'Traslado de {bodega_origen.nombre} a {bodega_destino.nombre}'

    mov_salida = MovimientoInventario.objects.create(
        bodega=bodega_origen,
        producto=producto,
        tipo='traslado_salida',
        cantidad=cantidad,
        stock_anterior=stock_ant_origen,
        stock_nuevo=inv_origen.cantidad,
        usuario=usuario,
        observacion=nota_base,
    )
    mov_entrada = MovimientoInventario.objects.create(
        bodega=bodega_destino,
        producto=producto,
        tipo='traslado_entrada',
        cantidad=cantidad,
        stock_anterior=stock_ant_destino,
        stock_nuevo=inv_destino.cantidad,
        usuario=usuario,
        observacion=nota_base,
    )
    return mov_salida, mov_entrada
