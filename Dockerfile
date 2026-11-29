# ES4-C4: imagen de entrega del sistema El Gran Poeta.
# - Base slim, sin compiladores; usuario sin privilegios (UID 10001).
# - Ningún secreto en la imagen: SECRET_KEY, contraseñas y hosts llegan por variables de entorno.
# - Servidor de producción gunicorn (no publica su versión en la cabecera Server).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin app && chown app:app /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY --chown=app:app . .

# collectstatic necesita una SECRET_KEY válida solo durante la construcción; no queda en la imagen.
RUN DJANGO_DEBUG=0 DJANGO_SECRET_KEY="solo-para-collectstatic-$(python -c 'import secrets;print(secrets.token_hex(32))')" \
    python manage.py collectstatic --noinput -v0 && chown -R app:app /app/staticfiles

USER app
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--access-logfile", "-"]
