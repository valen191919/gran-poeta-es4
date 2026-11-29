"""
Pruebas de la Evaluación Sumativa 4 (criterios 3.1.2 y 3.1.5.2): API JSON /api/v1/.
Cada grupo cubre un control: acceso válido e inválido, restricción por rol, rechazo de entradas
incorrectas o maliciosas y protección de la credencial.

    python manage.py test inventario.tests.test_es4_api -v 2
"""
import json
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from inventario.models import (Bodega, Editorial, Perfil, Producto, RegistroAuditoria, Rol, Stock,
                               TokenApi)

Usuario = get_user_model()
ISBN = "9789561212343"


class BaseApi(TestCase):
    def setUp(self):
        self.jefe = Usuario.objects.create_user("jefe.bodega", password="Clave-Segura-2026!")
        Perfil.objects.create(usuario=self.jefe, rol=Rol.JEFE_BODEGA)
        self.bodeguero = Usuario.objects.create_user("bodeguero.uno", password="Clave-Segura-2026!")
        Perfil.objects.create(usuario=self.bodeguero, rol=Rol.BODEGUERO)
        self.b1 = Bodega.objects.create(codigo="BOD-001", nombre="Central")
        self.b2 = Bodega.objects.create(codigo="BOD-002", nombre="Norte")
        editorial = Editorial.objects.create(nombre="Editorial Prueba")
        self.producto = Producto.objects.create(codigo=ISBN, titulo="Libro de prueba", tipo="LIBRO",
                                                editorial=editorial)
        Stock.objects.create(bodega=self.b1, producto=self.producto, cantidad=10)
        self.token_jefe, _ = TokenApi.emitir(self.jefe, dias=7)
        self.token_bodeguero, self.registro_bodeguero = TokenApi.emitir(self.bodeguero, dias=7)

    def get_stock(self, token=None, bodega="BOD-001", **extra):
        if token:
            extra["HTTP_AUTHORIZATION"] = f"Bearer {token}"
        return self.client.get("/api/v1/stock/", {"bodega": bodega}, **extra)

    def post_mov(self, cuerpo, token=None, content_type="application/json"):
        extra = {"HTTP_AUTHORIZATION": f"Bearer {token or self.token_bodeguero}"}
        datos = cuerpo if isinstance(cuerpo, (str, bytes)) else json.dumps(cuerpo)
        return self.client.post("/api/v1/movimientos/", datos, content_type=content_type, **extra)

    def cuerpo_valido(self, cantidad=3):
        return {"origen": "BOD-001", "destino": "BOD-002", "items": [{"producto": ISBN, "cantidad": cantidad}]}


# ---------------------------------------------------------------------------------------------
class AutenticacionApiTests(BaseApi):
    """Acceso válido e inválido."""

    def test_token_valido_obtiene_stock(self):
        r = self.get_stock(self.token_jefe)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["existencias"][0], {"producto": ISBN, "titulo": "Libro de prueba", "cantidad": 10})

    def test_rechazo_sin_token(self):
        r = self.get_stock()
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r["WWW-Authenticate"], 'Bearer realm="api"')

    def test_rechazo_token_inventado(self):
        self.assertEqual(self.get_stock("gp_" + "A" * 43).status_code, 401)

    def test_rechazo_token_vencido(self):
        TokenApi.objects.filter(usuario=self.jefe).update(expira=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.get_stock(self.token_jefe).status_code, 401)

    def test_rechazo_token_revocado(self):
        TokenApi.objects.filter(usuario=self.jefe).update(revocado=True)
        self.assertEqual(self.get_stock(self.token_jefe).status_code, 401)

    def test_rechazo_usuario_desactivado(self):
        Usuario.objects.filter(pk=self.jefe.pk).update(is_active=False)
        self.assertEqual(self.get_stock(self.token_jefe).status_code, 401)

    def test_rechazo_sesion_de_navegador_sin_token(self):
        # La cookie de sesión no sirve en la API: evita CSRF desde otro sitio.
        self.client.force_login(self.bodeguero)
        r = self.client.post("/api/v1/movimientos/", json.dumps(self.cuerpo_valido()),
                             content_type="application/json")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(Stock.objects.get(bodega=self.b1).cantidad, 10)

    def test_intento_rechazado_queda_auditado_sin_el_token(self):
        token_falso = "gp_" + "Z" * 43
        self.get_stock(token_falso)
        evento = RegistroAuditoria.objects.get(accion="API_TOKEN_RECHAZADO")
        self.assertEqual(evento.detalle["prefijo"], token_falso[:10])
        self.assertNotIn(token_falso, json.dumps(evento.detalle))


# ---------------------------------------------------------------------------------------------
class AutorizacionApiTests(BaseApi):
    """Restricción por rol: solo el Bodeguero registra movimientos."""

    def test_bodeguero_registra_movimiento(self):
        r = self.post_mov(self.cuerpo_valido(3))
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Stock.objects.get(bodega=self.b1).cantidad, 7)
        self.assertEqual(Stock.objects.get(bodega=self.b2).cantidad, 3)
        self.assertTrue(RegistroAuditoria.objects.filter(accion="MOVIMIENTO_CREADO", usuario=self.bodeguero).exists())

    def test_rechazo_jefe_no_registra_movimientos(self):
        r = self.post_mov(self.cuerpo_valido(), token=self.token_jefe)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json(), {"error": "sin_permiso"})
        self.assertEqual(Stock.objects.get(bodega=self.b1).cantidad, 10)
        self.assertTrue(RegistroAuditoria.objects.filter(accion="ACCESO_DENEGADO", usuario=self.jefe).exists())

    def test_rechazo_usuario_sin_rol(self):
        sin_rol = Usuario.objects.create_user("sin.rol", password="Clave-Segura-2026!")
        token, _ = TokenApi.emitir(sin_rol, dias=1)
        self.assertEqual(self.get_stock(token).status_code, 403)


# ---------------------------------------------------------------------------------------------
class ValidacionApiTests(BaseApi):
    """Rechazo de entradas incorrectas o maliciosas, sin modificar datos."""

    def assert_rechazo(self, respuesta, status=400):
        self.assertEqual(respuesta.status_code, status)
        self.assertEqual(Stock.objects.get(bodega=self.b1).cantidad, 10)
        self.assertNotIn("Traceback", respuesta.content.decode())

    def test_rechazo_inyeccion_sql_en_parametro(self):
        self.assert_rechazo(self.get_stock(self.token_jefe, bodega="BOD-001' OR '1'='1"))

    def test_rechazo_cantidad_negativa_decimal_y_texto(self):
        for cantidad in (-5, 2.5, "1e3", True, "<script>"):
            with self.subTest(cantidad=cantidad):
                self.assert_rechazo(self.post_mov(self.cuerpo_valido(cantidad)))

    def test_rechazo_stock_insuficiente(self):
        self.assert_rechazo(self.post_mov(self.cuerpo_valido(11)))

    def test_rechazo_json_malformado(self):
        self.assert_rechazo(self.post_mov('{"origen": "BOD-001", '))

    def test_rechazo_tipo_de_contenido(self):
        self.assert_rechazo(self.post_mov("origen=BOD-001", content_type="text/plain"), status=415)

    def test_rechazo_cuerpo_demasiado_grande(self):
        cuerpo = self.cuerpo_valido()
        cuerpo["relleno"] = "x" * 5000
        self.assert_rechazo(self.post_mov(cuerpo), status=413)

    def test_rechazo_codigo_de_producto_malicioso(self):
        cuerpo = {"origen": "BOD-001", "destino": "BOD-002",
                  "items": [{"producto": "1; DROP TABLE inventario_stock;--", "cantidad": 1}]}
        self.assert_rechazo(self.post_mov(cuerpo))

    def test_rechazo_metodo_no_permitido(self):
        r = self.client.delete("/api/v1/stock/", HTTP_AUTHORIZATION=f"Bearer {self.token_jefe}")
        self.assertEqual(r.status_code, 405)


# ---------------------------------------------------------------------------------------------
class ProteccionCredencialApiTests(BaseApi):
    """Protección de datos y credenciales."""

    def test_token_se_guarda_solo_como_huella(self):
        registro = self.registro_bodeguero
        self.assertEqual(len(registro.huella), 64)
        self.assertNotEqual(registro.huella, self.token_bodeguero)
        self.assertFalse(TokenApi.objects.filter(huella__contains=self.token_bodeguero[3:]).exists())

    def test_respuesta_no_se_guarda_en_cache(self):
        self.assertIn("no-store", self.get_stock(self.token_jefe)["Cache-Control"])

    @override_settings(API_LIMITE_POR_MINUTO=5)
    def test_rechazo_exceso_de_solicitudes(self):
        codigos = [self.get_stock(self.token_jefe).status_code for _ in range(6)]
        self.assertEqual(codigos, [200] * 5 + [429])
        self.assertTrue(RegistroAuditoria.objects.filter(accion="API_LIMITE_EXCEDIDO").exists())

    def test_comando_emite_y_revoca_token(self):
        salida = StringIO()
        call_command("emitir_token_api", "bodeguero.uno", "--dias", "1", stdout=salida)
        token = [linea for linea in salida.getvalue().splitlines() if linea.startswith("gp_")][0]
        self.assertEqual(self.get_stock(token).status_code, 200)
        call_command("revocar_token_api", token[:10], stdout=StringIO())
        self.assertEqual(self.get_stock(token).status_code, 401)

    def test_rechazo_emitir_token_con_vigencia_excesiva_o_sin_rol(self):
        with self.assertRaises(CommandError):
            call_command("emitir_token_api", "bodeguero.uno", "--dias", "365", stdout=StringIO())
        Usuario.objects.create_user("sin.rol", password="Clave-Segura-2026!")
        with self.assertRaises(CommandError):
            call_command("emitir_token_api", "sin.rol", stdout=StringIO())
