"""Pruebas de autenticación, autorización por rol, auditoría y manejo de secretos."""
import logging

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from inventario.auditoria import FiltroDatosSensibles, limpiar_detalle, registrar_evento
from inventario.models import Perfil, RegistroAuditoria, Rol

CLAVE = "Clave-Segura-2026!"


def crear_usuario(username, rol=None):
    user = get_user_model().objects.create_user(username=username, password=CLAVE)
    if rol:
        Perfil.objects.create(usuario=user, rol=rol)
    return user


class AutenticacionTests(TestCase):
    def setUp(self):
        self.jefe = crear_usuario("jefe.bodega", Rol.JEFE_BODEGA)

    def login(self, username, password):
        return self.client.post(reverse("login"), {"username": username, "password": password})

    def test_login_valido_redirige_y_audita(self):
        respuesta = self.login("jefe.bodega", CLAVE)
        self.assertRedirects(respuesta, reverse("inicio"))
        self.assertTrue(RegistroAuditoria.objects.filter(accion="LOGIN", usuario=self.jefe).exists())

    def test_login_invalido_mensaje_generico_y_sin_guardar_clave(self):
        respuesta = self.login("jefe.bodega", "clave-incorrecta")
        self.assertContains(respuesta, "Usuario o contraseña incorrectos")
        registro = RegistroAuditoria.objects.get(accion="LOGIN_FALLIDO")
        self.assertEqual(registro.usuario_texto, "jefe.bodega")
        self.assertNotIn("clave-incorrecta", str(registro.detalle))

    def test_inyeccion_en_usuario_es_rechazada(self):
        respuesta = self.login("admin' OR '1'='1", "x")
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    @override_settings(BLOQUEO_MAX_INTENTOS=5)
    def test_bloqueo_tras_5_intentos_fallidos(self):
        for _ in range(4):
            self.login("jefe.bodega", "mala")
        self.assertRedirects(self.login("jefe.bodega", CLAVE), reverse("inicio"))  # borde: 4 fallos aún permite
        self.client.logout()
        for _ in range(5):
            self.login("jefe.bodega", "mala")
        respuesta = self.login("jefe.bodega", CLAVE)  # clave correcta, pero cuenta bloqueada
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_usuario_sin_rol_no_puede_ingresar(self):
        crear_usuario("sin.rol")
        self.assertEqual(self.login("sin.rol", CLAVE).status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)


class AutorizacionTests(TestCase):
    def setUp(self):
        self.jefe = crear_usuario("jefe.bodega", Rol.JEFE_BODEGA)
        self.bodeguero = crear_usuario("bodeguero.uno", Rol.BODEGUERO)

    def test_anonimo_redirigido_a_login(self):
        respuesta = self.client.get(reverse("producto_crear"))
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(reverse("login"), respuesta.url)

    def test_matriz_rol_vista(self):
        casos = [
            (self.jefe, "producto_crear", 200), (self.jefe, "bodega_crear", 200),
            (self.jefe, "informe_movimientos", 200), (self.jefe, "movimiento_nuevo", 403),
            (self.bodeguero, "movimiento_nuevo", 200), (self.bodeguero, "producto_crear", 403),
            (self.bodeguero, "bodega_crear", 403), (self.bodeguero, "informe_movimientos", 403),
        ]
        for usuario, vista, esperado in casos:
            with self.subTest(usuario=usuario.username, vista=vista):
                self.client.force_login(usuario)
                self.assertEqual(self.client.get(reverse(vista)).status_code, esperado)

    def test_informe_rango_invalido_no_ejecuta_consulta(self):
        self.client.force_login(self.jefe)
        respuesta = self.client.get(reverse("informe_movimientos"), {"desde": "2026-10-01", "hasta": "2026-09-01"})
        self.assertContains(respuesta, "no puede ser posterior")
        self.assertFalse(RegistroAuditoria.objects.filter(accion="INFORME_MOVIMIENTOS").exists())

    def test_salida_escapada_contra_xss(self):
        self.client.force_login(self.jefe)
        respuesta = self.client.post(reverse("bodega_crear"), {"codigo": "BOD-010", "nombre": "<script>x</script>"})
        self.assertNotContains(respuesta, "<script>x</script>")


class AuditoriaTests(TestCase):
    def test_registro_inmutable(self):
        registro = registrar_evento("PRUEBA", usuario_texto="tester")
        registro.accion = "MODIFICADO"
        with self.assertRaises(ValidationError):
            registro.save()
        with self.assertRaises(ValidationError):
            registro.delete()

    def test_detalle_sin_secretos(self):
        limpio = limpiar_detalle({"password": "123", "token": "abc", "bodega": "BOD-001"})
        self.assertEqual(limpio, {"password": "***", "token": "***", "bodega": "BOD-001"})

    def test_filtro_log_enmascara_secretos(self):
        registro = logging.LogRecord("auditoria", logging.INFO, "", 0, "login password=Secreta123 ok", None, None)
        FiltroDatosSensibles().filter(registro)
        self.assertEqual(registro.msg, "login password=*** ok")
