"""
Formularios: primera barrera de validación. Cada clean_* delega en validators.py
(reutilización) y el servicio vuelve a validar las reglas de negocio.
"""
from django import forms
from django.contrib.auth.forms import AuthenticationForm

from . import validators as v
from .auditoria import registrar_login_rechazado
from .models import Bodega, Editorial, Producto


class LoginForm(AuthenticationForm):
    error_messages = {
        # Mensaje genérico: no revela si el usuario existe o si está bloqueado.
        "invalid_login": "Usuario o contraseña incorrectos, o cuenta bloqueada temporalmente.",
        "inactive": "Usuario o contraseña incorrectos, o cuenta bloqueada temporalmente.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update({"autocomplete": "username", "autofocus": True})
        self.fields["password"].widget.attrs.update({"autocomplete": "current-password"})

    def clean_username(self):
        bruto = self.cleaned_data.get("username")
        try:
            return v.validar_nombre_usuario(bruto)
        except forms.ValidationError:
            # ES3-C5: el intento queda auditado (seudonimizado) y suma para el bloqueo.
            registrar_login_rechazado(bruto, request=self.request)
            raise


class ProductoForm(forms.ModelForm):
    # El campo del modelo mide 13 (código ya normalizado); aquí se admiten guiones y espacios
    # (ISBN-13 con guiones = 17 caracteres) y validar_codigo_producto() los elimina.
    codigo = forms.CharField(label="ISBN / ISSN", max_length=20,
                             help_text="Con o sin guiones. Libros y enciclopedias: ISBN-13; revistas: ISSN.")

    class Meta:
        model = Producto
        fields = ["tipo", "codigo", "titulo", "descripcion", "editorial", "autores"]
        widgets = {"descripcion": forms.Textarea(attrs={"rows": 4})}

    def clean_tipo(self):
        return v.validar_tipo_producto(self.cleaned_data.get("tipo"))

    def clean_titulo(self):
        return v.validar_titulo(self.cleaned_data.get("titulo"))

    def clean_descripcion(self):
        return v.validar_descripcion(self.cleaned_data.get("descripcion"))

    def clean(self):
        datos = super().clean()
        if datos.get("tipo") and datos.get("codigo"):
            try:
                datos["codigo"] = v.validar_codigo_producto(datos["codigo"], datos["tipo"])
            except forms.ValidationError as e:
                self.add_error("codigo", e)
        if not isinstance(datos.get("editorial"), Editorial):
            self.add_error("editorial", "Debe seleccionar una editorial registrada.")
        return datos


class BodegaForm(forms.ModelForm):
    class Meta:
        model = Bodega
        fields = ["codigo", "nombre"]

    def clean_codigo(self):
        return v.validar_codigo_bodega(self.cleaned_data.get("codigo"))

    def clean_nombre(self):
        return v.validar_nombre_entidad(self.cleaned_data.get("nombre"), "nombre de bodega")


class MovimientoForm(forms.Form):
    """Un producto por línea en esta versión; el servicio admite varias líneas."""
    origen = forms.ModelChoiceField(queryset=Bodega.objects.filter(activa=True), label="Bodega de origen")
    destino = forms.ModelChoiceField(queryset=Bodega.objects.filter(activa=True), label="Bodega de destino")
    producto = forms.ModelChoiceField(queryset=Producto.objects.all(), label="Producto")
    cantidad = forms.CharField(max_length=6, label="Cantidad",
                               widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"}))

    def clean_cantidad(self):
        return v.validar_cantidad(self.cleaned_data.get("cantidad"))

    def clean(self):
        datos = super().clean()
        if datos.get("origen") and datos.get("destino"):
            try:
                v.validar_bodegas_distintas(datos["origen"].pk, datos["destino"].pk)
            except forms.ValidationError as e:
                self.add_error("destino", e)
        return datos


class InformeMovimientosForm(forms.Form):
    # El navegador ofrece un selector de fecha (AAAA-MM-DD); el servidor valida igualmente.
    desde = forms.CharField(max_length=10, label="Desde", widget=forms.TextInput(attrs={"type": "date"}))
    hasta = forms.CharField(max_length=10, label="Hasta", widget=forms.TextInput(attrs={"type": "date"}))

    def clean(self):
        datos = super().clean()
        if datos.get("desde") and datos.get("hasta"):
            datos["desde"], datos["hasta"] = v.validar_rango_fechas(datos["desde"], datos["hasta"])
        return datos
