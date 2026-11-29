"""
python manage.py cargar_demo

Crea datos de ejemplo para desarrollo local. Las contraseñas NO están en el
código: se leen desde variables de entorno o se generan aleatoriamente y se
muestran una sola vez por consola.
"""
import os
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from inventario.models import Bodega, Editorial, Perfil, Producto, Rol, Stock


class Command(BaseCommand):
    help = "Carga datos de demostración (solo desarrollo)."

    def handle(self, *args, **options):
        # ES3-C7: el comando creaba cuentas con contraseñas impresas en consola incluso con
        # DEBUG=False (producción). Ahora solo funciona en desarrollo.
        if not settings.DEBUG:
            raise CommandError("cargar_demo solo puede ejecutarse con DJANGO_DEBUG=1 (desarrollo local).")
        User = get_user_model()
        for username, rol, var in [("jefe.bodega", Rol.JEFE_BODEGA, "DEMO_PASS_JEFE"),
                                   ("bodeguero.uno", Rol.BODEGUERO, "DEMO_PASS_BODEGUERO")]:
            if User.objects.filter(username=username).exists():
                continue
            clave = os.environ.get(var) or secrets.token_urlsafe(16)
            try:
                validate_password(clave, User(username=username))  # ES3-C7: misma política que el resto
            except ValidationError as error:
                raise CommandError(f"{var} no cumple la política de contraseñas: {' '.join(error.messages)}")
            user = User.objects.create_user(username=username, password=clave)
            Perfil.objects.create(usuario=user, rol=rol)
            origen = "variable de entorno" if os.environ.get(var) else f"generada: {clave}"
            self.stdout.write(f"Usuario {username} ({rol}) creado. Contraseña {origen}")

        editorial, _ = Editorial.objects.get_or_create(nombre="Editorial Universitaria")
        producto, _ = Producto.objects.get_or_create(
            codigo="9789561212343", defaults={"titulo": "Antología poética", "tipo": "LIBRO", "editorial": editorial})
        b1, _ = Bodega.objects.get_or_create(codigo="BOD-001", defaults={"nombre": "Casa Matriz"})
        Bodega.objects.get_or_create(codigo="BOD-002", defaults={"nombre": "Sucursal Centro"})
        Stock.objects.get_or_create(bodega=b1, producto=producto, defaults={"cantidad": 100})
        self.stdout.write(self.style.SUCCESS("Datos de demostración cargados."))
