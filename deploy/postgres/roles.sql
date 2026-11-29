-- ES4-C3: privilegios mínimos en PostgreSQL para El Gran Poeta.
-- Ejecutar como superusuario DESPUÉS de cada `migrate` (las tablas deben existir).
--   psql -v ON_ERROR_STOP=1 -d gran_poeta -f deploy/postgres/roles.sql
--
-- Tres roles con responsabilidades separadas:
--   gran_poeta_owner     dueño de las tablas; solo lo usa `migrate` (DDL). Nunca la aplicación.
--   gran_poeta_app       el que usa la aplicación: DML sin DDL. En la bitácora solo SELECT e INSERT,
--                        así la inmutabilidad no depende solo del ORM: la impone el motor.
--   gran_poeta_retencion lo usa `aplicar_retencion`: puede borrar registros vencidos y anular la
--                        columna ip, y nada más (privilegio a nivel de columna).
-- Las contraseñas se asignan fuera de este archivo:  ALTER ROLE gran_poeta_app PASSWORD '...';

DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'gran_poeta_app') THEN
    CREATE ROLE gran_poeta_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'gran_poeta_retencion') THEN
    CREATE ROLE gran_poeta_retencion LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
  END IF;
END $$;

-- Nadie crea objetos en el esquema público salvo el dueño.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO gran_poeta_app, gran_poeta_retencion;

-- Aplicación: lectura y escritura de datos, sin DDL.
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO gran_poeta_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO gran_poeta_app;

-- Bitácora inmutable a nivel de motor: ni la aplicación puede alterarla o borrarla.
REVOKE UPDATE, DELETE, TRUNCATE ON inventario_registroauditoria FROM gran_poeta_app;
-- El historial de migraciones no es asunto de la aplicación.
REVOKE INSERT, UPDATE, DELETE ON django_migrations FROM gran_poeta_app;

-- Retención: solo lo necesario para la política de 90/365 días.
GRANT SELECT, INSERT, DELETE ON inventario_registroauditoria TO gran_poeta_retencion;  -- INSERT: su propio evento
GRANT UPDATE (ip) ON inventario_registroauditoria TO gran_poeta_retencion;
