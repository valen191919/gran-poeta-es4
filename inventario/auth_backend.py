"""
Backend de autenticación con bloqueo temporal por intentos fallidos (HU-01).
Mitiga fuerza bruta / credential stuffing (OWASP A07:2021).
"""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import ValidationError
from django.utils import timezone

from .auditoria import clave_usuario, obtener_ip
from .validators import validar_nombre_usuario, validar_password_ingresada


def usuario_bloqueado(username: str, ip: str | None = None) -> bool:
    """
    ES3-C6: antes el bloqueo contaba solo por usuario, de modo que cualquier tercero podía
    dejar fuera al Jefe de Bodega con 5 intentos (denegación de servicio por bloqueo).
    Ahora se aplican tres umbrales dentro de la ventana:
      1. usuario + IP  (BLOQUEO_MAX_INTENTOS, 5): fuerza bruta desde un origen.
      2. usuario global (BLOQUEO_MAX_INTENTOS_USUARIO, 20): fuerza bruta distribuida.
      3. IP global      (BLOQUEO_MAX_INTENTOS_IP, 20): rociado de contraseñas (password spraying).
    """
    from .models import RegistroAuditoria

    desde = timezone.now() - timedelta(minutes=settings.BLOQUEO_VENTANA_MINUTOS)
    fallidos = RegistroAuditoria.objects.filter(accion="LOGIN_FALLIDO", fecha__gte=desde)
    por_usuario = fallidos.filter(usuario_texto=clave_usuario(username))
    if ip is None:
        return por_usuario.count() >= settings.BLOQUEO_MAX_INTENTOS
    return (
        por_usuario.filter(ip=ip).count() >= settings.BLOQUEO_MAX_INTENTOS
        or por_usuario.count() >= settings.BLOQUEO_MAX_INTENTOS_USUARIO
        or fallidos.filter(ip=ip).count() >= settings.BLOQUEO_MAX_INTENTOS_IP
    )


class BackendConBloqueo(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        try:
            username = validar_nombre_usuario(username)
            validar_password_ingresada(password)
        except ValidationError:
            return None  # mensaje genérico: no se revela qué dato falló
        if usuario_bloqueado(username, obtener_ip(request)):
            return None
        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user is not None and not hasattr(user, "perfil") and not user.is_superuser:
            return None  # usuario sin rol asignado no puede operar
        return user
