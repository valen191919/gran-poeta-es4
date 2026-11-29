"""
Configuración del proyecto "Sistema de Gestión de Productos y Bodegas"
Librería El Gran Poeta – Desarrollo Seguro (ES2, actualizado en ES3).
Los cambios de la ES3 se marcan en el código con "ES3-Cn" (n = número de corrección).

Principios aplicados:
  * Ningún secreto queda en el código: SECRET_KEY y credenciales de BD se
    leen desde variables de entorno (control ONF-03 del informe).
  * DEBUG desactivado por defecto (se habilita solo de forma explícita).
  * Cookies de sesión y CSRF protegidas, cabeceras de seguridad activas
    cuando el sistema no corre en modo desarrollo.
"""
import os
from pathlib import Path
import sys

from django.core.exceptions import ImproperlyConfigured

from .entorno import cargar_env, validar_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent

# ES3-C7: el .env se lee realmente (antes .env.example indicaba copiarlo, pero nada lo cargaba y
# los secretos terminaban escritos en la terminal o con valores débiles como "prueba").
if os.environ.get("DJANGO_TESTING") != "1":
    cargar_env(BASE_DIR / ".env")


def _env_bool(nombre: str, por_defecto: bool = False) -> bool:
    return os.environ.get(nombre, str(por_defecto)).strip().lower() in {"1", "true", "si", "sí", "yes"}


DEBUG = _env_bool("DJANGO_DEBUG", False)

# ES3-C7: además de exigirla, se rechaza una SECRET_KEY débil fuera de desarrollo.
SECRET_KEY = validar_secret_key(os.environ.get("DJANGO_SECRET_KEY"), debug=DEBUG,
                                pruebas=os.environ.get("DJANGO_TESTING") == "1")

ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "inventario.apps.InventarioConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # ES3-C8: los estáticos (hoja de estilos propia) se sirven desde la app, sin CDN de terceros.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # ES3-C8 / ES3-C9: Content-Security-Policy y Cache-Control: no-store en sesiones autenticadas.
    "inventario.middleware.CabecerasSeguridadMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,  # autoescape activo por defecto (codificación de salida)
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# Base de datos: PostgreSQL en producción; SQLite para desarrollo local y pruebas automatizadas.
# ES4: DB_EN_PRUEBAS=1 permite correr las pruebas sobre PostgreSQL (job del pipeline CI).
if os.environ.get("DB_NAME") and (os.environ.get("DJANGO_TESTING") != "1"
                                  or os.environ.get("DB_EN_PRUEBAS") == "1"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["DB_NAME"],
            "USER": os.environ.get("DB_USER", ""),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", "localhost"),
            "PORT": os.environ.get("DB_PORT", "5432"),
            "CONN_MAX_AGE": 60,
            # ES3-C7: credenciales y datos viajan cifrados entre la app y PostgreSQL.
            "OPTIONS": {"sslmode": os.environ.get("DB_SSLMODE", "require")},
        }
    }
elif os.environ.get("DJANGO_TESTING") == "1" and "test" in sys.argv:
    # Solo en pruebas automatizadas usa memoria RAM para velocidad
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    }
else:
    # Para desarrollo, migraciones y comandos usa archivo local persistente
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
# Autenticación: backend propio con bloqueo por intentos fallidos (HU-01).
AUTHENTICATION_BACKENDS = ["inventario.auth_backend.BackendConBloqueo"]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "inicio"
LOGOUT_REDIRECT_URL = "login"

# ES3-C4: Argon2id (ganador de la Password Hashing Competition, recomendado por OWASP) como
# algoritmo principal. PBKDF2 se mantiene SOLO para verificar hashes antiguos: Django los
# re-calcula con Argon2id automáticamente en el siguiente inicio de sesión exitoso.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Parámetros de negocio / seguridad centralizados (ANF del proyecto).
BLOQUEO_MAX_INTENTOS = 5
BLOQUEO_VENTANA_MINUTOS = 15
# ES4-C1: API JSON
API_LIMITE_POR_MINUTO = int(os.environ.get("API_LIMITE_POR_MINUTO", "60"))
API_MAX_CUERPO_BYTES = 4096
API_TOKEN_DIAS_MAX = 30
# ES4: detrás de un proxy inverso que termina TLS, confiar en X-Forwarded-Proto SOLO si se declara.
if os.environ.get("DJANGO_DETRAS_DE_PROXY") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
BLOQUEO_MAX_INTENTOS_USUARIO = 20  # ES3-C6: tope por usuario desde cualquier IP
BLOQUEO_MAX_INTENTOS_IP = 20       # ES3-C6: tope por IP contra cualquier usuario
# ES3-C3: plazos de conservación de la bitácora (datos personales de trabajadores).
RETENCION_IP_DIAS = int(os.environ.get("RETENCION_IP_DIAS", "90"))
RETENCION_AUDITORIA_DIAS = int(os.environ.get("RETENCION_AUDITORIA_DIAS", "365"))
MOVIMIENTO_MAX_CANTIDAD = 10_000
MOVIMIENTO_MAX_ITEMS = 50
INFORME_MAX_DIAS = 366

# Sesiones y cookies
SESSION_COOKIE_AGE = 30 * 60
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # En pruebas automatizadas el cliente de Django usa HTTP; en producción se fuerza HTTPS.
    SECURE_SSL_REDIRECT = _env_bool("DJANGO_SSL_REDIRECT", os.environ.get("DJANGO_TESTING") != "1")
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

LANGUAGE_CODE = "es-cl"
TIME_ZONE = "America/Santiago"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"   # destino de collectstatic en producción
WHITENOISE_USE_FINDERS = True            # también sirve los estáticos de la app sin collectstatic

# ES3-C11: ruta del panel de administración configurable (evita la ruta por defecto que prueban
# los escáneres). La usa config/urls.py y también el middleware de CSP para su excepción.
ADMIN_URL = os.environ.get("DJANGO_ADMIN_URL", "admin/").strip().lstrip("/")
if not ADMIN_URL.endswith("/") or ADMIN_URL == "/":
    raise ImproperlyConfigured("DJANGO_ADMIN_URL debe ser una ruta no vacía terminada en '/'.")
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Registro de eventos: los secretos se enmascaran antes de escribirse.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "sin_secretos": {"()": "inventario.auditoria.FiltroDatosSensibles"},
    },
    "formatters": {
        "auditoria": {"format": "%(asctime)s %(levelname)s [%(name)s] %(message)s"},
    },
    "handlers": {
        "consola": {
            "class": "logging.StreamHandler",
            "formatter": "auditoria",
            "filters": ["sin_secretos"],
        },
    },
    "loggers": {
        "auditoria": {"handlers": ["consola"], "level": os.environ.get("AUDIT_LOG_LEVEL", "INFO"), "propagate": False},
    },
}
