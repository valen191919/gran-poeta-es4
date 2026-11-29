"""
python manage.py demo_validaciones

Ejecuta los validadores con casos válidos, inválidos y de borde e imprime una
tabla de resultados (evidencia para la sección 5.2 del informe).
"""
from datetime import date

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand

from inventario import validators as v

HOY = date(2026, 10, 14)

CASOS = [
    # (entrada, función, argumentos, tipo de caso)
    ("usuario", v.validar_nombre_usuario, ("lucas.tirado",), "válido"),
    ("usuario", v.validar_nombre_usuario, ("admin' OR '1'='1",), "inválido"),
    ("usuario", v.validar_nombre_usuario, ("abcd",), "borde (4)"),
    ("usuario", v.validar_nombre_usuario, ("abc",), "borde (3)"),
    ("ISBN-13", v.validar_isbn13, ("978-956-12-1234-3",), "válido"),
    ("ISBN-13", v.validar_isbn13, ("9789561212345",), "inválido"),
    ("ISBN-13", v.validar_isbn13, ("978956121234",), "borde (12)"),
    ("ISSN", v.validar_issn, ("0317-8471",), "válido"),
    ("tipo", v.validar_tipo_producto, ("revista",), "válido"),
    ("tipo", v.validar_tipo_producto, ("COMIC",), "inválido"),
    ("descripción", v.validar_descripcion, ("Novela chilena del siglo XX.",), "válido"),
    ("descripción", v.validar_descripcion, ("<script>alert(1)</script>",), "inválido"),
    ("descripción", v.validar_descripcion, ("a" * 500,), "borde (500)"),
    ("descripción", v.validar_descripcion, ("a" * 501,), "borde (501)"),
    ("cód. bodega", v.validar_codigo_bodega, ("bod-001",), "válido"),
    ("cód. bodega", v.validar_codigo_bodega, ("BOD-1",), "inválido"),
    ("cantidad", v.validar_cantidad, ("25",), "válido"),
    ("cantidad", v.validar_cantidad, ("-5",), "inválido"),
    ("cantidad", v.validar_cantidad, ("2.5",), "inválido"),
    ("cantidad", v.validar_cantidad, ("1e3",), "inválido"),
    ("cantidad", v.validar_cantidad, ("0",), "borde (0)"),
    ("cantidad", v.validar_cantidad, ("1",), "borde (1)"),
    ("cantidad", v.validar_cantidad, ("10000",), "borde (máx)"),
    ("cantidad", v.validar_cantidad, ("10001",), "borde (máx+1)"),
    ("stock", v.validar_stock_suficiente, (10, 10), "borde (=stock)"),
    ("stock", v.validar_stock_suficiente, (11, 10), "inválido"),
    ("bodegas", v.validar_bodegas_distintas, (1, 1), "inválido"),
    ("fechas", lambda d, h: v.validar_rango_fechas(d, h, HOY), ("2026-09-01", "2026-09-30"), "válido"),
    ("fechas", lambda d, h: v.validar_rango_fechas(d, h, HOY), ("2026-02-30", "2026-03-01"), "inválido"),
    ("fechas", lambda d, h: v.validar_rango_fechas(d, h, HOY), ("2026-10-01", "2026-09-01"), "inválido"),
    ("fechas", lambda d, h: v.validar_rango_fechas(d, h, HOY), ("2026-10-14", "2026-10-14"), "borde (hoy)"),
    ("fechas", lambda d, h: v.validar_rango_fechas(d, h, HOY), ("2026-10-14", "2026-10-15"), "borde (futuro)"),
]


class Command(BaseCommand):
    help = "Demuestra los validadores con casos válidos, inválidos y de borde."

    def handle(self, *args, **options):
        fila = "{:<12} {:<15} {:<30} {:<10} {}"
        self.stdout.write(fila.format("ENTRADA", "CASO", "VALOR", "RESULTADO", "CÓDIGO / VALOR LIMPIO"))
        self.stdout.write("-" * 100)
        for entrada, funcion, args, tipo in CASOS:
            mostrado = " | ".join(str(a) for a in args)
            mostrado = mostrado if len(mostrado) <= 28 else mostrado[:25] + "..."
            try:
                limpio = funcion(*args)
                if limpio is None:
                    detalle = "regla cumplida"
                elif isinstance(limpio, tuple):
                    detalle = " a ".join(f.isoformat() for f in limpio)
                else:
                    detalle = str(limpio)[:30]
                resultado = "ACEPTA"
            except ValidationError as e:
                resultado, detalle = "RECHAZA", e.code
            self.stdout.write(fila.format(entrada, tipo, mostrado, resultado, detalle))
