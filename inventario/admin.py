"""
Panel de administración.

ES3-C2: los cambios hechos desde /admin/ (incluido el cambio de ROL de un usuario o de sus
privilegios de staff/superusuario) no quedaban en la bitácora inmutable de la aplicación; solo en
el LogEntry de Django, que un superusuario puede borrar. Ahora toda alta, modificación o baja
hecha desde el panel se registra con registrar_evento().
"""
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin

from .auditoria import registrar_evento
from .models import Autor, Bodega, Editorial, Perfil, Producto, RegistroAuditoria, TokenApi


class AuditadoAdminMixin:
    """Registra en la bitácora cada alta, cambio o baja realizada desde el panel."""

    def _registrar(self, request, accion, obj, **detalle):
        registrar_evento(f"ADMIN_{accion}", usuario=request.user, request=request,
                         modelo=obj._meta.model_name, objeto=str(obj)[:100], **detalle)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        campos = sorted(form.changed_data) if change else []
        self._registrar(request, "MODIFICAR" if change else "CREAR", obj, campos=",".join(campos))

    def delete_model(self, request, obj):
        self._registrar(request, "ELIMINAR", obj)
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        for obj in queryset:
            self._registrar(request, "ELIMINAR", obj)
        super().delete_queryset(request, queryset)


@admin.register(Perfil)
class PerfilAdmin(AuditadoAdminMixin, admin.ModelAdmin):
    list_display = ("usuario", "rol")

    def save_model(self, request, obj, form, change):
        anterior = Perfil.objects.filter(pk=obj.pk).values_list("rol", flat=True).first() if change else None
        super().save_model(request, obj, form, change)
        if anterior != obj.rol:
            registrar_evento("ROL_CAMBIADO", usuario=request.user, request=request,
                             afectado=obj.usuario.get_username(), rol_anterior=anterior or "-", rol_nuevo=obj.rol)


Usuario = get_user_model()
admin.site.unregister(Usuario)


@admin.register(Usuario)
class UsuarioAuditadoAdmin(AuditadoAdminMixin, UserAdmin):
    """Además del registro genérico, deja constancia explícita de cambios de privilegios."""
    CAMPOS_PRIVILEGIO = ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        cambios = [c for c in getattr(form, "changed_data", []) if c in self.CAMPOS_PRIVILEGIO]
        if cambios:
            registrar_evento("PRIVILEGIOS_CAMBIADOS", usuario=request.user, request=request,
                             afectado=obj.get_username(), campos=",".join(sorted(cambios)))


for modelo in (Editorial, Autor, Producto, Bodega):
    admin.site.register(modelo, type(f"{modelo.__name__}Admin", (AuditadoAdminMixin, admin.ModelAdmin), {}))


@admin.register(RegistroAuditoria)
class RegistroAuditoriaAdmin(admin.ModelAdmin):
    """Bitácora de solo lectura en el panel de administración."""
    list_display = ("fecha", "usuario_texto", "accion", "resultado", "ip")
    list_filter = ("accion", "resultado")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TokenApi)
class TokenApiAdmin(AuditadoAdminMixin, admin.ModelAdmin):
    """ES4-C1: los tokens se emiten por consola (se muestran una vez); aquí solo se ven y revocan."""
    list_display = ("prefijo", "usuario", "creado", "expira", "revocado")
    list_filter = ("revocado",)
    fields = ("usuario", "prefijo", "creado", "expira", "revocado")
    readonly_fields = ("usuario", "prefijo", "creado", "expira")

    def has_add_permission(self, request):
        return False
