"""
Lógica de negocio. Las reglas se validan aquí (y no solo en el formulario) para
que cualquier punto de entrada —vista, API, comando— pase por los mismos controles.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Sum

from . import validators as v
from .auditoria import registrar_evento
from .models import Bodega, DetalleMovimiento, Movimiento, Producto, Rol, Stock
from .permisos import exigir_rol


def _bodega_activa(bodega_id, campo):
    try:
        return Bodega.objects.get(pk=bodega_id, activa=True)
    except (Bodega.DoesNotExist, ValueError, TypeError):
        raise ValidationError(f"La bodega de {campo} no existe o está inactiva.", code="bodega_invalida") from None


def preparar_movimiento(usuario, origen_id, destino_id, items, *, bloquear=False):
    """
    Valida un movimiento completo y devuelve un resumen (usado por la
    previsualización HU-06 y por la confirmación HU-05).
    Orden: autorización -> sintaxis -> existencia -> reglas de negocio.
    """
    exigir_rol(usuario, Rol.BODEGUERO)
    v.validar_bodegas_distintas(origen_id, destino_id)
    items = v.validar_items_movimiento(items)
    origen = _bodega_activa(origen_id, "origen")
    destino = _bodega_activa(destino_id, "destino")

    productos = Producto.objects.in_bulk([pid for pid, _ in items])
    stock_qs = Stock.objects.filter(bodega=origen, producto_id__in=productos.keys())
    if bloquear:
        stock_qs = stock_qs.select_for_update()  # evita condiciones de carrera (doble gasto de stock)
    stock = {s.producto_id: s for s in stock_qs}

    lineas = []
    for producto_id, cantidad in items:
        if producto_id not in productos:
            raise ValidationError("Uno de los productos no existe.", code="producto_invalido")
        disponible = stock[producto_id].cantidad if producto_id in stock else 0
        v.validar_stock_suficiente(cantidad, disponible)
        lineas.append({"producto": productos[producto_id], "cantidad": cantidad, "disponible": disponible})

    return {"origen": origen, "destino": destino, "usuario": usuario, "lineas": lineas}


def registrar_movimiento(usuario, origen_id, destino_id, items, request=None):
    """Confirma el movimiento de forma atómica: o se aplica todo, o nada."""
    # Autorización fuera de la transacción para que el registro de acceso denegado no se revierta.
    exigir_rol(usuario, Rol.BODEGUERO)
    try:
        with transaction.atomic():
            resumen = preparar_movimiento(usuario, origen_id, destino_id, items, bloquear=True)
            mov = Movimiento.objects.create(origen=resumen["origen"], destino=resumen["destino"], usuario=usuario)
            for linea in resumen["lineas"]:
                producto, cantidad = linea["producto"], linea["cantidad"]
                Stock.objects.filter(bodega=resumen["origen"], producto=producto).update(
                    cantidad=F("cantidad") - cantidad)
                destino_stock, _ = Stock.objects.select_for_update().get_or_create(
                    bodega=resumen["destino"], producto=producto)
                Stock.objects.filter(pk=destino_stock.pk).update(cantidad=F("cantidad") + cantidad)
                DetalleMovimiento.objects.create(movimiento=mov, producto=producto, cantidad=cantidad)
    except ValidationError as error:
        registrar_evento("MOVIMIENTO_RECHAZADO", usuario=usuario, request=request, resultado="ERROR",
                         motivo=error.code or "validacion")
        raise
    registrar_evento("MOVIMIENTO_CREADO", usuario=usuario, request=request, movimiento=str(mov.id),
                     origen=resumen["origen"].codigo, destino=resumen["destino"].codigo,
                     lineas=len(resumen["lineas"]))
    return mov


def eliminar_bodega(usuario, bodega_id, request=None):
    """HU-04: solo el Jefe de Bodega; no se elimina una bodega que contenga productos."""
    exigir_rol(usuario, Rol.JEFE_BODEGA)
    bodega = _bodega_activa(bodega_id, "la operación")
    total = bodega.stock.aggregate(t=Sum("cantidad"))["t"] or 0
    if total > 0:
        raise ValidationError("No se puede eliminar una bodega que contiene productos.", code="bodega_con_stock")
    if bodega.salidas.exists() or bodega.entradas.exists():
        bodega.activa = False  # se conserva por trazabilidad histórica
        bodega.save(update_fields=["activa"])
    else:
        bodega.stock.all().delete()
        bodega.delete()
    registrar_evento("BODEGA_ELIMINADA", usuario=usuario, request=request, bodega=bodega.codigo)


def informe_movimientos(usuario, desde, hasta, request=None):
    """HU-08: historial de movimientos filtrado por fecha; solo Jefe de Bodega."""
    exigir_rol(usuario, Rol.JEFE_BODEGA)
    d, h = v.validar_rango_fechas(desde, hasta)
    qs = (Movimiento.objects.select_related("origen", "destino", "usuario")
          .filter(fecha__date__gte=d, fecha__date__lte=h))  # ORM = consultas parametrizadas
    registrar_evento("INFORME_MOVIMIENTOS", usuario=usuario, request=request, desde=str(d), hasta=str(h))
    return qs
