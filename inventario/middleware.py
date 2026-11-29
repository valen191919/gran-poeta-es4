"""
Cabeceras de protección de datos en el navegador (aporte de la ES3, integrado en la versión fusionada).

ES3-C8: Content-Security-Policy restrictiva: solo recursos del propio origen (la interfaz usa una
        hoja de estilos propia servida con WhiteNoise, sin CDN de terceros). Es una segunda barrera
        ante un XSS que eludiera el autoescape de las plantillas.
ES3-C9: las respuestas a usuarios autenticados no se guardan en la caché del navegador ni de
        proxies, para que un informe no quede visible con el botón "atrás" tras cerrar sesión.

Corrección de la fusión: la excepción del panel de administración (que usa estilos en línea) se
calcula desde settings.ADMIN_URL. Antes estaba fija en "/admin/", de modo que al cambiar la ruta
con DJANGO_ADMIN_URL el panel recibía una CSP que no soporta.
"""
from django.conf import settings
from django.utils.cache import add_never_cache_headers


class CabecerasSeguridadMiddleware:
    CSP = ("default-src 'self'; base-uri 'self'; form-action 'self'; "
           "frame-ancestors 'none'; object-src 'none'")

    def __init__(self, get_response):
        self.get_response = get_response

    @staticmethod
    def es_ruta_admin(path: str) -> bool:
        return path.startswith("/" + settings.ADMIN_URL)

    def __call__(self, request):
        response = self.get_response(request)
        if request.user.is_authenticated:
            add_never_cache_headers(response)
        if not self.es_ruta_admin(request.path):
            response.setdefault("Content-Security-Policy", self.CSP)
        return response
