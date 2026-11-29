"""Pruebas de reglas de negocio de movimientos (HU-05 / HU-06) y bodegas (HU-04)."""
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from inventario import services
from inventario.models import (Bodega, Editorial, Movimiento, Perfil, Producto, RegistroAuditoria, Rol,
                               Stock)


def crear_usuario(username, rol):
    user = get_user_model().objects.create_user(username=username, password="Clave-Segura-2026!")
    Perfil.objects.create(usuario=user, rol=rol)
    return user


class MovimientoBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.bodeguero = crear_usuario("bodeguero.uno", Rol.BODEGUERO)
        cls.jefe = crear_usuario("jefe.bodega", Rol.JEFE_BODEGA)
        editorial = Editorial.objects.create(nombre="Editorial Universitaria")
        cls.libro = Producto.objects.create(codigo="9789561212343", titulo="Antología", tipo="LIBRO",
                                            editorial=editorial)
        cls.origen = Bodega.objects.create(codigo="BOD-001", nombre="Casa Matriz")
        cls.destino = Bodega.objects.create(codigo="BOD-002", nombre="Sucursal Centro")
        cls.inactiva = Bodega.objects.create(codigo="BOD-003", nombre="Cerrada", activa=False)
        Stock.objects.create(bodega=cls.origen, producto=cls.libro, cantidad=10)

    def stock(self, bodega):
        s = Stock.objects.filter(bodega=bodega, producto=self.libro).first()
        return s.cantidad if s else 0


class RegistrarMovimientoTests(MovimientoBase):
    def test_caso_valido_actualiza_stock_y_audita(self):
        mov = services.registrar_movimiento(self.bodeguero, self.origen.pk, self.destino.pk, [(self.libro.pk, 4)])
        self.assertEqual((self.stock(self.origen), self.stock(self.destino)), (6, 4))
        self.assertEqual(mov.usuario, self.bodeguero)  # responsable identificado
        self.assertTrue(RegistroAuditoria.objects.filter(accion="MOVIMIENTO_CREADO",
                                                         detalle__movimiento=str(mov.id)).exists())

    def test_borde_mover_todo_el_stock(self):
        services.registrar_movimiento(self.bodeguero, self.origen.pk, self.destino.pk, [(self.libro.pk, 10)])
        self.assertEqual(self.stock(self.origen), 0)

    def test_invalido_stock_insuficiente_no_modifica_nada(self):
        with self.assertRaises(ValidationError) as ctx:
            services.registrar_movimiento(self.bodeguero, self.origen.pk, self.destino.pk, [(self.libro.pk, 11)])
        self.assertEqual(ctx.exception.code, "stock_insuficiente")
        self.assertEqual((self.stock(self.origen), self.stock(self.destino)), (10, 0))
        self.assertEqual(Movimiento.objects.count(), 0)
        self.assertTrue(RegistroAuditoria.objects.filter(accion="MOVIMIENTO_RECHAZADO").exists())

    def test_invalido_misma_bodega(self):
        with self.assertRaises(ValidationError) as ctx:
            services.registrar_movimiento(self.bodeguero, self.origen.pk, self.origen.pk, [(self.libro.pk, 1)])
        self.assertEqual(ctx.exception.code, "misma_bodega")

    def test_invalido_bodega_inactiva_o_inexistente(self):
        for destino in (self.inactiva.pk, 9999):
            with self.subTest(destino=destino), self.assertRaises(ValidationError) as ctx:
                services.registrar_movimiento(self.bodeguero, self.origen.pk, destino, [(self.libro.pk, 1)])
            self.assertEqual(ctx.exception.code, "bodega_invalida")

    def test_invalido_producto_sin_stock_en_origen(self):
        with self.assertRaises(ValidationError) as ctx:
            services.registrar_movimiento(self.bodeguero, self.destino.pk, self.origen.pk, [(self.libro.pk, 1)])
        self.assertEqual(ctx.exception.code, "stock_insuficiente")

    def test_invalido_cantidad_negativa_o_cero(self):
        for cantidad in (-1, 0):
            with self.subTest(cantidad=cantidad), self.assertRaises(ValidationError):
                services.registrar_movimiento(self.bodeguero, self.origen.pk, self.destino.pk,
                                              [(self.libro.pk, cantidad)])
        self.assertEqual(self.stock(self.origen), 10)

    def test_autorizacion_jefe_no_puede_mover(self):
        with self.assertRaises(PermissionDenied):
            services.registrar_movimiento(self.jefe, self.origen.pk, self.destino.pk, [(self.libro.pk, 1)])
        self.assertTrue(RegistroAuditoria.objects.filter(accion="ACCESO_DENEGADO",
                                                         usuario=self.jefe).exists())

    def test_previsualizacion_no_registra(self):
        resumen = services.preparar_movimiento(self.bodeguero, self.origen.pk, self.destino.pk,
                                               [(self.libro.pk, 3)])
        self.assertEqual(resumen["lineas"][0]["disponible"], 10)
        self.assertEqual(Movimiento.objects.count(), 0)  # HU-06: no queda registrado sin confirmar


class RestriccionesBDTests(MovimientoBase):
    """Defensa en profundidad: la BD rechaza aunque se omita la capa de servicio."""

    def test_bd_rechaza_origen_igual_destino(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Movimiento.objects.create(origen=self.origen, destino=self.origen, usuario=self.bodeguero)

    def test_bd_rechaza_tipo_no_permitido(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Producto.objects.create(codigo="9789561212350", titulo="X", tipo="COMIC",
                                    editorial=self.libro.editorial)

    def test_no_se_elimina_editorial_con_productos(self):
        from django.db.models import ProtectedError
        with self.assertRaises(ProtectedError):
            self.libro.editorial.delete()


class EliminarBodegaTests(MovimientoBase):
    def test_bodega_con_stock_no_se_elimina(self):
        with self.assertRaises(ValidationError) as ctx:
            services.eliminar_bodega(self.jefe, self.origen.pk)
        self.assertEqual(ctx.exception.code, "bodega_con_stock")

    def test_bodega_vacia_se_elimina(self):
        services.eliminar_bodega(self.jefe, self.destino.pk)
        self.assertFalse(Bodega.objects.filter(pk=self.destino.pk).exists())

    def test_bodeguero_no_puede_eliminar_bodegas(self):
        with self.assertRaises(PermissionDenied):
            services.eliminar_bodega(self.bodeguero, self.destino.pk)
