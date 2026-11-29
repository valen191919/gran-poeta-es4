"""
Autorización del lado servidor por rol (HU-01, HU-04, HU-05, HU-07, HU-08).
Ocultar un botón en la interfaz NO es un control: cada vista y cada servicio
verifica el rol antes de operar (principio de mínimo privilegio).
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import Rol


def rol_de(usuario):
    perfil = getattr(usuario, "perfil", None)
    return perfil.rol if perfil else None


def exigir_rol(usuario, *roles, request=None):
    """Uso en servicios: lanza PermissionDenied si el usuario no tiene un rol permitido."""
    if not getattr(usuario, "is_authenticated", False) or rol_de(usuario) not in roles:
        from .auditoria import registrar_evento

        registrar_evento("ACCESO_DENEGADO", usuario=usuario, request=request, resultado="ERROR",
                         rol_requerido=",".join(roles), ruta=getattr(request, "path", ""))
        raise PermissionDenied("No tiene permisos para realizar esta acción.")


def rol_requerido(*roles):
    """Uso en vistas: @rol_requerido(Rol.JEFE_BODEGA)"""
    def decorador(vista):
        @login_required
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            exigir_rol(request.user, *roles, request=request)
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador


solo_jefe = rol_requerido(Rol.JEFE_BODEGA)
solo_bodeguero = rol_requerido(Rol.BODEGUERO)
