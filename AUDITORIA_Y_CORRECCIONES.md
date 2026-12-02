# Auditoría técnica — Garage Detailing Railway MVP

## Resultado de pruebas
- Compilación Python: correcta.
- Suite automatizada: 23/23 pruebas aprobadas.

## Cambios aplicados
- Webhook: valida formato JSON y maneja payload inválido con HTTP 400.
- Healthcheck: se conserva `/` y se agrega `/health`.
- Inicio: advertencias explícitas cuando faltan credenciales o secreto de firma.

## Pendientes antes de producción
1. Railway Variables: `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `ANTHROPIC_API_KEY`, `ADMIN_PHONES`.
2. Montar volumen Railway en `/data` y mantener una sola réplica (SQLite).
3. Confirmar versión Graph API compatible y vigente.
4. Configurar plantillas WhatsApp aprobadas por Meta para eventos fuera de ventana de 24 horas.
5. Revisar datos de ejemplo en servicios, horario y técnicos.
6. No subir secretos a GitHub; revocar y regenerar los expuestos.

Las pruebas no verifican conexión real a la API de Claude, WhatsApp/Meta ni Railway.

## Cambio posterior: migración de OpenAI a Claude
- `app/services/agent.py` ahora usa la Messages API de Claude (herramientas con `input_schema`, bloques `tool_use`/`tool_result`, `is_error`, historial normalizado a turnos alternados).
- Variables nuevas: `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`. Se eliminaron `OPENAI_API_KEY` y `OPENAI_MODEL`.
- `GET /` y `GET /health` devuelven `"claude": "configurado" | "sin-clave"` (antes `"openai"`). `/health` no existía en el código de la versión anterior a pesar de lo indicado arriba; ahora sí.
- Suite: 28/28 pruebas. Sin llamadas reales a la API de Claude.
