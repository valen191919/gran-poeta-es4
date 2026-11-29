"""
Modelos del dominio. Las restricciones críticas se repiten en la base de datos
(CheckConstraint, UniqueConstraint, PROTECT) como defensa en profundidad: aunque
alguien evite el formulario, la BD rechaza estados incoherentes.
"""
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from . import validators as v


class SoloInsercionQuerySet(models.QuerySet):
    """
    Impide modificar o borrar filas en bloque (update/delete sobre el queryset), que saltarían
    las validaciones de save()/delete() de cada instancia. Solo se permite insertar.
    """

    def update(self, **kwargs):
        raise ValidationError("Estos registros son inmutables.", code="inmutable")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Estos registros son inmutables.", code="inmutable")

    def delete(self):
        raise ValidationError("Estos registros no pueden eliminarse.", code="inmutable")


class Rol(models.TextChoices):
    JEFE_BODEGA = "JEFE_BODEGA", "Jefe de Bodega"
    BODEGUERO = "BODEGUERO", "Bodeguero"


class Perfil(models.Model):
    """Un usuario tiene exactamente UN rol: los perfiles son excluyentes por diseño."""
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil")
    rol = models.CharField(max_length=20, choices=Rol.choices)

    def clean(self):
        if self.rol not in Rol.values:
            raise ValidationError("Rol no permitido.", code="valor_no_permitido")

    def __str__(self):
        return f"{self.usuario.username} ({self.get_rol_display()})"


class Editorial(models.Model):
    nombre = models.CharField(max_length=100, unique=True, validators=[v.validar_nombre_entidad])

    def __str__(self):
        return self.nombre


class Autor(models.Model):
    nombre = models.CharField(max_length=100, validators=[v.validar_nombre_entidad])

    def __str__(self):
        return self.nombre


class Producto(models.Model):
    class Tipo(models.TextChoices):
        LIBRO = "LIBRO", "Libro"
        REVISTA = "REVISTA", "Revista"
        ENCICLOPEDIA = "ENCICLOPEDIA", "Enciclopedia"

    codigo = models.CharField("ISBN / ISSN", max_length=13, unique=True)
    titulo = models.CharField(max_length=150, validators=[v.validar_titulo])
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    descripcion = models.TextField(max_length=500, blank=True, validators=[v.validar_descripcion])
    # PROTECT: no se puede borrar una editorial con productos asociados (HU-02).
    editorial = models.ForeignKey(Editorial, on_delete=models.PROTECT, related_name="productos")
    autores = models.ManyToManyField(Autor, related_name="productos", blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(tipo__in=["LIBRO", "REVISTA", "ENCICLOPEDIA"]),
                                   name="producto_tipo_permitido"),
        ]

    def clean(self):
        self.codigo = v.validar_codigo_producto(self.codigo, self.tipo)

    def __str__(self):
        return f"{self.titulo} [{self.codigo}]"


class Bodega(models.Model):
    codigo = models.CharField(max_length=7, unique=True, validators=[v.validar_codigo_bodega])
    nombre = models.CharField(max_length=100, validators=[v.validar_nombre_entidad])
    activa = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.codigo} - {self.nombre}"


class Stock(models.Model):
    bodega = models.ForeignKey(Bodega, on_delete=models.PROTECT, related_name="stock")
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="stock")
    cantidad = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["bodega", "producto"], name="stock_unico_por_bodega"),
            models.CheckConstraint(condition=Q(cantidad__gte=0), name="stock_no_negativo"),
        ]


class Movimiento(models.Model):
    """Documento de movimiento (HU-05). Identificador no predecible (UUID4)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    origen = models.ForeignKey(Bodega, on_delete=models.PROTECT, related_name="salidas")
    destino = models.ForeignKey(Bodega, on_delete=models.PROTECT, related_name="entradas")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="movimientos")
    fecha = models.DateTimeField(auto_now_add=True)

    objects = SoloInsercionQuerySet.as_manager()

    class Meta:
        ordering = ["-fecha"]
        constraints = [
            models.CheckConstraint(condition=~Q(origen=F("destino")), name="movimiento_bodegas_distintas"),
        ]

    def save(self, *args, **kwargs):
        # Un movimiento confirmado no se edita: las correcciones se hacen con un movimiento compensatorio.
        if not self._state.adding:
            raise ValidationError("Los movimientos confirmados no pueden modificarse.", code="inmutable")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Los movimientos confirmados no pueden eliminarse.", code="inmutable")


class DetalleMovimiento(models.Model):
    movimiento = models.ForeignKey(Movimiento, on_delete=models.PROTECT, related_name="detalles")
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT)
    cantidad = models.PositiveIntegerField()

    objects = SoloInsercionQuerySet.as_manager()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(cantidad__gte=1), name="detalle_cantidad_positiva"),
            models.UniqueConstraint(fields=["movimiento", "producto"], name="detalle_producto_unico"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("El detalle de un movimiento no puede modificarse.", code="inmutable")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("El detalle de un movimiento no puede eliminarse.", code="inmutable")


class RegistroAuditoria(models.Model):
    """Bitácora de solo inserción: no se permite modificar ni borrar registros."""
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    usuario_texto = models.CharField(max_length=30, blank=True, db_index=True)
    accion = models.CharField(max_length=40, db_index=True)
    resultado = models.CharField(max_length=10, default="OK")
    ip = models.GenericIPAddressField(null=True, blank=True)
    detalle = models.JSONField(default=dict, blank=True)

    objects = SoloInsercionQuerySet.as_manager()

    class Meta:
        ordering = ["-fecha"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValidationError("Los registros de auditoría no pueden modificarse.", code="inmutable")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Los registros de auditoría no pueden eliminarse.", code="inmutable")

    @classmethod
    def aplicar_retencion(cls, *, dias_ip: int, dias_registro: int, ahora=None) -> dict:
        """
        ES3-C3: política de conservación de la bitácora (limitación del plazo de conservación).
        La IP es un dato personal del trabajador: se conserva completa solo mientras es útil para
        investigar incidentes (dias_ip) y luego se elimina; el registro completo se purga al cumplir
        dias_registro. Es la ÚNICA vía que altera la bitácora: usa el manager base (no el de solo
        inserción), se ejecuta solo por comando de servidor y deja su propio registro de auditoría.
        """
        from datetime import timedelta

        from django.utils import timezone

        if dias_ip < 1 or dias_registro <= dias_ip:
            raise ValidationError("Plazos de retención inválidos.", code="retencion_invalida")
        ahora = ahora or timezone.now()
        base = cls._base_manager
        purgados, _ = base.filter(fecha__lt=ahora - timedelta(days=dias_registro)).delete()
        ips = base.filter(fecha__lt=ahora - timedelta(days=dias_ip), ip__isnull=False).update(ip=None)
        return {"ips_eliminadas": ips, "registros_purgados": purgados}


class TokenApi(models.Model):
    """
    ES4-C1: credencial de acceso a la API (/api/v1/) para clientes no navegador, como la
    app móvil prevista. Se guarda SOLO la huella SHA-256 del token: si se filtra la base de
    datos, el token no se puede usar. SHA-256 sin sal es adecuado aquí, a diferencia de las
    contraseñas, porque el token tiene 256 bits aleatorios: no hay diccionario que probar.
    """
    PREFIJO_TOKEN = "gp_"  # nosec B105 - prefijo público que identifica el tipo de token, no un secreto

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tokens_api")
    huella = models.CharField(max_length=64, unique=True, editable=False)
    prefijo = models.CharField(max_length=12, editable=False, help_text="Inicio del token, para identificarlo en la bitácora.")
    creado = models.DateTimeField(auto_now_add=True)
    expira = models.DateTimeField()
    revocado = models.BooleanField(default=False)

    class Meta:
        verbose_name = "token de API"
        verbose_name_plural = "tokens de API"

    def __str__(self):
        return f"{self.prefijo}… ({self.usuario})"

    @staticmethod
    def calcular_huella(token: str) -> str:
        import hashlib

        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @classmethod
    def emitir(cls, usuario, dias: int):
        """Crea un token y devuelve (token_en_claro, registro). El token en claro no se guarda."""
        import secrets
        from datetime import timedelta

        from django.utils import timezone

        token = cls.PREFIJO_TOKEN + secrets.token_urlsafe(32)
        registro = cls.objects.create(usuario=usuario, huella=cls.calcular_huella(token),
                                      prefijo=token[:10], expira=timezone.now() + timedelta(days=dias))
        return token, registro

    @classmethod
    def autenticar(cls, token: str):
        """Devuelve el registro si el token es válido, vigente y de un usuario activo; si no, None."""
        from django.utils import timezone

        if not token or not token.startswith(cls.PREFIJO_TOKEN) or len(token) > 100:
            return None
        registro = (cls.objects.select_related("usuario", "usuario__perfil")
                    .filter(huella=cls.calcular_huella(token)).first())
        if (registro is None or registro.revocado or registro.expira <= timezone.now()
                or not registro.usuario.is_active):
            return None
        return registro
