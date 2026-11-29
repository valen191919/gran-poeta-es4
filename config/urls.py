from django.conf import settings
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),  # ES3-C11: ruta configurable (DJANGO_ADMIN_URL)
    path("", include("inventario.urls")),
]
