from django.contrib import messages
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render

from usuarios.permissions import role_required
from .forms import EmpleadoForm
from .models import Empleado


@role_required('admin')
def lista_empleados(request):
    empleados = Empleado.objects.select_related('usuario').all()
    return render(request, 'bonanza_empleados/lista_empleados.html', {'empleados': empleados})


@role_required('admin')
def crear_empleado(request):
    form = EmpleadoForm(request.POST or None)
    if form.is_valid():
        form.save()
        messages.success(request, "Empleado creado correctamente.")
        return redirect('empleados:lista_empleados')
    return render(request, 'bonanza_empleados/form_empleado.html', {'form': form})


@role_required('admin')
def editar_empleado(request, empleado_id):
    empleado = get_object_or_404(Empleado, id=empleado_id)
    form = EmpleadoForm(request.POST or None, instance=empleado)
    if form.is_valid():
        form.save()
        messages.success(request, "Empleado actualizado correctamente.")
        return redirect('empleados:lista_empleados')
    return render(request, 'bonanza_empleados/form_empleado.html', {'form': form})


@role_required('admin')
def eliminar_empleado(request, empleado_id):
    empleado = get_object_or_404(Empleado, id=empleado_id)
    if request.method == 'POST':
        try:
            empleado.delete()
            messages.success(request, "Empleado eliminado correctamente.")
        except ProtectedError:
            messages.error(request, "No se puede eliminar este empleado porque tiene zonas, ventas o rutas asociadas.")
        return redirect('empleados:lista_empleados')
    return render(request, 'bonanza_empleados/confirmar_eliminar.html', {'obj': empleado})
