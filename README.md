# Garage Detailing — CRM conversacional (MVP)

Agente de WhatsApp para **un solo taller**: FastAPI + SQLite (volumen de Railway) + WhatsApp Cloud API + API de Claude (Anthropic).

## Qué hace

| Función | Cómo funciona |
|---|---|
| Registro de clientes y vehículos | Conversacional (el LLM llama herramientas). El teléfono lo fija el servidor, el modelo nunca lo elige. |
| Agenda con disponibilidad | Horario, servicios y duraciones en `app/config/`. Se asigna el técnico libre menos cargado ese día. Transacción `BEGIN IMMEDIATE`: no hay dobles reservas. |
| Órdenes de servicio | `recibido → en_proceso → control_calidad → listo → entregado` (o `cancelada`), con transiciones validadas e historial por orden. Las crea y mueve el **equipo por WhatsApp** (comandos), no el cliente. |
| Aviso al técnico | Al agendar/cancelar una cita y al crear/reasignar una orden. |
| Recordatorios | 24 h y 2 h antes de la cita, desde `plantillas.json`. Reintenta 3 veces. Se cancelan solos si la cita se cancela o se convierte en orden. |
| Bloqueo, pausa e historial | Ver abajo. |

## Comandos del equipo (por WhatsApp)

Técnicos (teléfono en `technicians.json`): `/ordenes`, `/estado GD-… proceso|calidad|listo [nota]` (solo sus órdenes), `/agenda [AAAA-MM-DD]`.
Administración (`ADMIN_PHONES`): todo lo anterior sobre todos los técnicos, más `/recibir CITA_ID`, `/nueva PLACA SERVICIO [tecnico_id]`, `/asignar GD-… tecnico_id`, `/recibo GD-… VALOR [medio]` (envía al cliente el recibo de pago en PDF), `/pausar TEL|todos [min]`, `/reanudar TEL|todos`, `/bloquear TEL [motivo]`, `/desbloquear TEL`, `/historial TEL [n]`, `/control`.

## Control: bloqueo, pausa, historial

- **Bloqueado**: se ignora el número por completo (ni respuestas ni avisos).
- **Pausa por chat**: el bot calla (atiende una persona); recordatorios y avisos siguen. Puede vencer sola (`/pausar TEL 30`). El cliente puede provocarla pidiendo hablar con una persona (pausa 2 h y avisa a los admins).
- **Pausa global** (`/pausar todos`): el bot no responde a nadie y los recordatorios quedan retenidos hasta `/reanudar todos`.
- **Historial**: cada mensaje entrante/saliente queda en `mensajes` (`/historial TEL`); cada cambio de orden en `historial_estados`.

> No tuve acceso al código del agente de la Cámara; esto es una implementación propia de esos tres conceptos. Si quieres que se comporte exactamente igual, pásame ese código y lo alineo.

## Despliegue en Railway

1. Sube el repo y crea el servicio (usa el `Dockerfile`).
2. **Volumen**: añade uno y móntalo en `/data`. Sin volumen, la base se borra en cada deploy.
3. Variables: copia `.env.example`. Mínimas: `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `ANTHROPIC_API_KEY`, `ADMIN_PHONES`.
4. En Meta (WhatsApp → Configuración → Webhook): URL `https://TU-APP.up.railway.app/webhook`, el mismo verify token, suscripción al campo `messages`.
5. Revisa `GET /` (o `/health`): debe decir `"whatsapp": "configurado"`. Si dice `dry-run`, no se está enviando nada real.

**Mantén 1 réplica** (SQLite + el bucle de recordatorios viven en un solo proceso; ya va fijado en `railway.json`). Haz copias del volumen periódicamente.

## Modelo de IA

El agente llama directo a la Messages API de Claude (`requests`, sin SDK) con reintentos ante 429/5xx/529. El modelo se elige con `ANTHROPIC_MODEL`: `claude-sonnet-5-5` por defecto; `claude-haiku-5-5` es más barato y rápido si ves que alcanza para agendar sin errores. Si la API falla, el cliente recibe una disculpa y queda el error en el log.

## Plantillas de WhatsApp (importante)

WhatsApp solo permite texto libre si el destinatario escribió en las últimas 24 h. Los recordatorios y los avisos a técnicos casi siempre caen fuera de esa ventana, así que necesitan **plantillas aprobadas por Meta**:

1. `python scripts/exportar_plantillas.py` imprime cada cuerpo en formato `{{1}}, {{2}}…`.
2. Créalas en WhatsApp Manager (categoría *Utility*, idioma `es`).
3. Cuando estén aprobadas, escribe su nombre en el campo `"meta"` de `app/config/plantillas.json`. Mientras `"meta"` esté vacío se envía texto libre y fallará fuera de la ventana.

## Antes de usarlo con clientes reales — son valores míos, edítalos

- `app/config/servicios.json`: servicios y duraciones **inventados**.
- `app/config/taller.json`: horario (lun–vie 8–18, sáb 8–14), grilla de 30 min, anticipación 60 min.
- `app/config/technicians.json`: los técnicos 3 a 9 no tienen teléfono, así que quedan **inactivos** (no reciben citas). Al añadir su número y redesplegar se activan.
- No hay precios cargados; el bot deriva esas preguntas a una persona. El valor del recibo se escribe en `/recibo` (o se toma del campo opcional `"precio"` de `servicios.json`). El recibo es un comprobante de pago, **no** una factura electrónica DIAN.
- `taller.json` → `negocio`: nombre, NIT, dirección y teléfono que salen en el encabezado del recibo.

## Límites conocidos

- La disponibilidad se calcula solo con citas; una orden sin cita (walk-in) no bloquea al técnico.
- No hay servicios de varios días (el recubrimiento cerámico dura 8 h en una sola jornada).
- El cliente no confirma la cita respondiendo al recordatorio; si responde, lo atiende el agente.
- Solo mensajes de texto (audio e imágenes reciben una respuesta fija).
- Celulares de 10 dígitos que empiezan por 3 se completan con `DEFAULT_COUNTRY_CODE` (57).

## Desarrollo local

```bash
pip install -r requirements.txt
DB_PATH=./garage.db uvicorn app.main:app --reload   # sin credenciales corre en dry-run
python -m unittest discover -s tests -v              # 28 pruebas, solo librería estándar
```
