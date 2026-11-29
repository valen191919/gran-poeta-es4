"""
python manage.py emitir_token_api <usuario> [--dias N]

ES4-C1: emite un token de API para un usuario con rol. El token se muestra UNA sola vez y en la
base de datos solo queda su huella SHA-256. Se emite por consola del servidor (no por la web),
para no exponer un endpoint que canjee contraseñas por tokens.
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from inventario.auditoria import registrar_evento
from inventario.models import TokenApi
from inventario.permisos import rol_de


class Command(BaseCommand):
    help = "Emite un token de API (se muestra una sola vez)."

    def add_arguments(self, parser):
        parser.add_argument("usuario")
        parser.add_argument("--dias", type=int, default=7)

    def handle(self, *args, usuario, dias, **options):
        if not 1 <= dias <= settings.API_TOKEN_DIAS_MAX:
            raise CommandError(f"--dias debe estar entre 1 y {settings.API_TOKEN_DIAS_MAX}.")
        try:
            user = get_user_model().objects.get(username=usuario, is_active=True)
        except get_user_model().DoesNotExist:
            raise CommandError("El usuario no existe o está inactivo.") from None
        if rol_de(user) is None:
            raise CommandError("El usuario no tiene un rol asignado; la API no le permitiría operar.")
        token, registro = TokenApi.emitir(user, dias)
        registrar_evento("API_TOKEN_EMITIDO", usuario_texto="sistema", afectado=user.get_username(),
                         prefijo=registro.prefijo, dias=dias)
        self.stdout.write(self.style.WARNING("Token (cópielo ahora; no se volverá a mostrar):"))
        self.stdout.write(token)
        self.stdout.write(f"Vence: {registro.expira:%Y-%m-%d %H:%M} UTC")
