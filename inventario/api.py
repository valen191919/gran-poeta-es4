"""
ES4-C1: API JSON del sistema (/api/v1/), pensada para la app móvil de bodega prevista.

Controles, en el orden en que se aplican a cada solicitud:
  1. Autenticación por token Bearer (TokenApi): sin token, token inválido, vencido o revocado -> 401.
     La API NO acepta la cookie de sesión del navegador, por lo que no es vulnerable a CSRF.
  2. Límite de solicitudes por token (API_LIMITE_POR_MINUTO) -> 429.
  3. Autorización por rol con los mismos servicios que la interfaz web -> 403.
  4. Validación de entradas con los validadores del proyecto (tipo, formato, tamaño) -> 400/413/415.
  5. Respuestas sin datos internos: los errores son códigos genéricos, nunca trazas ni SQL.
Toda decisión de seguridad queda en la bitácora inmutable (sin el token: solo su prefijo).
"""
import json
import re
from functools import wraps

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from . import services
from . import validators as v
from .auditoria import registrar_evento
from .models import Bodega, Producto, Rol, Stock, TokenApi
from .permisos import exigir_rol

RE_CODIGO_PRODUCTO = re.compile(r"^[0-9]{7}[0-9X]$|^[0-9]{13}$")  # ISSN (8) o ISBN-13
MAX_ITEMS = 20


def error(status, codigo):
    return JsonResponse({"error": codigo}, status=status)


def _token_de(request):
    cabecera = request.headers.get("Authorization", "")
    tipo, _, token = cabecera.partition(" ")
    return token.strip() if tipo == "Bearer" else ""


def api_autenticada(*roles):
    """Decorador de vistas de API: token Bearer + límite de tasa + rol."""
    def decorador(vista):
        @csrf_exempt  # sin cookies de sesión no hay CSRF: la credencial viaja en la cabecera
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            token = _token_de(request)
            registro = TokenApi.autenticar(token)
            if registro is None:
                prefijo = token[:10] if token.startswith(TokenApi.PREFIJO_TOKEN) else "ausente_o_malformado"
                registrar_evento("API_TOKEN_RECHAZADO", usuario_texto="api", request=request,
                                 resultado="ERROR", prefijo=prefijo, ruta=request.path)
                respuesta = error(401, "no_autenticado")
                respuesta["WWW-Authenticate"] = 'Bearer realm="api"'
                return respuesta

            ventana = timezone.now().strftime("%Y%m%d%H%M")
            clave = f"api-tasa:{registro.huella[:16]}:{ventana}"
            cache.add(clave, 0, timeout=70)
            if cache.incr(clave) > settings.API_LIMITE_POR_MINUTO:
                registrar_evento("API_LIMITE_EXCEDIDO", usuario=registro.usuario, request=request,
                                 resultado="ERROR", prefijo=registro.prefijo)
                return error(429, "demasiadas_solicitudes")

            request.user = registro.usuario
            try:
                exigir_rol(request.user, *roles, request=request)
                return vista(request, *args, **kwargs)
            except PermissionDenied:
                return error(403, "sin_permiso")
        return envoltura
    return decorador


@require_http_methods(["GET"])
@api_autenticada(Rol.JEFE_BODEGA, Rol.BODEGUERO)
def stock(request):
    """GET /api/v1/stock/?bodega=BOD-001 -> existencias de una bodega activa."""
    try:
        codigo = v.validar_codigo_bodega(request.GET.get("bodega"))
        bodega = Bodega.objects.get(codigo=codigo, activa=True)
    except (ValidationError, Bodega.DoesNotExist):
        return error(400, "bodega_invalida")
    filas = (Stock.objects.filter(bodega=bodega).select_related("producto")
             .order_by("producto__titulo").values_list("producto__codigo", "producto__titulo", "cantidad"))
    registrar_evento("API_CONSULTA_STOCK", usuario=request.user, request=request, bodega=bodega.codigo)
    return JsonResponse({"bodega": bodega.codigo,
                         "existencias": [{"producto": c, "titulo": t, "cantidad": n} for c, t, n in filas]})


@require_http_methods(["POST"])
@api_autenticada(Rol.BODEGUERO)
def movimientos(request):
    """
    POST /api/v1/movimientos/  (solo Bodeguero)
    {"origen": "BOD-001", "destino": "BOD-002", "items": [{"producto": "9789561212343", "cantidad": 3}]}
    """
    if request.content_type != "application/json":
        return error(415, "se_requiere_json")
    if len(request.body) > settings.API_MAX_CUERPO_BYTES:
        return error(413, "cuerpo_demasiado_grande")
    try:
        datos = json.loads(request.body)
        if not isinstance(datos, dict) or not isinstance(datos.get("items"), list):
            raise ValueError
        origen = Bodega.objects.get(codigo=v.validar_codigo_bodega(datos.get("origen")))
        destino = Bodega.objects.get(codigo=v.validar_codigo_bodega(datos.get("destino")))
        if not 1 <= len(datos["items"]) <= MAX_ITEMS:
            raise ValueError
        items = []
        for item in datos["items"]:
            codigo = item.get("producto") if isinstance(item, dict) else None
            if not isinstance(codigo, str) or not RE_CODIGO_PRODUCTO.match(codigo):
                raise ValueError
            producto = Producto.objects.get(codigo=codigo)
            items.append((producto.pk, item.get("cantidad")))
    except (ValueError, ValidationError, Bodega.DoesNotExist, Producto.DoesNotExist):
        return error(400, "solicitud_invalida")

    try:
        mov = services.registrar_movimiento(request.user, origen.pk, destino.pk, items, request)
    except ValidationError as e:
        return error(400, e.code or "solicitud_invalida")
    return JsonResponse({"id": str(mov.id), "origen": origen.codigo, "destino": destino.codigo,
                         "lineas": len(items)}, status=201)
