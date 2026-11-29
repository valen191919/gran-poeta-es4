"""Pruebas unitarias de validadores: casos válidos, inválidos y de borde (2.1.3.5 / 2.1.3.6)."""
from datetime import date

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from inventario import validators as v

HOY = date(2026, 10, 14)


class BaseValidador(SimpleTestCase):
    def assertRechaza(self, funcion, *args, code):
        with self.assertRaises(ValidationError) as ctx:
            funcion(*args)
        self.assertEqual(ctx.exception.code, code, f"{funcion.__name__}{args}")


class NombreUsuarioTests(BaseValidador):
    def test_validos(self):
        self.assertEqual(v.validar_nombre_usuario("  Lucas.Tirado "), "lucas.tirado")  # normaliza
        self.assertEqual(v.validar_nombre_usuario("vroldan_01"), "vroldan_01")

    def test_invalidos(self):
        self.assertRechaza(v.validar_nombre_usuario, "admin' OR '1'='1", code="formato_invalido")
        self.assertRechaza(v.validar_nombre_usuario, "1usuario", code="formato_invalido")
        self.assertRechaza(v.validar_nombre_usuario, None, code="requerido")
        self.assertRechaza(v.validar_nombre_usuario, 12345, code="tipo_invalido")
        self.assertRechaza(v.validar_nombre_usuario, "user\x00name", code="caracter_control")

    def test_bordes(self):
        self.assertEqual(v.validar_nombre_usuario("abcd"), "abcd")            # mínimo 4
        self.assertEqual(len(v.validar_nombre_usuario("a" * 30)), 30)         # máximo 30
        self.assertRechaza(v.validar_nombre_usuario, "abc", code="muy_corto")
        self.assertRechaza(v.validar_nombre_usuario, "a" * 31, code="muy_largo")

    def test_password_demasiado_larga(self):
        self.assertRechaza(v.validar_password_ingresada, "x" * 129, code="muy_largo")
        self.assertEqual(v.validar_password_ingresada("x" * 128), "x" * 128)


class CodigoProductoTests(BaseValidador):
    def test_isbn(self):
        self.assertEqual(v.validar_isbn13("978-956-12-1234-3"), "9789561212343")
        self.assertRechaza(v.validar_isbn13, "9789561212345", code="verificador_invalido")
        self.assertRechaza(v.validar_isbn13, "1234567890123", code="formato_invalido")
        self.assertRechaza(v.validar_isbn13, "97895612123A3", code="formato_invalido")
        self.assertRechaza(v.validar_isbn13, "978956121234", code="longitud_invalida")    # 12
        self.assertRechaza(v.validar_isbn13, "97895612123430", code="longitud_invalida")  # 14

    def test_issn(self):
        self.assertEqual(v.validar_issn("0317-8471"), "03178471")
        self.assertEqual(v.validar_issn("2434-561x"), "2434561X")  # dígito X permitido
        self.assertRechaza(v.validar_issn, "0317-8472", code="verificador_invalido")

    def test_regla_negocio_codigo_segun_tipo(self):
        self.assertEqual(v.validar_codigo_producto("0317-8471", "REVISTA"), "03178471")
        self.assertRechaza(v.validar_codigo_producto, "0317-8471", "LIBRO", code="longitud_invalida")
        self.assertRechaza(v.validar_codigo_producto, "9789561212343", "COMIC", code="valor_no_permitido")

    def test_tipo_producto(self):
        for tipo in ("libro", "REVISTA", " Enciclopedia "):
            self.assertIn(v.validar_tipo_producto(tipo), v.TIPOS_PRODUCTO)
        self.assertRechaza(v.validar_tipo_producto, "COMIC", code="valor_no_permitido")
        self.assertRechaza(v.validar_tipo_producto, "", code="valor_no_permitido")


class TextoLibreTests(BaseValidador):
    def test_descripcion(self):
        self.assertEqual(v.validar_descripcion(""), "")
        self.assertEqual(v.validar_descripcion("Novela de Neruda.\nEdición 2020."), "Novela de Neruda.\nEdición 2020.")
        self.assertRechaza(v.validar_descripcion, "<script>alert(1)</script>", code="contenido_peligroso")
        self.assertRechaza(v.validar_descripcion, "Ver javascript:alert(1)", code="contenido_peligroso")
        self.assertRechaza(v.validar_descripcion, "img onerror=alert(1)", code="contenido_peligroso")

    def test_descripcion_bordes(self):
        self.assertEqual(len(v.validar_descripcion("a" * 500)), 500)
        self.assertRechaza(v.validar_descripcion, "a" * 501, code="muy_largo")

    def test_titulo(self):
        self.assertEqual(v.validar_titulo("Cien años de soledad"), "Cien años de soledad")
        self.assertRechaza(v.validar_titulo, "Título <b>", code="formato_invalido")
        self.assertRechaza(v.validar_titulo, "A", code="muy_corto")
        self.assertRechaza(v.validar_titulo, "A" * 151, code="muy_largo")


class BodegaTests(BaseValidador):
    def test_codigo_bodega(self):
        self.assertEqual(v.validar_codigo_bodega("bod-001"), "BOD-001")
        self.assertEqual(v.validar_codigo_bodega("BOD-999"), "BOD-999")
        self.assertRechaza(v.validar_codigo_bodega, "BOD-1", code="muy_corto")
        self.assertRechaza(v.validar_codigo_bodega, "BOD-0001", code="muy_largo")
        self.assertRechaza(v.validar_codigo_bodega, "BOD_001", code="formato_invalido")


class CantidadTests(BaseValidador):
    def test_validos(self):
        self.assertEqual(v.validar_cantidad("25"), 25)
        self.assertEqual(v.validar_cantidad(25), 25)

    def test_invalidos(self):
        for valor in ("-5", "2.5", "1e3", "abc", "", " ", "１２", True, 2.0, None, "9999999"):
            with self.subTest(valor=valor):
                self.assertRechaza(v.validar_cantidad, valor, code="tipo_invalido")

    def test_bordes(self):
        self.assertEqual(v.validar_cantidad("1"), 1)
        self.assertEqual(v.validar_cantidad("10000"), 10000)
        self.assertRechaza(v.validar_cantidad, "0", code="fuera_de_rango")
        self.assertRechaza(v.validar_cantidad, "10001", code="fuera_de_rango")

    def test_stock(self):
        v.validar_stock_suficiente(10, 10)  # borde: mover exactamente todo el stock
        self.assertRechaza(v.validar_stock_suficiente, 11, 10, code="stock_insuficiente")

    def test_items(self):
        self.assertEqual(v.validar_items_movimiento([(1, "3"), (2, 4)]), [(1, 3), (2, 4)])
        self.assertRechaza(v.validar_items_movimiento, [], code="requerido")
        self.assertRechaza(v.validar_items_movimiento, [(1, 1), (1, 2)], code="duplicado")
        self.assertRechaza(v.validar_items_movimiento, [("1", 1)], code="tipo_invalido")
        self.assertEqual(len(v.validar_items_movimiento([(i, 1) for i in range(1, 51)])), 50)
        self.assertRechaza(v.validar_items_movimiento, [(i, 1) for i in range(1, 52)], code="fuera_de_rango")

    def test_bodegas_distintas(self):
        v.validar_bodegas_distintas(1, 2)
        self.assertRechaza(v.validar_bodegas_distintas, 1, 1, code="misma_bodega")
        self.assertRechaza(v.validar_bodegas_distintas, None, 2, code="requerido")


class RangoFechasTests(BaseValidador):
    def rango(self, d, h):
        return v.validar_rango_fechas(d, h, HOY)

    def test_valido(self):
        self.assertEqual(self.rango("2026-09-01", "2026-09-30"), (date(2026, 9, 1), date(2026, 9, 30)))

    def test_invalidos(self):
        self.assertRechaza(self.rango, "01-09-2026", "2026-09-30", code="formato_invalido")
        self.assertRechaza(self.rango, "2026-02-30", "2026-03-01", code="fecha_inexistente")
        self.assertRechaza(self.rango, "2026-10-01", "2026-09-01", code="rango_invertido")
        self.assertRechaza(self.rango, "2026-09-01'; DROP TABLE x;--", "2026-09-30", code="formato_invalido")

    def test_bordes(self):
        self.assertEqual(self.rango("2026-10-14", "2026-10-14")[0], HOY)              # mismo día = hoy
        self.assertRechaza(self.rango, "2026-10-14", "2026-10-15", code="fecha_futura")
        self.assertEqual(self.rango("2025-10-14", "2026-10-14")[0], date(2025, 10, 14))  # 366 días
        self.assertRechaza(self.rango, "2025-10-13", "2026-10-14", code="rango_excesivo")  # 367 días
