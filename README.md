# Sistema de Gestión de Productos y Bodegas — Librería "El Gran Poeta"

Proyecto de la asignatura Desarrollo Seguro (IEC-N6-C1) — Evaluaciones Sumativas 2 y 3.
Grupo 3: Nicolás Huenullanca, Lucas Tirado y Valentina Roldán.

## Qué incluye

| Archivo | Propósito | Criterio |
|---|---|---|
| `inventario/validators.py` | Validadores reutilizables (tipo, formato, longitud, rango, valores permitidos, reglas de negocio) | 2.1.3.5 / 2.1.3.6 |
| `inventario/services.py` | Reglas de negocio de movimientos, bodegas e informes; transacciones atómicas | 2.1.3.6 / 2.1.2.4 |
| `inventario/permisos.py` | Autorización por rol del lado servidor (Jefe de Bodega / Bodeguero) | 2.1.2.4 |
| `inventario/auth_backend.py` | Login con bloqueo temporal por usuario+IP, usuario global e IP global | 2.1.2.4 / 2.1.6 |
| `inventario/auditoria.py` | Bitácora de eventos sin secretos + filtro de logs | 2.1.1 / 2.1.4 |
| `inventario/admin.py` | Panel de administración con auditoría de cambios de rol y privilegios | 2.1.4 |
| `inventario/middleware.py` | Content-Security-Policy y `Cache-Control: no-store` en sesiones autenticadas | 2.1.4 / 2.1.6 |
| `inventario/static/` | Hoja de estilos propia servida con WhiteNoise (sin CDN de terceros) | 2.1.4 |
| `inventario/models.py` | Modelos con restricciones en BD y política de retención de la bitácora | 2.1.2.3 / 2.1.4 |
| `config/entorno.py` | Lectura del `.env` y validación de la `SECRET_KEY` | 2.1.4 |
| `inventario/tests/` | 143 pruebas (74 de la ES2 + 45 de la ES3 + 24 de la ES4) | 2.1.3.6 / 2.1.4.2 |
| `.github/workflows/ci.yml` | Pipeline DevSecOps: Gitleaks, Bandit, pip-audit, pruebas, cobertura, SonarQube | 2.1.2.3 |

## Correcciones de la Evaluación Sumativa 3 (protección de datos sensibles)

Versión fusionada del equipo. Cada cambio está marcado en el código con `ES3-Cn` y tiene sus pruebas
en `inventario/tests/test_es3_datos_sensibles.py`, `test_datos_sensibles.py` o `test_interfaz.py`.

| Id | Problema corregido | Archivos | Pruebas |
|---|---|---|---|
| ES3-C1 | El filtro de logs no enmascaraba secretos en los argumentos del mensaje | `auditoria.py` | `C1FiltroLogsTests` |
| ES3-C2 | Cambios de rol y privilegios en `/admin/` no quedaban en la bitácora | `admin.py` | `C2AuditoriaAdminTests` |
| ES3-C3 | IP de trabajadores conservada indefinidamente | `models.py`, `commands/aplicar_retencion.py`, `settings.py` | `C3RetencionBitacoraTests` |
| ES3-C4 | Contraseñas con PBKDF2 (por defecto) en vez de Argon2id | `settings.py`, `requirements.txt` | `C4HashContrasenasTests` |
| ES3-C5 | Intentos de login con usuario malformado no se auditaban | `forms.py`, `auditoria.py` | `C5LoginMalformadoTests` |
| ES3-C6 | Un tercero podía bloquear cualquier cuenta (DoS por bloqueo) | `auth_backend.py`, `settings.py` | `C6BloqueoPorOrigenTests` |
| ES3-C7 | `.env` no se leía, `SECRET_KEY` débil aceptada, `cargar_demo` usable en producción, BD sin TLS | `config/entorno.py`, `settings.py`, `cargar_demo.py`, `.env.example` | `C7GestionSecretosTests` |
| ES3-C8 | Sin CSP y estilos desde un CDN de terceros | `middleware.py`, `settings.py` (WhiteNoise), plantillas, `static/` | `CabecerasTests`, `RecursosLocalesTests` |
| ES3-C9 | Páginas autenticadas (informes) guardadas en la caché del navegador | `middleware.py` | `CabecerasTests` |
| ES3-C10 | Sin cambio de contraseña propio (solo vía panel de administración) | `views.py` (`CambiarClaveView`), `urls.py` | `CambioClaveTests` |
| ES3-C11 | Panel de administración en la ruta por defecto `/admin/` | `config/urls.py`, `settings.py` (`ADMIN_URL`), `middleware.py` | `C11RutaAdminTests` |

## Evidencia de la ES3

`evidencia_es3/` contiene:
- `sondas/test_zz_sonda.py`: pruebas de concepto P1–P10, ejecutables sobre cualquier versión.
- `salidas/`: resultados de las sondas en las tres versiones (original ES2, intermedia y fusionada),
  Bandit, pip-audit, `check --deploy`, cabeceras HTTP, pruebas y cobertura.
- `escaneos_version_intermedia/`: ZAP, Nikto, Nmap y sqlmap sobre la versión intermedia.
- `escaneos_version_fusionada/`: carpeta para los escaneos finales (ver Anexo B del informe).

## Evaluación Sumativa 4: API, base de datos y CI/CD

| Id | Control | Archivos | Pruebas o evidencia |
|---|---|---|---|
| ES4-C1 | API JSON `/api/v1/` con token Bearer (guardado como huella SHA-256, con vencimiento y revocación), roles, validación, límite de tasa y auditoría | `inventario/api.py`, `models.py` (`TokenApi`), comandos `emitir_token_api` y `revocar_token_api` | `test_es4_api.py` (24 pruebas) |
| ES4-C2 | Cliente que consume la API de forma segura (solo HTTPS, token por variable de entorno, tiempo de espera, validación de la respuesta) | `herramientas/cliente_api.py` | `evidencia_es4/consumo_api.txt` |
| ES4-C3 | Privilegios mínimos en PostgreSQL: la aplicación no puede alterar ni borrar la bitácora ni ejecutar DDL | `deploy/postgres/roles.sql`, `verificar_privilegios.sh` | Job 2 del pipeline, `evidencia_es4/privilegios_postgresql.txt` |
| ES4-C4 | Imagen Docker sin root ni secretos, servida con gunicorn | `Dockerfile`, `.dockerignore` | Job 3 del pipeline (Trivy y prueba de humo) |
| ES4-C5 | Pipeline CI/CD de 4 etapas con entrega a GHCR en el ambiente `staging` | `.github/workflows/ci.yml` | Ejecuciones en GitHub Actions |

### Uso de la API

```bash
python manage.py emitir_token_api bodeguero.uno --dias 7     # muestra el token UNA vez
export GP_API_TOKEN=gp_...                                    # PowerShell: $env:GP_API_TOKEN="gp_..."
python herramientas/cliente_api.py BOD-001                    # consulta de stock
curl -X POST -H "Authorization: Bearer $GP_API_TOKEN" -H "Content-Type: application/json" \
     -d '{"origen":"BOD-001","destino":"BOD-002","items":[{"producto":"9789561212343","cantidad":2}]}' \
     http://127.0.0.1:8000/api/v1/movimientos/
python manage.py revocar_token_api gp_XXXXXXX                 # prefijo que aparece en la bitácora
```

### Ejecutar la imagen publicada

```bash
docker pull ghcr.io/<usuario>/<repositorio>:staging
docker run --rm -p 8000:8000 -e DJANGO_SECRET_KEY="$(openssl rand -base64 48)" -e DJANGO_SSL_REDIRECT=0 \
  ghcr.io/<usuario>/<repositorio>:staging sh -c "python manage.py migrate && exec gunicorn config.wsgi:application --bind 0.0.0.0:8000"
```

Los usuarios se **desactivan**, no se eliminan: con el rol `gran_poeta_app`, eliminar un usuario
fallaría a propósito, porque obligaría a modificar la bitácora inmutable (`usuario_id` quedaría nulo).

## Requisitos

- Python 3.12 o superior (probado con 3.13 y 3.15). En Python 3.15 `requirements-dev.txt` omite Bandit,
  porque su dependencia PyYAML aún no publica binarios para esa versión; el CI (Python 3.12) sí lo ejecuta.
- No se requiere PostgreSQL para desarrollo: con `DB_NAME` vacío se usa SQLite local.

## Ejecución local en Windows (PowerShell)

```powershell
# 1. Crear y activar el entorno virtual
python -m venv venv
venv\Scripts\activate

# 2. Instalar dependencias
pip install -r requirements-dev.txt

# 3. Crear el archivo .env a partir del ejemplo
copy .env.example .env
#    Edite .env: para desarrollo ponga DJANGO_DEBUG=1 y deje DB_NAME vacío.
#    Para generar una SECRET_KEY robusta:
python -c "import secrets; print(secrets.token_urlsafe(64))"
#    Para definir la variable de entorno
export DJANGO_SECRET_KEY="contraseña que se generó"

# 4. Migraciones, datos de demostración (solo con DJANGO_DEBUG=1) y servidor
python manage.py migrate
python manage.py cargar_demo
python manage.py runserver
```

En Linux/macOS, active el entorno con `source venv/bin/activate` y use `cp` en lugar de `copy`.

## Verificación de las correcciones

```powershell
# Todas las pruebas (PowerShell)
$env:DJANGO_TESTING="1"; python manage.py test -v 2

# Solo las pruebas de la ES3
$env:DJANGO_TESTING="1"; python manage.py test inventario.tests.test_es3_datos_sensibles -v 2

# Cobertura
$env:DJANGO_TESTING="1"; coverage run manage.py test; coverage report --include="inventario/*" --omit="inventario/tests/*,inventario/migrations/*,inventario/management/*"

# Análisis estático y de dependencias
bandit -r inventario config -x inventario/tests
pip-audit -r requirements.txt
```

## Panel de administración en ruta propia

Defina `DJANGO_ADMIN_URL` (debe terminar en `/`), por ejemplo `gestion-interna-7f3a/`. La excepción de
la CSP para el panel sigue esa misma ruta. El segundo factor (2FA) queda como mejora planificada.

## Archivos estáticos

WhiteNoise sirve la hoja de estilos desde la propia app. En producción ejecute
`python manage.py collectstatic` (destino: `staticfiles/`).

## Política de retención de la bitácora

```powershell
python manage.py aplicar_retencion
```

Elimina la IP de los registros con más de `RETENCION_IP_DIAS` (90) y purga los registros con más
de `RETENCION_AUDITORIA_DIAS` (365). Deja un registro `RETENCION_AUDITORIA` con las cantidades.
En producción debe programarse una vez al día (Programador de tareas de Windows o cron).

## Alcance de las pruebas

Todas las pruebas y análisis de la ES3 se ejecutaron en un **ambiente local controlado**
(SQLite, servidor de desarrollo, datos ficticios). La configuración para PostgreSQL con TLS y
HTTPS está preparada en `settings.py`, pero **no se ha desplegado** en un servidor.
