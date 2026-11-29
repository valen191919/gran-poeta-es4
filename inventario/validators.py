"""
Validadores reutilizables de datos de entrada (criterios 2.1.3.5 y 2.1.3.6).

Estrategia:
  1. Lista blanca (allowlist): se define qué SÍ es válido; todo lo demás se rechaza.
  2. Orden de validación: tipo -> normalización -> longitud -> formato -> rango /
     valores permitidos -> reglas semánticas o de negocio.
  3. Cada función es pura, no depende de la vista ni del formulario, y lanza
     ``ValidationError`` con un ``code`` estable que las pruebas verifican.
  4. Los mensajes de error no revelan detalles internos (no se muestran trazas,
     nombres de tablas ni el valor recibido cuando podría ser malicioso).

Las mismas funciones se usan desde formularios (forms.py), servicios
(services.py) y modelos (models.py), de modo que la regla vive en un único lugar.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Iterable

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

# ---------------------------------------------------------------------------
# Constantes de dominio (valores permitidos)
# ---------------------------------------------------------------------------
TIPOS_PRODUCTO = ("LIBRO", "REVISTA", "ENCICLOPEDIA")

RE_USUARIO = re.compile(r"^[a-z][a-z0-9._]{3,29}$")
RE_CODIGO_BODEGA = re.compile(r"^BOD-\d{3}$")
RE_ISBN13 = re.compile(r"^97[89]\d{10}$")
RE_ISSN = re.compile(r"^\d{7}[\dX]$")
# Títulos y nombres: letras (incluye tildes y ñ), números, espacios y puntuación básica.
RE_TEXTO_SEGURO = re.compile(r"^[\w\s.,;:¡!¿?()'\"&\-/#°ºª]+$", re.UNICODE)
RE_ETIQUETA_HTML = re.compile(r"<[^>]*>|javascript:|on\w+\s*=", re.IGNORECASE)


def _texto(valor, campo: str) -> str:
    """Valida tipo y normaliza: str, NFC, sin espacios extremos ni caracteres de control."""
    if valor is None:
        raise ValidationError(f"El campo {campo} es obligatorio.", code="requerido")
    if not isinstance(valor, str):
        raise ValidationError(f"El campo {campo} debe ser texto.", code="tipo_invalido")
    # Los navegadores envían los saltos de línea de un <textarea> como CRLF: se unifican a LF
    # antes de revisar caracteres de control (si no, una descripción multilínea se rechazaría).
    valor = unicodedata.normalize("NFC", valor).replace("\r\n", "\n").replace("\r", "\n").strip()
    if any(unicodedata.category(c) == "Cc" and c not in "\n\t" for c in valor):
        raise ValidationError(f"El campo {campo} contiene caracteres no permitidos.", code="caracter_control")
    return valor


def validar_texto(valor, campo: str, *, min_len: int, max_len: int,
                  patron: re.Pattern | None = None, permitir_saltos: bool = False) -> str:
    """Validador genérico de texto reutilizado por los validadores específicos."""
    valor = _texto(valor, campo)
    if not permitir_saltos and ("\n" in valor or "\t" in valor):
        raise ValidationError(f"El campo {campo} no admite saltos de línea.", code="caracter_control")
    if len(valor) < min_len:
        raise ValidationError(f"El campo {campo} debe tener al menos {min_len} caracteres.", code="muy_corto")
    if len(valor) > max_len:
        raise ValidationError(f"El campo {campo} admite como máximo {max_len} caracteres.", code="muy_largo")
    if patron is not None and not patron.fullmatch(valor):
        raise ValidationError(f"El campo {campo} tiene un formato no válido.", code="formato_invalido")
    return valor


# ---------------------------------------------------------------------------
# HU-01 Autenticación
# ---------------------------------------------------------------------------
def validar_nombre_usuario(valor) -> str:
    """4-30 caracteres, minúsculas, dígitos, punto o guion bajo; inicia con letra."""
    valor = _texto(valor, "usuario").lower()
    return validar_texto(valor, "usuario", min_len=4, max_len=30, patron=RE_USUARIO)


def validar_password_ingresada(valor) -> str:
    """Solo para el formulario de login: tipo y longitud (no se registra ni se normaliza)."""
    if not isinstance(valor, str) or not valor:
        raise ValidationError("Debe ingresar la contraseña.", code="requerido")
    if len(valor) > 128:  # evita abuso del algoritmo de hash con entradas enormes
        raise ValidationError("Credenciales no válidas.", code="muy_largo")
    return valor


# ---------------------------------------------------------------------------
# HU-03 Productos
# ---------------------------------------------------------------------------
def validar_tipo_producto(valor) -> str:
    valor = _texto(valor, "tipo de producto").upper()
    if valor not in TIPOS_PRODUCTO:
        raise ValidationError("Tipo de producto no permitido.", code="valor_no_permitido")
    return valor


def _limpiar_codigo(valor, campo: str) -> str:
    valor = _texto(valor, campo).upper()
    return valor.replace("-", "").replace(" ", "")


def validar_isbn13(valor) -> str:
    """Formato 978/979 + 10 dígitos y dígito verificador (validación semántica)."""
    codigo = _limpiar_codigo(valor, "ISBN")
    if len(codigo) != 13:
        raise ValidationError("El ISBN debe tener 13 dígitos.", code="longitud_invalida")
    if not RE_ISBN13.fullmatch(codigo):
        raise ValidationError("El ISBN debe ser numérico y comenzar con 978 o 979.", code="formato_invalido")
    suma = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(codigo[:12]))
    if (10 - suma % 10) % 10 != int(codigo[12]):
        raise ValidationError("El dígito verificador del ISBN no es válido.", code="verificador_invalido")
    return codigo


def validar_issn(valor) -> str:
    """ISSN (revistas): 8 caracteres, el último puede ser X; módulo 11."""
    codigo = _limpiar_codigo(valor, "ISSN")
    if len(codigo) != 8:
        raise ValidationError("El ISSN debe tener 8 caracteres.", code="longitud_invalida")
    if not RE_ISSN.fullmatch(codigo):
        raise ValidationError("El ISSN tiene un formato no válido.", code="formato_invalido")
    suma = sum(int(d) * (8 - i) for i, d in enumerate(codigo[:7]))
    esperado = (11 - suma % 11) % 11
    esperado_txt = "X" if esperado == 10 else str(esperado)
    if codigo[7] != esperado_txt:
        raise ValidationError("El dígito verificador del ISSN no es válido.", code="verificador_invalido")
    return codigo


def validar_codigo_producto(codigo, tipo) -> str:
    """Regla de negocio: libros y enciclopedias usan ISBN-13; revistas usan ISSN."""
    tipo = validar_tipo_producto(tipo)
    return validar_issn(codigo) if tipo == "REVISTA" else validar_isbn13(codigo)


def validar_titulo(valor) -> str:
    return validar_texto(valor, "título", min_len=2, max_len=150, patron=RE_TEXTO_SEGURO)


def validar_nombre_entidad(valor, campo: str = "nombre") -> str:
    """Editoriales, autores y nombres de bodega."""
    return validar_texto(valor, campo, min_len=2, max_len=100, patron=RE_TEXTO_SEGURO)


def validar_descripcion(valor) -> str:
    """Descripción breve: opcional, máx. 500, sin etiquetas HTML ni manejadores JS."""
    if valor in (None, ""):
        return ""
    valor = validar_texto(valor, "descripción", min_len=0, max_len=500, permitir_saltos=True)
    if RE_ETIQUETA_HTML.search(valor):
        raise ValidationError("La descripción no admite etiquetas HTML ni código.", code="contenido_peligroso")
    return valor


# ---------------------------------------------------------------------------
# HU-04 Bodegas
# ---------------------------------------------------------------------------
def validar_codigo_bodega(valor) -> str:
    """Formato BOD-### (identificador único legible para el negocio)."""
    valor = _texto(valor, "código de bodega").upper()
    return validar_texto(valor, "código de bodega", min_len=7, max_len=7, patron=RE_CODIGO_BODEGA)


# ---------------------------------------------------------------------------
# HU-05 Movimientos
# ---------------------------------------------------------------------------
def validar_cantidad(valor) -> int:
    """Entero estricto entre 1 y MOVIMIENTO_MAX_CANTIDAD (rechaza bool, decimales y notación científica)."""
    maximo = settings.MOVIMIENTO_MAX_CANTIDAD
    if isinstance(valor, bool):
        raise ValidationError("La cantidad debe ser un número entero.", code="tipo_invalido")
    if isinstance(valor, str):
        texto = valor.strip()
        if not texto.isascii() or not texto.isdigit() or len(texto) > 6:
            raise ValidationError("La cantidad debe ser un número entero positivo.", code="tipo_invalido")
        valor = int(texto)
    elif not isinstance(valor, int):
        raise ValidationError("La cantidad debe ser un número entero.", code="tipo_invalido")
    if valor < 1:
        raise ValidationError("La cantidad debe ser mayor que cero.", code="fuera_de_rango")
    if valor > maximo:
        raise ValidationError(f"La cantidad máxima por línea es {maximo}.", code="fuera_de_rango")
    return valor


def validar_bodegas_distintas(origen_id, destino_id) -> None:
    if origen_id is None or destino_id is None:
        raise ValidationError("Debe indicar bodega de origen y de destino.", code="requerido")
    if origen_id == destino_id:
        raise ValidationError("La bodega de origen y destino deben ser distintas.", code="misma_bodega")


def validar_stock_suficiente(cantidad: int, disponible: int) -> None:
    """Regla de negocio HU-05: no se puede mover más de lo que existe en origen."""
    if cantidad > disponible:
        raise ValidationError("La cantidad solicitada supera el stock disponible en la bodega de origen.",
                              code="stock_insuficiente")


def validar_items_movimiento(items: Iterable) -> list[tuple[int, int]]:
    """Lista de (producto_id, cantidad): 1..MAX_ITEMS líneas y sin productos repetidos."""
    items = list(items or [])
    if not items:
        raise ValidationError("El movimiento debe incluir al menos un producto.", code="requerido")
    if len(items) > settings.MOVIMIENTO_MAX_ITEMS:
        raise ValidationError(f"Un movimiento admite como máximo {settings.MOVIMIENTO_MAX_ITEMS} productos.",
                              code="fuera_de_rango")
    limpios, vistos = [], set()
    for producto_id, cantidad in items:
        if not isinstance(producto_id, int) or isinstance(producto_id, bool) or producto_id < 1:
            raise ValidationError("Producto no válido.", code="tipo_invalido")
        if producto_id in vistos:
            raise ValidationError("Un producto no puede repetirse en el mismo movimiento.", code="duplicado")
        vistos.add(producto_id)
        limpios.append((producto_id, validar_cantidad(cantidad)))
    return limpios


# ---------------------------------------------------------------------------
# HU-08 Informe de movimientos
# ---------------------------------------------------------------------------
def _fecha(valor, campo: str) -> date:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = _texto(valor, campo)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto):
        raise ValidationError(f"La {campo} debe tener formato AAAA-MM-DD.", code="formato_invalido")
    try:
        return datetime.strptime(texto, "%Y-%m-%d").date()
    except ValueError:
        raise ValidationError(f"La {campo} no es una fecha existente.", code="fecha_inexistente") from None


def validar_rango_fechas(desde, hasta, hoy: date | None = None) -> tuple[date, date]:
    """Formato ISO, fecha existente, desde <= hasta, sin fechas futuras y rango máximo configurable."""
    hoy = hoy or timezone.localdate()
    d, h = _fecha(desde, "fecha desde"), _fecha(hasta, "fecha hasta")
    if d > h:
        raise ValidationError("La fecha desde no puede ser posterior a la fecha hasta.", code="rango_invertido")
    if h > hoy:
        raise ValidationError("La fecha hasta no puede ser futura.", code="fecha_futura")
    if (h - d) > timedelta(days=settings.INFORME_MAX_DIAS - 1):
        raise ValidationError(f"El rango máximo del informe es de {settings.INFORME_MAX_DIAS} días.",
                              code="rango_excesivo")
    return d, h
