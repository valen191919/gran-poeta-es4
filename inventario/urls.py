from django.contrib.auth import views as auth_views
from django.urls import path

from . import api, views
from .forms import LoginForm

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("login/", auth_views.LoginView.as_view(authentication_form=LoginForm), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("cuenta/clave/", views.CambiarClaveView.as_view(), name="cambiar_clave"),
    path("productos/nuevo/", views.producto_crear, name="producto_crear"),
    path("bodegas/nueva/", views.bodega_crear, name="bodega_crear"),
    path("movimientos/nuevo/", views.movimiento_nuevo, name="movimiento_nuevo"),
    path("informes/movimientos/", views.informe_movimientos, name="informe_movimientos"),
    # ES4-C1: API JSON para clientes no navegador (app móvil prevista)
    path("api/v1/stock/", api.stock, name="api_stock"),
    path("api/v1/movimientos/", api.movimientos, name="api_movimientos"),
]
