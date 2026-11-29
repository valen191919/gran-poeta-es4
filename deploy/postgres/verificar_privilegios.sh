#!/usr/bin/env bash
# ES4-C3: verifica en el motor que los privilegios son los esperados (lo ejecuta el pipeline CI).
# Variables: PGHOST, PGPORT, PGDATABASE, APP_PASSWORD, RET_PASSWORD
set -u
fallos=0
probar() {  # probar <rol> <clave> <descripción> <esperado: PERMITIDO|DENEGADO> <sql>
  local rol=$1 clave=$2 desc=$3 esperado=$4 sql=$5 obtenido
  if PGPASSWORD="$clave" psql -U "$rol" -v ON_ERROR_STOP=1 -qtAc "$sql" >/dev/null 2>/tmp/pg_err; then
    obtenido=PERMITIDO
  else
    grep -q "permission denied\|must be owner" /tmp/pg_err && obtenido=DENEGADO || obtenido="ERROR: $(head -c 120 /tmp/pg_err)"
  fi
  if [ "$obtenido" = "$esperado" ]; then marca=OK; else marca=FALLA; fallos=$((fallos+1)); fi
  printf '%-5s | %-22s | %-48s | esperado=%-9s obtenido=%s\n' "$marca" "$rol" "$desc" "$esperado" "$obtenido"
}
A=gran_poeta_app; R=gran_poeta_retencion
probar $A "$APP_PASSWORD" "Leer stock"                         PERMITIDO "SELECT count(*) FROM inventario_stock"
probar $A "$APP_PASSWORD" "Insertar en la bitácora"             PERMITIDO "INSERT INTO inventario_registroauditoria (fecha, usuario_texto, accion, resultado, detalle) VALUES (now(), 'ci', 'PRUEBA_CI', 'OK', '{}')"
probar $A "$APP_PASSWORD" "Modificar la bitácora"               DENEGADO  "UPDATE inventario_registroauditoria SET accion = 'ALTERADO'"
probar $A "$APP_PASSWORD" "Borrar la bitácora"                  DENEGADO  "DELETE FROM inventario_registroauditoria"
probar $A "$APP_PASSWORD" "Vaciar la bitácora (TRUNCATE)"       DENEGADO  "TRUNCATE inventario_registroauditoria"
probar $A "$APP_PASSWORD" "Eliminar una tabla (DROP)"           DENEGADO  "DROP TABLE inventario_stock"
probar $A "$APP_PASSWORD" "Crear una tabla (CREATE)"            DENEGADO  "CREATE TABLE intruso (id int)"
probar $R "$RET_PASSWORD" "Anular la IP de registros vencidos"  PERMITIDO "UPDATE inventario_registroauditoria SET ip = NULL WHERE fecha < now() - interval '90 days'"
probar $R "$RET_PASSWORD" "Cambiar la acción de un registro"    DENEGADO  "UPDATE inventario_registroauditoria SET accion = 'ALTERADO'"
probar $R "$RET_PASSWORD" "Leer el stock"                       DENEGADO  "SELECT count(*) FROM inventario_stock"
echo "Resultado: $fallos discrepancias."
exit $fallos
