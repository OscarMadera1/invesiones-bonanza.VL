from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render

from usuarios.permissions import role_required
from .forms import (
    BodegaForm,
    CategoriaForm,
    InventarioBodegaForm,
    MovimientoInventarioForm,
    MunicipioForm,
    ProductoForm,
)
from .models import Bodega, Categoria, InventarioBodega, MovimientoInventario, Municipio, Producto
from .services import registrar_ajuste, registrar_entrada, trasladar_stock


# --- Productos ---
@role_required('admin', 'vendedor')
def lista_productos(request):
    productos = Producto.objects.select_related('categoria', 'proveedor').all()
    return render(request, 'bonanza_inventario/productos/producto_list.html', {'productos': productos})


@role_required('admin')
def crear_producto(request):
    form = ProductoForm(request.POST or None)
    if form.is_valid():
        form.save()
        messages.success(request, 'Producto creado exitosamente.')
        return redirect('inventario:lista_productos')
    return render(request, 'bonanza_inventario/form.html', {'form': form, 'titulo': 'Crear Producto'})


@role_required('admin')
def editar_producto(request, producto_id):
    producto = get_object_or_404(Producto, id=producto_id)
    form = ProductoForm(request.POST or None, instance=producto)
    if form.is_valid():
        form.save()
        messages.success(request, 'Producto actualizado correctamente.')
        return redirect('inventario:lista_productos')
    return render(request, 'bonanza_inventario/form.html', {'form': form, 'titulo': 'Editar Producto'})


@role_required('admin')
def eliminar_producto(request, producto_id):
    producto = get_object_or_404(Producto, id=producto_id)
    if request.method == 'POST':
        try:
            producto.delete()
            messages.success(request, 'Producto eliminado correctamente.')
        except ProtectedError:
            messages.error(
                request,
                'No se puede eliminar este producto porque está asociado a inventarios o ventas.',
            )
        return redirect('inventario:lista_productos')
    return render(request, 'bonanza_inventario/productos/producto_confirm_delete.html', {'producto': producto})


# --- Categorías ---
@role_required('admin')
def lista_categorias(request):
    categorias = Categoria.objects.all()
    return render(request, 'bonanza_inventario/categorias/categoria_list.html', {'categorias': categorias})


@role_required('admin')
def crear_categoria(request):
    form = CategoriaForm(request.POST or None)
    if form.is_valid():
        form.save()
        messages.success(request, 'Categoría creada exitosamente.')
        return redirect('inventario:lista_categorias')
    return render(request, 'bonanza_inventario/form.html', {'form': form, 'titulo': 'Crear Categoría'})


@role_required('admin')
def editar_categoria(request, categoria_id):
    categoria = get_object_or_404(Categoria, id=categoria_id)
    form = CategoriaForm(request.POST or None, instance=categoria)
    if form.is_valid():
        form.save()
        messages.success(request, 'Categoría actualizada correctamente.')
        return redirect('inventario:lista_categorias')
    return render(request, 'bonanza_inventario/form.html', {'form': form, 'titulo': 'Editar Categoría'})


@role_required('admin')
def eliminar_categoria(request, categoria_id):
    categoria = get_object_or_404(Categoria, id=categoria_id)
    if request.method == 'POST':
        try:
            categoria.delete()
            messages.success(request, 'Categoría eliminada correctamente.')
        except ProtectedError:
            messages.error(
                request,
                'No se puede eliminar esta categoría porque tiene productos asociados.',
            )
        return redirect('inventario:lista_categorias')
    return render(request, 'bonanza_inventario/categorias/categoria_confirm_delete.html', {'categoria': categoria})


# --- Municipios ---
@role_required('admin')
def lista_municipios(request):
    municipios = Municipio.objects.all()
    return render(request, 'bonanza_inventario/municipios/municipio_list.html', {'municipios': municipios})


@role_required('admin')
def crear_municipio(request):
    form = MunicipioForm(request.POST or None)
    if form.is_valid():
        form.save()
        messages.success(request, 'Municipio creado exitosamente.')
        return redirect('inventario:lista_municipios')
    return render(request, 'bonanza_inventario/form.html', {'form': form, 'titulo': 'Crear Municipio'})


@role_required('admin')
def editar_municipio(request, municipio_id):
    municipio = get_object_or_404(Municipio, id=municipio_id)
    form = MunicipioForm(request.POST or None, instance=municipio)
    if form.is_valid():
        form.save()
        messages.success(request, 'Municipio actualizado correctamente.')
        return redirect('inventario:lista_municipios')
    return render(request, 'bonanza_inventario/form.html', {'form': form, 'titulo': 'Editar Municipio'})


@role_required('admin')
def eliminar_municipio(request, municipio_id):
    municipio = get_object_or_404(Municipio, id=municipio_id)
    if request.method == 'POST':
        try:
            municipio.delete()
            messages.success(request, 'Municipio eliminado correctamente.')
        except ProtectedError:
            messages.error(
                request,
                'No se puede eliminar este municipio porque está asociado a bodegas o ventas.',
            )
        return redirect('inventario:lista_municipios')
    return render(request, 'bonanza_inventario/municipios/municipio_confirm_delete.html', {'municipio': municipio})


# --- Bodegas ---
@role_required('admin', 'vendedor')
def lista_bodegas(request):
    bodegas = Bodega.objects.select_related('municipio').all()
    return render(request, 'bonanza_inventario/bodegas/bodega_list.html', {'bodegas': bodegas})


@role_required('admin')
def crear_bodega(request):
    form = BodegaForm(request.POST or None)
    if form.is_valid():
        form.save()
        messages.success(request, 'Bodega creada exitosamente.')
        return redirect('inventario:lista_bodegas')
    return render(request, 'bonanza_inventario/form.html', {'form': form, 'titulo': 'Crear Bodega'})


@role_required('admin')
def editar_bodega(request, bodega_id):
    bodega = get_object_or_404(Bodega, id=bodega_id)
    form = BodegaForm(request.POST or None, instance=bodega)
    if form.is_valid():
        form.save()
        messages.success(request, 'Bodega actualizada correctamente.')
        return redirect('inventario:lista_bodegas')
    return render(request, 'bonanza_inventario/form.html', {'form': form, 'titulo': 'Editar Bodega'})


@role_required('admin')
def eliminar_bodega(request, bodega_id):
    bodega = get_object_or_404(Bodega, id=bodega_id)
    if request.method == 'POST':
        try:
            bodega.delete()
            messages.success(request, 'Bodega eliminada correctamente.')
        except ProtectedError:
            messages.error(
                request,
                'No se puede eliminar esta bodega porque tiene inventario o zonas asociadas.',
            )
        return redirect('inventario:lista_bodegas')
    return render(request, 'bonanza_inventario/bodegas/bodega_confirm_delete.html', {'bodega': bodega})


# --- Inventario por bodega ---
@role_required('admin', 'vendedor')
def inventario_bodega(request, bodega_id):
    bodega = get_object_or_404(Bodega, id=bodega_id)
    inventario = InventarioBodega.objects.filter(bodega=bodega).select_related('producto', 'producto__proveedor')
    return render(request, 'bonanza_inventario/inventario/inventario_bodega.html', {
        'bodega': bodega,
        'inventario': inventario,
    })


@role_required('admin')
def crear_inventario_bodega(request, bodega_id):
    bodega = get_object_or_404(Bodega, id=bodega_id)
    form = InventarioBodegaForm(request.POST or None)
    if form.is_valid():
        producto = form.cleaned_data['producto']
        if InventarioBodega.objects.filter(bodega=bodega, producto=producto).exists():
            form.add_error('producto', 'Este producto ya está registrado en el inventario de esta bodega.')
        else:
            try:
                with transaction.atomic():
                    inventario_item = form.save(commit=False)
                    inventario_item.bodega = bodega
                    inventario_item.save()
                    MovimientoInventario.objects.create(
                        bodega=bodega,
                        producto=producto,
                        tipo='entrada',
                        cantidad=inventario_item.cantidad,
                        stock_anterior=0,
                        stock_nuevo=inventario_item.cantidad,
                        usuario=request.user,
                        observacion='Registro inicial en bodega',
                    )
                messages.success(request, 'Inventario agregado correctamente.')
                return redirect('inventario:inventario_bodega', bodega_id=bodega.id)
            except IntegrityError:
                form.add_error('producto', 'Este producto ya está registrado en el inventario de esta bodega.')
    return render(request, 'bonanza_inventario/inventario/form_inventario.html', {'form': form, 'bodega': bodega})


@role_required('admin')
def editar_inventario_bodega(request, bodega_id, item_id):
    bodega = get_object_or_404(Bodega, id=bodega_id)
    item = get_object_or_404(InventarioBodega, id=item_id, bodega=bodega)
    stock_anterior = item.cantidad
    form = InventarioBodegaForm(request.POST or None, instance=item)
    if form.is_valid():
        producto = form.cleaned_data['producto']
        if InventarioBodega.objects.filter(bodega=bodega, producto=producto).exclude(pk=item.pk).exists():
            form.add_error('producto', 'Este producto ya existe en esta bodega.')
        else:
            with transaction.atomic():
                updated = form.save()
                if updated.cantidad != stock_anterior:
                    MovimientoInventario.objects.create(
                        bodega=bodega,
                        producto=updated.producto,
                        tipo='ajuste',
                        cantidad=abs(updated.cantidad - stock_anterior),
                        stock_anterior=stock_anterior,
                        stock_nuevo=updated.cantidad,
                        usuario=request.user,
                        observacion='Edición manual de inventario en bodega',
                    )
            messages.success(request, 'Inventario actualizado correctamente.')
            return redirect('inventario:inventario_bodega', bodega_id=bodega.id)
    return render(request, 'bonanza_inventario/inventario/form_inventario.html', {'form': form, 'bodega': bodega})


@role_required('admin')
def eliminar_inventario_bodega(request, bodega_id, item_id):
    bodega = get_object_or_404(Bodega, id=bodega_id)
    item = get_object_or_404(InventarioBodega, id=item_id, bodega=bodega)
    if request.method == 'POST':
        try:
            item.delete()
            messages.success(request, 'Inventario eliminado correctamente.')
        except ProtectedError:
            messages.error(request, 'No se puede eliminar este registro de inventario.')
        return redirect('inventario:inventario_bodega', bodega_id=bodega.id)
    return render(
        request,
        'bonanza_inventario/inventario/inventario_confirm_delete.html',
        {'item': item, 'bodega': bodega},
    )


# --- Movimientos de Inventario ---
@role_required('admin')
def lista_movimientos(request):
    movimientos = MovimientoInventario.objects.select_related('bodega', 'producto', 'usuario', 'venta').all()
    bodega_id = request.GET.get('bodega')
    tipo = request.GET.get('tipo')

    if bodega_id:
        movimientos = movimientos.filter(bodega_id=bodega_id)
    if tipo:
        movimientos = movimientos.filter(tipo=tipo)

    return render(request, 'bonanza_inventario/movimientos/movimiento_list.html', {
        'movimientos': movimientos[:300],
        'bodegas': Bodega.objects.all(),
        'tipos': MovimientoInventario.TIPO_CHOICES,
        'bodega_filtro': bodega_id or '',
        'tipo_filtro': tipo or '',
    })


@role_required('admin')
def registrar_movimiento(request):
    initial = {}
    if request.GET.get('bodega'):
        initial['bodega'] = request.GET.get('bodega')
    form = MovimientoInventarioForm(request.POST or None, initial=initial)

    if request.method == 'POST' and form.is_valid():
        operacion = form.cleaned_data['operacion']
        bodega = form.cleaned_data['bodega']
        bodega_destino = form.cleaned_data.get('bodega_destino')
        producto = form.cleaned_data['producto']
        cantidad = form.cleaned_data['cantidad']
        observacion = form.cleaned_data.get('observacion', '')

        try:
            if operacion == 'entrada':
                registrar_entrada(bodega, producto, cantidad, usuario=request.user, observacion=observacion)
                messages.success(request, f'Entrada de {cantidad} unidad(es) de {producto.nombre} registrada en {bodega.nombre}.')
            elif operacion == 'ajuste':
                registrar_ajuste(bodega, producto, cantidad, usuario=request.user, observacion=observacion)
                messages.success(request, f'Stock de {producto.nombre} en {bodega.nombre} ajustado a {cantidad}.')
            elif operacion == 'traslado':
                trasladar_stock(
                    bodega, bodega_destino, producto, cantidad, usuario=request.user, observacion=observacion
                )
                messages.success(
                    request,
                    f'Traslado de {cantidad} unidad(es) de {producto.nombre} desde {bodega.nombre} hacia {bodega_destino.nombre} completado.',
                )
            return redirect('inventario:lista_movimientos')
        except ValueError as exc:
            form.add_error(None, str(exc))

    return render(request, 'bonanza_inventario/movimientos/movimiento_form.html', {'form': form})
