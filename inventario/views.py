from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordChangeView
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_http_methods

from . import services
from .auditoria import registrar_evento
from .forms import BodegaForm, InformeMovimientosForm, MovimientoForm, ProductoForm
from .permisos import rol_de, solo_bodeguero, solo_jefe


@login_required
def inicio(request):
    return render(request, "inventario/inicio.html", {"rol": rol_de(request.user)})


@solo_jefe
@require_http_methods(["GET", "POST"])
def producto_crear(request):
    form = ProductoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        producto = form.save()
        registrar_evento("PRODUCTO_CREADO", usuario=request.user, request=request, codigo=producto.codigo)
        messages.success(request, "Producto registrado correctamente.")
        return redirect("producto_crear")
    return render(request, "inventario/form.html", {
        "form": form, "titulo": "Registrar producto", "boton": "Guardar producto",
        "subtitulo": "Alta de un libro, revista o enciclopedia en el catálogo."})


@solo_jefe
@require_http_methods(["GET", "POST"])
def bodega_crear(request):
    form = BodegaForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        bodega = form.save()
        registrar_evento("BODEGA_CREADA", usuario=request.user, request=request, codigo=bodega.codigo)
        messages.success(request, "Bodega registrada correctamente.")
        return redirect("bodega_crear")
    return render(request, "inventario/form.html", {
        "form": form, "titulo": "Registrar bodega", "boton": "Guardar bodega",
        "subtitulo": "El código tiene el formato BOD-000 y es único."})


@solo_bodeguero
@require_http_methods(["GET", "POST"])
def movimiento_nuevo(request):
    """HU-05/HU-06: primero se previsualiza; solo con 'confirmar' se registra."""
    form = MovimientoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        items = [(d["producto"].pk, d["cantidad"])]
        try:
            if "confirmar" in request.POST:
                mov = services.registrar_movimiento(request.user, d["origen"].pk, d["destino"].pk, items, request)
                messages.success(request, f"Movimiento {mov.id} registrado.")
                return redirect("movimiento_nuevo")
            resumen = services.preparar_movimiento(request.user, d["origen"].pk, d["destino"].pk, items)
            return render(request, "inventario/movimiento_preview.html", {"form": form, "resumen": resumen})
        except ValidationError as e:
            form.add_error(None, e)
    return render(request, "inventario/form.html", {
        "form": form, "titulo": "Nuevo movimiento", "boton": "Revisar movimiento",
        "subtitulo": "Primero se muestra un resumen; el movimiento solo se registra al confirmarlo."})


@solo_jefe
@require_http_methods(["GET"])
def informe_movimientos(request):
    form = InformeMovimientosForm(request.GET or None)
    movimientos = None
    if request.GET and form.is_valid():
        movimientos = services.informe_movimientos(request.user, form.cleaned_data["desde"],
                                                   form.cleaned_data["hasta"], request)
    return render(request, "inventario/informe.html", {"form": form, "movimientos": movimientos})


class CambiarClaveView(PasswordChangeView):
    """
    ES3-C10: cambio de contraseña propio. Antes la única vía era el panel de administración, por
    lo que las claves generadas por cargar_demo o asignadas por un administrador no se renovaban.
    Aplica la política de 12 caracteres y deja constancia en la bitácora (CLAVE_CAMBIADA).
    """
    template_name = "inventario/form.html"
    success_url = reverse_lazy("inicio")
    extra_context = {"titulo": "Cambiar contraseña", "boton": "Guardar contraseña",
                     "subtitulo": "Use al menos 12 caracteres; no reutilice claves de otros servicios."}

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        registrar_evento("CLAVE_CAMBIADA", usuario=self.request.user, request=self.request)
        messages.success(self.request, "Contraseña actualizada.")
        return respuesta
