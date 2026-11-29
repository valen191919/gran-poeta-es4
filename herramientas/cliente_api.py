"""
ES4-C2: cliente de referencia que CONSUME la API de forma segura (modelo para la app móvil).

Controles del lado consumidor:
  * El token se lee de una variable de entorno (GP_API_TOKEN): nunca se escribe en el código
    ni se pasa como argumento (quedaría en el historial de la terminal).
  * Solo HTTPS, salvo localhost en desarrollo. La verificación de certificados TLS es la del
    sistema y no se desactiva.
  * Tiempo de espera de 10 s y tamaño máximo de respuesta (evita colgarse con un servidor hostil).
  * Se valida el tipo de contenido y la estructura de la respuesta antes de usarla.

Uso:
    set GP_API_URL=http://127.0.0.1:8000          (PowerShell: $env:GP_API_URL="...")
    set GP_API_TOKEN=gp_...
    python herramientas/cliente_api.py BOD-001
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

MAX_RESPUESTA = 1_000_000
HOSTS_LOCALES = {"127.0.0.1", "localhost"}


def url_segura(base: str) -> str:
    partes = urllib.parse.urlsplit(base)
    if partes.scheme != "https" and not (partes.scheme == "http" and partes.hostname in HOSTS_LOCALES):
        raise SystemExit("Solo se permite HTTPS (http únicamente para localhost en desarrollo).")
    return base.rstrip("/")


def consultar_stock(base: str, token: str, bodega: str) -> dict:
    url = f"{url_segura(base)}/api/v1/stock/?" + urllib.parse.urlencode({"bodega": bodega})
    peticion = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}",
                                                    "Accept": "application/json"})
    try:
        # B310 revisado: el esquema ya se validó en url_segura() (solo https, o http a localhost).
        with urllib.request.urlopen(peticion, timeout=10) as respuesta:  # nosec B310
            if not respuesta.headers.get_content_type() == "application/json":
                raise SystemExit("Respuesta inesperada: no es JSON.")
            datos = json.loads(respuesta.read(MAX_RESPUESTA + 1)[:MAX_RESPUESTA])
    except urllib.error.HTTPError as e:
        raise SystemExit(f"La API respondió {e.code}: {e.read(500).decode('utf-8', 'replace')}") from None
    except urllib.error.URLError as e:
        raise SystemExit(f"No se pudo conectar: {e.reason}") from None
    if not isinstance(datos.get("existencias"), list):
        raise SystemExit("Respuesta con estructura inválida.")
    return datos


def main():
    token = os.environ.get("GP_API_TOKEN")
    if not token:
        raise SystemExit("Defina la variable de entorno GP_API_TOKEN.")
    base = os.environ.get("GP_API_URL", "http://127.0.0.1:8000")
    bodega = sys.argv[1] if len(sys.argv) > 1 else "BOD-001"
    datos = consultar_stock(base, token, bodega)
    print(f"Bodega {datos['bodega']}: {len(datos['existencias'])} productos")
    for fila in datos["existencias"]:
        print(f"  {fila['producto']}  {fila['cantidad']:>5}  {fila['titulo']}")


if __name__ == "__main__":
    main()
