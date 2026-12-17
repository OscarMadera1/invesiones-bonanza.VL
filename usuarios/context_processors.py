from .permissions import get_empleado_vinculado, get_user_role


def user_role(request):
    user = getattr(request, 'user', None)
    return {
        'user_role': get_user_role(user),
        'user_empleado': get_empleado_vinculado(user),
    }
