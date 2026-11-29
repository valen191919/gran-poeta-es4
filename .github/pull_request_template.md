## Descripción
<!-- Qué cambia y por qué (historia de usuario: HU-xx) -->

## Lista de revisión de seguridad
- [ ] ¿Se guarda o registra algún secreto (contraseña, token, clave, `.env`)?
- [ ] ¿Las entradas nuevas se validan en el servidor (tipo, formato, longitud, rango, reglas de negocio)?
- [ ] ¿Hay pruebas válidas, inválidas y de borde para lo que cambió?
- [ ] ¿Cada vista o servicio nuevo verifica el rol del lado del servidor?
- [ ] ¿Los datos de prueba son sintéticos?
- [ ] `pip-audit`, Bandit y las pruebas pasan en el pipeline
