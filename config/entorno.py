"""
ES3-C7: utilidades de configuración segura (sin dependencias externas).

Se implementa un lector mínimo de .env en lugar de agregar python-dotenv: menos superficie de
cadena de suministro para una función de pocas líneas. Las variables ya definidas en el sistema
operativo SIEMPRE tienen prioridad sobre el archivo (útil en servidores y en CI).
"""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

MIN_LARGO_SECRET_KEY = 50
MIN_CARACTERES_DISTINTOS = 5


def cargar_env(ruta: Path, entorno=None) -> list[str]:
    """Carga KEY=VALOR desde un archivo .env sin sobrescribir variables existentes."""
    entorno = os.environ if entorno is None else entorno
    cargadas = []
    if not ruta.is_file():
        return cargadas
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        clave, valor = clave.strip(), valor.strip().strip('"').strip("'")
        if clave and valor and clave not in entorno:
            entorno[clave] = valor
            cargadas.append(clave)
    return cargadas


def validar_secret_key(clave: str | None, *, debug: bool, pruebas: bool) -> str:
    """
    Exige una SECRET_KEY robusta fuera de desarrollo. La SECRET_KEY firma las sesiones y es la
    clave del HMAC que seudonimiza usuarios en la bitácora: una clave débil ("prueba") permitiría
    falsificar sesiones y revertir seudónimos por fuerza bruta.
    """
    if not clave:
        if debug or pruebas:
            return "solo-desarrollo-" + os.urandom(32).hex()  # efímera, nunca versionada
        raise ImproperlyConfigured("Defina la variable de entorno DJANGO_SECRET_KEY.")
    debil = len(clave) < MIN_LARGO_SECRET_KEY or len(set(clave)) < MIN_CARACTERES_DISTINTOS
    if debil and not (debug or pruebas):
        raise ImproperlyConfigured(
            f"DJANGO_SECRET_KEY es débil: use al menos {MIN_LARGO_SECRET_KEY} caracteres aleatorios "
            "(python -c \"import secrets; print(secrets.token_urlsafe(64))\").")
    return clave
