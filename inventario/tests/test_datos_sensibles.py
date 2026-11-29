"""
Pruebas de las medidas de protección de datos aportadas por el equipo e integradas en la fusión:
  * ES3-C8 / ES3-C9: cabeceras CSP y sin caché en sesiones autenticadas (CabecerasTests),
  * ES3-C4: Argon2id y actualización de hashes PBKDF2 antiguos (HashTests, complementa C4 de
    test_es3_datos_sensibles.py),
  * ES3-C10: cambio de contraseña propio con política de 12 caracteres (CambioClaveTests).
La retención de la bitácora se prueba en test_es3_datos_sensibles.py (C3RetencionBitacoraTests).
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.db import models
from django.test import TestCase
from django.urls import reverse

from inventario.models import Perfil, RegistroAuditoria, Rol

CLAVE = "Clave-Segura-2026!"


def crear_usuario(username, rol=None, **extra):
    user = get_user_model().objects.create_user(username=username, password=CLAVE, **extra)
    if rol:
        Perfil.objects.create(usuario=user, rol=rol)
    return user


class CabecerasTests(TestCase):
    def test_login_tiene_csp_y_sin_recursos_externos(self):
        r = self.client.get(reverse("login"))
        self.assertIn("default-src 'self'", r["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", r["Content-Security-Policy"])
        self.assertNotIn("cdn.jsdelivr.net", r.content.decode())

    def test_paginas_autenticadas_no_se_cachean(self):
        self.client.force_login(crear_usuario("jefe.bodega", Rol.JEFE_BODEGA))
        for nombre in ("inicio", "informe_movimientos", "producto_crear", "cambiar_clave"):
            with self.subTest(vista=nombre):
                self.assertIn("no-store", self.client.get(reverse(nombre))["Cache-Control"])

    def test_el_login_tambien_evita_la_cache(self):
        self.assertIn("no-store", self.client.get(reverse("login"))["Cache-Control"])


class HashTests(TestCase):
    def test_hash_nuevo_es_argon2(self):
        self.assertTrue(crear_usuario("usuario.uno").password.startswith("argon2$"))

    def test_hash_pbkdf2_antiguo_valida_y_se_actualiza(self):
        user = crear_usuario("usuario.dos")
        user.password = make_password(CLAVE, hasher="pbkdf2_sha256")
        user.save()
        self.assertTrue(user.password.startswith("pbkdf2_sha256$"))
        self.assertTrue(user.check_password(CLAVE))
        user.refresh_from_db()
        self.assertTrue(user.password.startswith("argon2$"))


class CambioClaveTests(TestCase):
    def setUp(self):
        self.user = crear_usuario("jefe.bodega", Rol.JEFE_BODEGA)
        self.client.force_login(self.user)

    def cambiar(self, nueva, vieja=CLAVE):
        return self.client.post(reverse("cambiar_clave"), {
            "old_password": vieja, "new_password1": nueva, "new_password2": nueva})

    def test_cambio_valido(self):
        nueva = "Otra-Clave-Larga-9!"
        self.assertRedirects(self.cambiar(nueva), reverse("inicio"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(nueva))
        self.assertTrue(RegistroAuditoria.objects.filter(accion="CLAVE_CAMBIADA", usuario=self.user).exists())

    def test_clave_corta_se_rechaza(self):
        r = self.cambiar("corta1!")
        self.assertEqual(r.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(CLAVE))

    def test_clave_actual_incorrecta_se_rechaza(self):
        r = self.cambiar("Otra-Clave-Larga-9!", vieja="no-es-la-clave")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(RegistroAuditoria.objects.filter(accion="CLAVE_CAMBIADA").exists())

    def test_exige_sesion(self):
        self.client.logout()
        r = self.client.get(reverse("cambiar_clave"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("login"), r["Location"])
