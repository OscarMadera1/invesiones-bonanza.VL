from django.contrib import messages
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render

from usuarios.permissions import role_required
from .forms import ProveedorForm
from .models import Proveedor


@role_required('admin')
def lista_provedores(request):
    proveedores = Proveedor.objects.all()
    return render(request, 'bonanza_proveedores/proveedor_list.html', {'proveedores': proveedores})


@role_required('admin')
def crear_proveedor(request):
    if request.method == 'POST':
        form = ProveedorForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Proveedor creado correctamente.")
            return redirect('proveedores:lista_proveedores')
    else:
        form = ProveedorForm()
    return render(request, 'bonanza_proveedores/proveedor_form.html', {'form': form, 'titulo': 'Crear proveedor'})


@role_required('admin')
def editar_proveedor(request, proveedor_id):
    proveedor = get_object_or_404(Proveedor, id=proveedor_id)
    if request.method == 'POST':
        form = ProveedorForm(request.POST, instance=proveedor)
        if form.is_valid():
            form.save()
            messages.success(request, "Proveedor actualizado correctamente.")
            return redirect('proveedores:lista_proveedores')
    else:
        form = ProveedorForm(instance=proveedor)
    return render(request, 'bonanza_proveedores/proveedor_form.html', {'form': form, 'titulo': 'Editar Proveedor'})


@role_required('admin')
def eliminar_proveedor(request, proveedor_id):
    proveedor = get_object_or_404(Proveedor, id=proveedor_id)
    if request.method == 'POST':
        try:
            proveedor.delete()
            messages.success(request, "Proveedor eliminado correctamente.")
        except ProtectedError:
            messages.error(request, "No se puede eliminar este proveedor porque tiene productos asociados.")
        return redirect('proveedores:lista_proveedores')
    return render(request, 'bonanza_proveedores/proveedor_confirm_delete.html', {'proveedor': proveedor})
