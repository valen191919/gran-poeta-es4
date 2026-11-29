"""Pruebas de la interfaz: recursos locales, navegación por perfil y plantillas sin contenido activo ajeno."""
import re

from django.contrib.auth import get_user_model
from django.templatetags.static import static
from django.test import TestCase
from django.urls import reverse

from inventario.models import Perfil, Rol

CLAVE = "Clave-Segura-2026!"


def crear_usuario(username, rol=None, **extra):
    user = get_user_model().objects.create_user(username=username, password=CLAVE, **extra)
    if rol:
        Perfil.objects.create(usuario=user, rol=rol)
    return user


class RecursosLocalesTests(TestCase):
    def test_hoja_de_estilos_se_sirve_desde_la_propia_app(self):
        r = self.client.get(static("inventario/estilos.css"))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r["Content-Type"].startswith("text/css"))
        # Se consume el contenido en vez de llamar a r.close(): cerrar a mano una respuesta en
        # streaming dispara request_finished y cierra la conexión de la prueba en PostgreSQL.
        self.assertTrue(b"".join(r.streaming_content))

    def test_paginas_sin_hosts_externos_scripts_ni_estilos_en_linea(self):
        self.client.force_login(crear_usuario("jefe.bodega", Rol.JEFE_BODEGA))
        paginas = [reverse(n) for n in ("inicio", "producto_crear", "bodega_crear", "informe_movimientos",
                                         "cambiar_clave")]
        self.client.logout()
        paginas.append(reverse("login"))
        self.client.force_login(get_user_model().objects.get(username="jefe.bodega"))
        for url in paginas:
            with self.subTest(url=url):
                html = self.client.get(url).content.decode()
                self.assertNotRegex(html, r'(src|href)="https?://')
                self.assertNotIn("<script", html)
                self.assertNotIn("style=", html)


class NavegacionTests(TestCase):
    def test_jefe_ve_sus_opciones_y_no_las_del_bodeguero(self):
        self.client.force_login(crear_usuario("jefe.bodega", Rol.JEFE_BODEGA))
        html = self.client.get(reverse("inicio")).content.decode()
        for texto in ("Nuevo producto", "Nueva bodega", "Informe", "Cambiar contraseña", "Cerrar sesión"):
            self.assertIn(texto, html)
        self.assertNotIn("Nuevo movimiento", html)
        self.assertIn('aria-current="page"', html)

    def test_bodeguero_ve_solo_movimientos(self):
        self.client.force_login(crear_usuario("bodeguero.uno", Rol.BODEGUERO))
        html = self.client.get(reverse("inicio")).content.decode()
        self.assertIn("Nuevo movimiento", html)
        self.assertNotIn("Nuevo producto", html)
        self.assertNotIn("Informe", html)

    def test_superusuario_sin_perfil_ve_aviso_y_enlace_al_panel(self):
        self.client.force_login(crear_usuario("root.admin", is_staff=True, is_superuser=True))
        html = self.client.get(reverse("inicio")).content.decode()
        self.assertIn("no tiene un perfil de negocio", html)
        self.assertIn(reverse("admin:index"), html)
        self.assertNotIn("Nuevo producto", html)

    def test_login_anonimo_no_muestra_menu(self):
        html = self.client.get(reverse("login")).content.decode()
        self.assertIn("Iniciar sesión", html)
        self.assertNotIn("Cerrar sesión", html)

    def test_errores_de_formulario_se_muestran_con_rol_alert(self):
        r = self.client.post(reverse("login"), {"username": "jefe.bodega", "password": "mala"})
        self.assertContains(r, 'role="alert"')
        self.assertContains(r, "Usuario o contraseña incorrectos")
