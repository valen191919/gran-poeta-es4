"""
Trazabilidad (sección 3.3 del informe): quién hizo qué, cuándo, desde dónde y con
qué resultado, SIN almacenar secretos (contraseñas, tokens, cookies).
"""
import hashlib
import hmac
import logging
import re

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

logger = logging.getLogger("auditoria")

CLAVES_SENSIBLES = {"password", "contrasena", "contraseña", "token", "secret", "csrfmiddlewaretoken",
                    "sessionid", "authorization", "api_key"}
# ES3-C1: cubre "clave=valor" y "'clave': 'valor'" (repr de diccionarios), con o sin comillas.
RE_SECRETO = re.compile(
    r"(?i)(password|contrase(?:ñ|n)a|token|secret(?:_key)?|sessionid|api_key|authorization)"
    r"(['\"]?\s*[=:]\s*['\"]?)([^\s&,;'\"}]+)"
)


def limpiar_detalle(detalle: dict) -> dict:
    """Elimina claves sensibles y trunca valores largos antes de persistir/registrar."""
    limpio = {}
    for clave, valor in (detalle or {}).items():
        if str(clave).lower() in CLAVES_SENSIBLES:
            limpio[clave] = "***"
        elif isinstance(valor, str):
            limpio[clave] = valor[:200]
        else:
            limpio[clave] = valor
    return limpio


class FiltroDatosSensibles(logging.Filter):
    """Filtro de logging que enmascara secretos que pudieran colarse en un mensaje."""

    def filter(self, record: logging.LogRecord) -> bool:
        # ES3-C1: antes solo se limpiaba record.msg (la plantilla "accion=%s ..."), pero los valores
        # reales viajan en record.args y se interpolaban DESPUÉS del filtro, sin enmascarar.
        # Ahora se interpola primero el mensaje completo, se enmascara y se eliminan los args.
        try:
            mensaje = record.getMessage()
        except Exception:  # args incompatibles con la plantilla: se usa el texto base
            mensaje = str(record.msg)
        record.msg = RE_SECRETO.sub(r"\1\2***", mensaje)
        record.args = None
        return True


def clave_usuario(username) -> str:
    """
    Valor con que se registra (y se cuenta para el bloqueo) un intento de inicio de sesión.
    Si la cuenta existe se guarda su nombre; si no, un seudónimo estable. Así nunca se persiste
    texto arbitrario que pudiera ser una contraseña escrita por error en el campo de usuario.
    """
    username = str(username or "").strip().lower()
    Usuario = get_user_model()
    if username and Usuario.objects.filter(**{Usuario.USERNAME_FIELD: username}).exists():
        return username[:30]
    huella = hmac.new(settings.SECRET_KEY.encode(), username.encode(), hashlib.sha256).hexdigest()[:10]
    return f"desconocido:{huella}"


def obtener_ip(request):
    if request is None:
        return None
    # Solo REMOTE_ADDR: X-Forwarded-For puede ser falsificado si no hay proxy de confianza.
    return request.META.get("REMOTE_ADDR")


def registrar_evento(accion: str, *, usuario=None, usuario_texto: str = "", request=None,
                     resultado: str = "OK", **detalle):
    from .models import RegistroAuditoria  # import diferido para evitar ciclos

    if usuario is not None and getattr(usuario, "is_authenticated", False):
        usuario_texto = usuario.get_username()
    else:
        usuario = None
    detalle = limpiar_detalle(detalle)
    registro = RegistroAuditoria.objects.create(
        usuario=usuario, usuario_texto=(usuario_texto or "")[:30], accion=accion,
        resultado=resultado, ip=obtener_ip(request), detalle=detalle,
    )
    logger.info("accion=%s usuario=%s resultado=%s detalle=%s", accion, registro.usuario_texto or "-",
                resultado, detalle)
    return registro


def registrar_login_rechazado(username_bruto, request=None, motivo="formato_invalido"):
    """
    ES3-C5: los intentos con un nombre de usuario de formato inválido se rechazaban en el
    formulario ANTES de llegar al backend, por lo que no quedaban en la bitácora ni contaban
    para el bloqueo. Se registran con el mismo seudónimo HMAC (nunca el texto ingresado).
    """
    return registrar_evento("LOGIN_FALLIDO", usuario_texto=clave_usuario(username_bruto),
                            request=request, resultado="ERROR", motivo=motivo)


@receiver(user_logged_in)
def _login_ok(sender, request, user, **kwargs):
    registrar_evento("LOGIN", usuario=user, request=request)


@receiver(user_login_failed)
def _login_fallido(sender, credentials, request=None, **kwargs):
    # 'credentials' ya viene depurado por Django; además solo se guarda el usuario (ver clave_usuario).
    registrar_evento("LOGIN_FALLIDO", usuario_texto=clave_usuario(credentials.get("username", "")),
                     request=request, resultado="ERROR")


@receiver(user_logged_out)
def _logout(sender, request, user, **kwargs):
    if user is not None:
        registrar_evento("LOGOUT", usuario=user, request=request)
