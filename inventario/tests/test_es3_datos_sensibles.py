"""
Pruebas de la Evaluación Sumativa 3 (criterio 2.1.4.2): una clase por corrección ES3-Cn.
Cada clase incluye al menos una prueba del comportamiento esperado y una prueba de rechazo
de la operación indebida, para que la corrección sea verificable y repetible.

Ejecutar solo estas pruebas:
    python manage.py test inventario.tests.test_es3_datos_sensibles -v 2
"""
import logging
from datetime import timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from django.contrib.admin.sites import site
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.entorno import cargar_env, validar_secret_key
from inventario.auditoria import FiltroDatosSensibles
from inventario.models import Bodega, Perfil, RegistroAuditoria, Rol

CLAVE = "Clave-Segura-2026!"
Usuario = get_user_model()


def crear_usuario(username, rol=None, **extra):
    user = Usuario.objects.create_user(username=username, password=CLAVE, **extra)
    if rol:
        Perfil.objects.create(usuario=user, rol=rol)
    return user


def registro_log(mensaje, *args):
    registro = logging.LogRecord("auditoria", logging.INFO, "", 0, mensaje, args or None, None)
    FiltroDatosSensibles().filter(registro)
    return registro.getMessage()


# ---------------------------------------------------------------------------------------------
class C1FiltroLogsTests(TestCase):
    """ES3-C1: el filtro enmascara secretos también en los argumentos del mensaje."""

    def test_enmascara_secreto_en_argumentos(self):
        salida = registro_log("accion=%s detalle=%s", "LOGIN", {"motivo": "password=Secreta123"})
        self.assertNotIn("Secreta123", salida)
        self.assertIn("password=***", salida)

    def test_enmascara_formato_diccionario_y_secret_key(self):
        salida = registro_log("detalle=%s", {"token": "abc123", "nota": "SECRET_KEY=xyz"})
        self.assertNotIn("abc123", salida)
        self.assertNotIn("xyz", salida)

    def test_no_altera_datos_no_sensibles(self):
        salida = registro_log("accion=%s bodega=%s", "BODEGA_CREADA", "BOD-001")
        self.assertEqual(salida, "accion=BODEGA_CREADA bodega=BOD-001")


# ---------------------------------------------------------------------------------------------
class C2AuditoriaAdminTests(TestCase):
    """ES3-C2: los cambios hechos en /admin/ quedan en la bitácora inmutable."""

    def setUp(self):
        self.admin = Usuario.objects.create_superuser("admin.prueba", "admin@ejemplo.cl", CLAVE)
        self.jefe = crear_usuario("jefe.bodega", Rol.JEFE_BODEGA)
        self.client.force_login(self.admin)

    def test_cambio_de_rol_queda_auditado(self):
        perfil = self.jefe.perfil
        url = reverse("admin:inventario_perfil_change", args=[perfil.pk])
        self.client.post(url, {"usuario": self.jefe.pk, "rol": Rol.BODEGUERO})
        evento = RegistroAuditoria.objects.get(accion="ROL_CAMBIADO")
        self.assertEqual(evento.usuario, self.admin)
        self.assertEqual(evento.detalle["afectado"], "jefe.bodega")
        self.assertEqual(evento.detalle["rol_anterior"], Rol.JEFE_BODEGA)
        self.assertEqual(evento.detalle["rol_nuevo"], Rol.BODEGUERO)

    def test_alta_de_bodega_desde_admin_queda_auditada(self):
        self.client.post(reverse("admin:inventario_bodega_add"),
                         {"codigo": "BOD-009", "nombre": "Bodega Norte", "activa": "on"})
        self.assertTrue(Bodega.objects.filter(codigo="BOD-009").exists())
        self.assertTrue(RegistroAuditoria.objects.filter(accion="ADMIN_CREAR",
                                                         detalle__modelo="bodega").exists())

    def test_cambio_de_privilegios_queda_auditado(self):
        modelo_admin = site._registry[Usuario]
        request = RequestFactory().post("/admin/")
        request.user = self.admin
        self.jefe.is_staff = True
        formulario = SimpleNamespace(changed_data=["is_staff", "first_name"])
        modelo_admin.save_model(request, self.jefe, formulario, change=True)
        evento = RegistroAuditoria.objects.get(accion="PRIVILEGIOS_CAMBIADOS")
        self.assertEqual(evento.detalle["campos"], "is_staff")

    def test_rechazo_usuario_sin_staff_no_puede_cambiar_roles(self):
        bodeguero = crear_usuario("bodeguero.uno", Rol.BODEGUERO)
        self.client.force_login(bodeguero)
        url = reverse("admin:inventario_perfil_change", args=[self.jefe.perfil.pk])
        respuesta = self.client.post(url, {"usuario": bodeguero.pk, "rol": Rol.JEFE_BODEGA})
        self.assertEqual(respuesta.status_code, 302)  # redirige al login del admin
        self.jefe.perfil.refresh_from_db()
        self.assertEqual(self.jefe.perfil.rol, Rol.JEFE_BODEGA)
        self.assertFalse(RegistroAuditoria.objects.filter(accion="ROL_CAMBIADO").exists())


# ---------------------------------------------------------------------------------------------
@override_settings(RETENCION_IP_DIAS=90, RETENCION_AUDITORIA_DIAS=365)
class C3RetencionBitacoraTests(TestCase):
    """ES3-C3: la IP se elimina a los 90 días y el registro se purga a los 365."""

    def crear_registro(self, dias_atras):
        registro = RegistroAuditoria.objects.create(accion="LOGIN", usuario_texto="jefe.bodega",
                                                    ip="190.20.30.44")
        RegistroAuditoria._base_manager.filter(pk=registro.pk).update(
            fecha=timezone.now() - timedelta(days=dias_atras))
        return registro.pk

    def test_politica_de_retencion(self):
        reciente, medio, antiguo = self.crear_registro(5), self.crear_registro(120), self.crear_registro(400)
        call_command("aplicar_retencion", stdout=StringIO())
        base = RegistroAuditoria._base_manager
        self.assertEqual(base.get(pk=reciente).ip, "190.20.30.44")   # dentro del plazo: se conserva
        self.assertIsNone(base.get(pk=medio).ip)                     # > 90 días: sin IP
        self.assertFalse(base.filter(pk=antiguo).exists())            # > 365 días: purgado
        evento = RegistroAuditoria.objects.get(accion="RETENCION_AUDITORIA")
        self.assertEqual(evento.detalle, {"ips_eliminadas": 1, "registros_purgados": 1})

    def test_rechazo_borrado_fuera_de_la_politica(self):
        pk = self.crear_registro(5)
        with self.assertRaises(ValidationError):
            RegistroAuditoria.objects.get(pk=pk).delete()
        with self.assertRaises(ValidationError):
            RegistroAuditoria.objects.all().delete()

    def test_rechazo_plazos_invalidos(self):
        with self.assertRaises(ValidationError):
            RegistroAuditoria.aplicar_retencion(dias_ip=0, dias_registro=10)
        with self.assertRaises(ValidationError):
            RegistroAuditoria.aplicar_retencion(dias_ip=100, dias_registro=50)


# ---------------------------------------------------------------------------------------------
class C4HashContrasenasTests(TestCase):
    """ES3-C4: contraseñas con Argon2id y migración transparente de hashes PBKDF2."""

    def login(self, username, password):
        return self.client.post(reverse("login"), {"username": username, "password": password})

    def test_usuario_nuevo_usa_argon2id(self):
        user = crear_usuario("jefe.bodega", Rol.JEFE_BODEGA)
        self.assertTrue(user.password.startswith("argon2$argon2id$"))
        self.assertNotIn(CLAVE, user.password)

    def test_hash_pbkdf2_heredado_se_actualiza_al_iniciar_sesion(self):
        user = crear_usuario("jefe.bodega", Rol.JEFE_BODEGA)
        Usuario.objects.filter(pk=user.pk).update(password=make_password(CLAVE, hasher="pbkdf2_sha256"))
        self.assertRedirects(self.login("jefe.bodega", CLAVE), reverse("inicio"))
        user.refresh_from_db()
        self.assertTrue(user.password.startswith("argon2$argon2id$"))

    def test_rechazo_clave_incorrecta(self):
        crear_usuario("jefe.bodega", Rol.JEFE_BODEGA)
        self.assertEqual(self.login("jefe.bodega", "Clave-Incorrecta-1").status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)


# ---------------------------------------------------------------------------------------------
class C5LoginMalformadoTests(TestCase):
    """ES3-C5: los intentos con usuario de formato inválido se auditan seudonimizados."""

    def test_intento_malformado_queda_auditado(self):
        self.client.post(reverse("login"), {"username": "<script>alert(1)</script>", "password": "x"})
        evento = RegistroAuditoria.objects.get(accion="LOGIN_FALLIDO")
        self.assertTrue(evento.usuario_texto.startswith("desconocido:"))
        self.assertEqual(evento.detalle, {"motivo": "formato_invalido"})

    def test_rechazo_no_se_guarda_el_texto_ingresado(self):
        texto = "MiClaveSecreta2026"  # contraseña escrita por error en el campo usuario
        self.client.post(reverse("login"), {"username": texto, "password": "x"})
        for registro in RegistroAuditoria.objects.all():
            self.assertNotIn(texto.lower(), (registro.usuario_texto + str(registro.detalle)).lower())

    @override_settings(BLOQUEO_MAX_INTENTOS=5)
    def test_intentos_malformados_cuentan_para_el_bloqueo(self):
        for _ in range(5):
            self.client.post(reverse("login"), {"username": "a b c", "password": "x"})
        self.assertEqual(RegistroAuditoria.objects.filter(accion="LOGIN_FALLIDO").count(), 5)


# ---------------------------------------------------------------------------------------------
@override_settings(BLOQUEO_MAX_INTENTOS=5, BLOQUEO_MAX_INTENTOS_USUARIO=20, BLOQUEO_MAX_INTENTOS_IP=20)
class C6BloqueoPorOrigenTests(TestCase):
    """ES3-C6: un tercero ya no puede bloquear al Jefe de Bodega desde su propia IP."""

    def setUp(self):
        self.jefe = crear_usuario("jefe.bodega", Rol.JEFE_BODEGA)

    def login(self, username, password, ip):
        return self.client.post(reverse("login"), {"username": username, "password": password},
                                REMOTE_ADDR=ip)

    def test_atacante_no_bloquea_al_usuario_legitimo_en_otra_ip(self):
        for _ in range(5):
            self.login("jefe.bodega", "mala-clave-1", ip="203.0.113.66")
        self.assertRedirects(self.login("jefe.bodega", CLAVE, ip="192.168.1.20"), reverse("inicio"))

    def test_rechazo_la_ip_atacante_si_queda_bloqueada(self):
        for _ in range(5):
            self.login("jefe.bodega", "mala-clave-1", ip="203.0.113.66")
        respuesta = self.login("jefe.bodega", CLAVE, ip="203.0.113.66")
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_rechazo_fuerza_bruta_distribuida(self):
        for i in range(20):
            self.login("jefe.bodega", "mala-clave-1", ip=f"198.51.100.{i + 1}")
        self.assertEqual(self.login("jefe.bodega", CLAVE, ip="192.168.1.20").status_code, 200)

    def test_rechazo_rociado_de_contrasenas_desde_una_ip(self):
        for i in range(20):
            self.login(f"usuario.falso{i}", "Primavera2026", ip="203.0.113.99")
        self.assertEqual(self.login("jefe.bodega", CLAVE, ip="203.0.113.99").status_code, 200)
        self.assertRedirects(self.login("jefe.bodega", CLAVE, ip="192.168.1.20"), reverse("inicio"))


# ---------------------------------------------------------------------------------------------
class C7GestionSecretosTests(TestCase):
    """ES3-C7: .env efectivo, SECRET_KEY robusta y comando demo restringido a desarrollo."""

    def test_cargar_env_lee_archivo_sin_sobrescribir_el_sistema(self):
        with TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / ".env"
            ruta.write_text("# comentario\nA=1\nB='dos'\nVACIA=\nC=3\n", encoding="utf-8")
            entorno = {"C": "del-sistema"}
            cargar_env(ruta, entorno)
        self.assertEqual(entorno, {"A": "1", "B": "dos", "C": "del-sistema"})

    def test_secret_key_robusta_es_aceptada(self):
        clave = "k" * 10 + "Zx9-_aB3cD" * 5
        self.assertEqual(validar_secret_key(clave, debug=False, pruebas=False), clave)

    def test_rechazo_secret_key_debil_en_produccion(self):
        with self.assertRaises(ImproperlyConfigured):
            validar_secret_key("prueba", debug=False, pruebas=False)
        with self.assertRaises(ImproperlyConfigured):
            validar_secret_key("", debug=False, pruebas=False)

    @override_settings(DEBUG=False)
    def test_rechazo_cargar_demo_fuera_de_desarrollo(self):
        with self.assertRaises(CommandError):
            call_command("cargar_demo", stdout=StringIO())
        self.assertFalse(Usuario.objects.exists())

    @override_settings(DEBUG=True)
    def test_rechazo_cargar_demo_con_clave_debil(self):
        import os
        os.environ["DEMO_PASS_JEFE"] = "123456"
        try:
            with self.assertRaises(CommandError):
                call_command("cargar_demo", stdout=StringIO())
        finally:
            del os.environ["DEMO_PASS_JEFE"]
        self.assertFalse(Usuario.objects.filter(username="jefe.bodega").exists())

    @override_settings(DEBUG=True)
    def test_cargar_demo_en_desarrollo(self):
        call_command("cargar_demo", stdout=StringIO())
        self.assertTrue(Usuario.objects.get(username="jefe.bodega").password.startswith("argon2"))


# ---------------------------------------------------------------------------------------------
class C11RutaAdminTests(TestCase):
    """ES3-C11: la ruta del panel es configurable y la excepción de la CSP la sigue."""

    def respuesta(self, path):
        from inventario.middleware import CabecerasSeguridadMiddleware
        from django.http import HttpResponse
        from django.contrib.auth.models import AnonymousUser
        request = RequestFactory().get(path)
        request.user = AnonymousUser()
        return CabecerasSeguridadMiddleware(lambda r: HttpResponse("ok"))(request)

    @override_settings(ADMIN_URL="gestion-interna-7f3a/")
    def test_panel_en_ruta_personalizada_sin_csp(self):
        self.assertNotIn("Content-Security-Policy", self.respuesta("/gestion-interna-7f3a/login/"))

    @override_settings(ADMIN_URL="gestion-interna-7f3a/")
    def test_rechazo_ruta_por_defecto_ya_no_es_excepcion(self):
        # Con la ruta cambiada, /admin/ es una ruta cualquiera de la app y recibe la CSP.
        self.assertIn("Content-Security-Policy", self.respuesta("/admin/login/"))

    def test_resto_de_la_app_mantiene_csp(self):
        self.assertIn("default-src 'self'", self.respuesta("/login/")["Content-Security-Policy"])
