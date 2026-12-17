from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import JsonResponse
from django.shortcuts import render


def get_empleado_vinculado(user):
    if not user or not user.is_authenticated:
        return None
    try:
        return user.empleado
    except Exception:
        return None


def get_user_role(user):
    """
    Determina el rol efectivo del usuario:
    - superuser / staff -> 'admin'
    - usuario con Empleado vinculado activo -> 'vendedor' o 'cobrador'
    - usuario con Empleado vinculado inactivo -> 'inactivo'
    - usuario autenticado sin Empleado vinculado -> 'admin'
    """
    if not user or not user.is_authenticated:
        return None
    if user.is_superuser or user.is_staff:
        return 'admin'
    empleado = get_empleado_vinculado(user)
    if empleado is not None:
        return empleado.tipo if empleado.activo else 'inactivo'
    return 'admin'


def _forbidden_response(request, allowed_roles):
    if request.path.startswith('/ventas/api/') or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'success': False, 'error': 'No tienes permisos para esta acción.'}, status=403)
    return render(
        request,
        '403.html',
        {
            'allowed_roles': allowed_roles,
            'current_role': get_user_role(request.user),
        },
        status=403,
    )


def role_required(*allowed_roles):
    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            role = get_user_role(request.user)
            if role not in allowed_roles:
                return _forbidden_response(request, allowed_roles)
            return view_func(request, *args, **kwargs)

        return _wrapped_view

    return decorator


class RoleRequiredMixin(LoginRequiredMixin):
    allowed_roles = ('admin',)

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        role = get_user_role(request.user)
        if role not in self.allowed_roles:
            return _forbidden_response(request, self.allowed_roles)
        return super().dispatch(request, *args, **kwargs)
