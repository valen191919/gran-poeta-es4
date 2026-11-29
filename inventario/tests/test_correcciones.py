"""
Pruebas de las correcciones posteriores a la primera revisión:
  * códigos ISBN/ISSN con guiones desde el formulario,
  * saltos de línea CRLF enviados por el navegador,
  * la bitácora no guarda texto arbitrario escrito en el campo "usuario",
  * inmutabilidad de movimientos y bitácora también frente a update()/delete() masivos,
  * flujo completo de las vistas (producto, bodega, movimiento con previsualización, informe).
"""
from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from inventario import validators as v
from inventario.auditoria import clave_usuario
from inventario.forms import InformeMovimientosForm, MovimientoForm, ProductoForm
from inventario.models import (Bodega, DetalleMovimiento, Editorial, Movimiento, Perfil, Producto,
                               RegistroAuditoria, Rol, Stock)

CLAVE = "Clave-Segura-2026!"
ISBN = "9789561212343"
ISBN_CON_GUIONES = "978-956-12-1234-3"


def crear_usuario(username, rol=None, **extra):
    user = get_user_model().objects.create_user(username=username, password=CLAVE, **extra)
    if rol:
        Perfil.objects.create(usuario=user, rol=rol)
    return user


class ProductoFormTests(TestCase):
    def setUp(self):
        self.editorial = Editorial.objects.create(nombre="Editorial Universitaria")

    def datos(self, **extra):
        base = {"tipo": "LIBRO", "codigo": ISBN, "titulo": "Antología poética",
                "descripcion": "", "editorial": self.editorial.pk}
        base.update(extra)
        return base

    def test_isbn_con_guiones_se_acepta_y_se_guarda_normalizado(self):
        form = ProductoForm(self.datos(codigo=ISBN_CON_GUIONES))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().codigo, ISBN)

    def test_issn_de_revista_con_guion(self):
        form = ProductoForm(self.datos(tipo="REVISTA", codigo="0317-8471"))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().codigo, "03178471")

    def test_codigo_duplicado_se_rechaza_aunque_cambie_el_formato(self):
        ProductoForm(self.datos()).save()
        form = ProductoForm(self.datos(codigo=ISBN_CON_GUIONES))
        self.assertFalse(form.is_valid())
        self.assertIn("codigo", form.errors)

    def test_codigo_invalido_y_demasiado_largo(self):
        self.assertIn("codigo", ProductoForm(self.datos(codigo="978-956-12-1234-5")).errors)  # verificador
        self.assertIn("codigo", ProductoForm(self.datos(codigo="9" * 21)).errors)             # longitud
        self.assertIn("codigo", ProductoForm(self.datos(tipo="REVISTA", codigo=ISBN)).errors)  # ISBN en revista

    def test_editorial_obligatoria(self):
        self.assertIn("editorial", ProductoForm(self.datos(editorial="")).errors)

    def test_descripcion_multilinea_del_navegador(self):
        form = ProductoForm(self.datos(descripcion="Primera línea\r\nSegunda línea"))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().descripcion, "Primera línea\nSegunda línea")


class SaltosDeLineaTests(SimpleTestCase):
    def test_crlf_y_cr_se_normalizan(self):
        self.assertEqual(v.validar_descripcion("a\r\nb"), "a\nb")
        self.assertEqual(v.validar_descripcion("a\rb"), "a\nb")

    def test_control_real_sigue_rechazado(self):
        with self.assertRaises(ValidationError) as ctx:
            v.validar_descripcion("a\x00b")
        self.assertEqual(ctx.exception.code, "caracter_control")

    def test_titulo_no_admite_saltos(self):
        with self.assertRaises(ValidationError) as ctx:
            v.validar_titulo("Dos\r\nlíneas")
        self.assertEqual(ctx.exception.code, "caracter_control")


class BitacoraLoginTests(TestCase):
    def setUp(self):
        self.jefe = crear_usuario("jefe.bodega", Rol.JEFE_BODEGA)

    def login(self, username, password="mala"):
        return self.client.post(reverse("login"), {"username": username, "password": password})

    def test_texto_arbitrario_no_se_guarda_como_usuario(self):
        # Una contraseña escrita por error en el campo usuario cumple el patrón de usuario válido.
        self.login("ClaveSegura.2026")
        registro = RegistroAuditoria.objects.get(accion="LOGIN_FALLIDO")
        self.assertTrue(registro.usuario_texto.startswith("desconocido:"))
        self.assertNotIn("clavesegura", registro.usuario_texto)

    def test_usuario_existente_si_se_registra_por_nombre(self):
        self.login("jefe.bodega")
        self.assertEqual(RegistroAuditoria.objects.get(accion="LOGIN_FALLIDO").usuario_texto, "jefe.bodega")

    def test_clave_usuario_es_estable_y_distingue_nombres(self):
        self.assertEqual(clave_usuario(" Fantasma.Uno "), clave_usuario("fantasma.uno"))
        self.assertNotEqual(clave_usuario("fantasma.uno"), clave_usuario("fantasma.dos"))
        self.assertLessEqual(len(clave_usuario("x" * 500)), 30)

    def test_bloqueo_tambien_aplica_a_nombres_inexistentes(self):
        for _ in range(5):
            self.login("fantasma.uno")
        self.assertEqual(RegistroAuditoria.objects.filter(accion="LOGIN_FALLIDO").count(), 5)
        self.assertEqual(RegistroAuditoria.objects.values("usuario_texto").distinct().count(), 1)

    def test_superusuario_sin_perfil_solo_opera_el_panel(self):
        crear_usuario("root.admin", is_staff=True, is_superuser=True)
        self.assertEqual(self.login("root.admin", CLAVE).status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)
        for vista in ("producto_crear", "bodega_crear", "movimiento_nuevo", "informe_movimientos"):
            with self.subTest(vista=vista):
                self.assertEqual(self.client.get(reverse(vista)).status_code, 403)


class InmutabilidadTests(TestCase):
    def setUp(self):
        self.user = crear_usuario("bodeguero.uno", Rol.BODEGUERO)
        self.b1 = Bodega.objects.create(codigo="BOD-001", nombre="Casa Matriz")
        self.b2 = Bodega.objects.create(codigo="BOD-002", nombre="Sucursal")
        editorial = Editorial.objects.create(nombre="Ed")
        self.libro = Producto.objects.create(codigo=ISBN, titulo="Libro", tipo="LIBRO", editorial=editorial)
        self.mov = Movimiento.objects.create(origen=self.b1, destino=self.b2, usuario=self.user)
        self.detalle = DetalleMovimiento.objects.create(movimiento=self.mov, producto=self.libro, cantidad=3)

    def assertInmutable(self, funcion):
        with self.assertRaises(ValidationError) as ctx:
            funcion()
        self.assertEqual(ctx.exception.code, "inmutable")

    def test_movimiento_no_se_edita_ni_se_borra(self):
        self.mov.destino = self.b1
        self.assertInmutable(self.mov.save)
        self.assertInmutable(self.mov.delete)
        self.assertInmutable(lambda: Movimiento.objects.update(destino=self.b1))
        self.assertInmutable(lambda: Movimiento.objects.all().delete())

    def test_detalle_no_se_edita_ni_se_borra(self):
        self.detalle.cantidad = 99
        self.assertInmutable(self.detalle.save)
        self.assertInmutable(self.detalle.delete)
        self.assertInmutable(lambda: DetalleMovimiento.objects.update(cantidad=99))
        self.assertEqual(DetalleMovimiento.objects.get().cantidad, 3)

    def test_bitacora_no_admite_update_ni_delete_masivo(self):
        RegistroAuditoria.objects.create(accion="PRUEBA", usuario_texto="x")
        self.assertInmutable(lambda: RegistroAuditoria.objects.update(accion="ALTERADO"))
        self.assertInmutable(lambda: RegistroAuditoria.objects.all().delete())
        self.assertFalse(RegistroAuditoria.objects.filter(accion="ALTERADO").exists())

    def test_borrar_usuario_no_rompe_la_bitacora(self):
        # La FK usa SET_NULL: el registro se conserva con el nombre en texto.
        otro = crear_usuario("temporal.uno", Rol.BODEGUERO)
        RegistroAuditoria.objects.create(accion="PRUEBA", usuario=otro, usuario_texto="temporal.uno")
        otro.delete()
        registro = RegistroAuditoria.objects.get(accion="PRUEBA")
        self.assertIsNone(registro.usuario)
        self.assertEqual(registro.usuario_texto, "temporal.uno")


class FormulariosTests(TestCase):
    def setUp(self):
        self.b1 = Bodega.objects.create(codigo="BOD-001", nombre="Casa Matriz")
        self.b2 = Bodega.objects.create(codigo="BOD-002", nombre="Sucursal")
        editorial = Editorial.objects.create(nombre="Ed")
        self.libro = Producto.objects.create(codigo=ISBN, titulo="Libro", tipo="LIBRO", editorial=editorial)

    def datos(self, **extra):
        base = {"origen": self.b1.pk, "destino": self.b2.pk, "producto": self.libro.pk, "cantidad": "4"}
        base.update(extra)
        return base

    def test_movimiento_valido_convierte_cantidad_a_entero(self):
        form = MovimientoForm(self.datos())
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["cantidad"], 4)

    def test_movimiento_cantidades_invalidas(self):
        for cantidad in ("0", "-5", "2.5", "1e3", "10001", "", "abc"):
            with self.subTest(cantidad=cantidad):
                self.assertIn("cantidad", MovimientoForm(self.datos(cantidad=cantidad)).errors)

    def test_movimiento_misma_bodega(self):
        self.assertIn("destino", MovimientoForm(self.datos(destino=self.b1.pk)).errors)

    def test_informe_rango_valido_e_invalido(self):
        ok = InformeMovimientosForm({"desde": "2026-09-01", "hasta": "2026-09-30"})
        self.assertTrue(ok.is_valid(), ok.errors)
        self.assertEqual(ok.cleaned_data["desde"], date(2026, 9, 1))
        for desde, hasta in (("2026-02-30", "2026-03-01"), ("2026-10-01", "2026-09-01"), ("' OR 1=1", "x")):
            with self.subTest(desde=desde):
                self.assertFalse(InformeMovimientosForm({"desde": desde, "hasta": hasta}).is_valid())


class FlujoVistasTests(TestCase):
    """Flujo de punta a punta por la interfaz, como lo usaría cada perfil."""

    def setUp(self):
        self.jefe = crear_usuario("jefe.bodega", Rol.JEFE_BODEGA)
        self.bodeguero = crear_usuario("bodeguero.uno", Rol.BODEGUERO)
        self.editorial = Editorial.objects.create(nombre="Editorial Universitaria")

    def test_jefe_crea_bodega_y_producto_con_guiones(self):
        self.client.force_login(self.jefe)
        r = self.client.post(reverse("bodega_crear"), {"codigo": "bod-010", "nombre": "Bodega Norte"})
        self.assertRedirects(r, reverse("bodega_crear"))
        r = self.client.post(reverse("producto_crear"), {
            "tipo": "LIBRO", "codigo": ISBN_CON_GUIONES, "titulo": "Antología poética",
            "descripcion": "Línea uno\r\nLínea dos", "editorial": self.editorial.pk})
        self.assertRedirects(r, reverse("producto_crear"))
        self.assertTrue(Bodega.objects.filter(codigo="BOD-010").exists())
        self.assertTrue(Producto.objects.filter(codigo=ISBN).exists())
        self.assertTrue(RegistroAuditoria.objects.filter(accion="PRODUCTO_CREADO").exists())
        self.assertTrue(RegistroAuditoria.objects.filter(accion="BODEGA_CREADA").exists())

    def test_bodeguero_previsualiza_y_luego_confirma(self):
        b1 = Bodega.objects.create(codigo="BOD-001", nombre="Casa Matriz")
        b2 = Bodega.objects.create(codigo="BOD-002", nombre="Sucursal")
        libro = Producto.objects.create(codigo=ISBN, titulo="Libro", tipo="LIBRO", editorial=self.editorial)
        Stock.objects.create(bodega=b1, producto=libro, cantidad=10)
        datos = {"origen": b1.pk, "destino": b2.pk, "producto": libro.pk, "cantidad": "4"}
        self.client.force_login(self.bodeguero)

        previa = self.client.post(reverse("movimiento_nuevo"), datos)  # sin "confirmar": solo previsualiza
        self.assertEqual(previa.status_code, 200)
        self.assertEqual(Movimiento.objects.count(), 0)
        self.assertEqual(Stock.objects.get(bodega=b1).cantidad, 10)

        r = self.client.post(reverse("movimiento_nuevo"), {**datos, "confirmar": "1"})
        self.assertRedirects(r, reverse("movimiento_nuevo"))
        self.assertEqual(Stock.objects.get(bodega=b1).cantidad, 6)
        self.assertEqual(Stock.objects.get(bodega=b2).cantidad, 4)
        movimiento = Movimiento.objects.get()
        evento = RegistroAuditoria.objects.get(accion="MOVIMIENTO_CREADO")
        self.assertEqual(evento.ip, "127.0.0.1")  # por la vista sí queda la IP de origen
        self.assertEqual(evento.detalle["movimiento"], str(movimiento.id))

    def test_movimiento_sobre_el_stock_se_rechaza_por_la_vista(self):
        b1 = Bodega.objects.create(codigo="BOD-001", nombre="Casa Matriz")
        b2 = Bodega.objects.create(codigo="BOD-002", nombre="Sucursal")
        libro = Producto.objects.create(codigo=ISBN, titulo="Libro", tipo="LIBRO", editorial=self.editorial)
        Stock.objects.create(bodega=b1, producto=libro, cantidad=10)
        self.client.force_login(self.bodeguero)
        r = self.client.post(reverse("movimiento_nuevo"), {
            "origen": b1.pk, "destino": b2.pk, "producto": libro.pk, "cantidad": "11", "confirmar": "1"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Movimiento.objects.count(), 0)
        self.assertEqual(Stock.objects.get(bodega=b1).cantidad, 10)
        self.assertTrue(RegistroAuditoria.objects.filter(accion="MOVIMIENTO_RECHAZADO").exists())

    def test_jefe_consulta_informe_y_queda_registrado(self):
        self.client.force_login(self.jefe)
        hoy = date.today().isoformat()
        r = self.client.get(reverse("informe_movimientos"), {"desde": hoy, "hasta": hoy})
        self.assertEqual(r.status_code, 200)
        evento = RegistroAuditoria.objects.get(accion="INFORME_MOVIMIENTOS")
        self.assertEqual(evento.detalle, {"desde": hoy, "hasta": hoy})
