"""
python manage.py revocar_token_api <prefijo>

ES4-C1: revoca un token (por ejemplo, si se pierde el teléfono). Basta el prefijo que aparece en
la bitácora; el token completo nunca se almacena.
"""
from django.core.management.base import BaseCommand, CommandError

from inventario.auditoria import registrar_evento
from inventario.models import TokenApi


class Command(BaseCommand):
    help = "Revoca los tokens de API con el prefijo indicado."

    def add_arguments(self, parser):
        parser.add_argument("prefijo")

    def handle(self, *args, prefijo, **options):
        if not prefijo.startswith(TokenApi.PREFIJO_TOKEN) or len(prefijo) < 8:
            raise CommandError("Indique el prefijo completo que muestra la bitácora (ej.: gp_AbC1234).")
        n = TokenApi.objects.filter(prefijo=prefijo, revocado=False).update(revocado=True)
        if not n:
            raise CommandError("No hay tokens vigentes con ese prefijo.")
        registrar_evento("API_TOKEN_REVOCADO", usuario_texto="sistema", prefijo=prefijo, cantidad=n)
        self.stdout.write(self.style.SUCCESS(f"Tokens revocados: {n}"))
