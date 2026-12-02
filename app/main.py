import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import db, settings
from app.api.webhook import router
from app.services import notify, reminders

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("garage")


async def _bucle_recordatorios():
    while True:
        try:
            await asyncio.to_thread(reminders.procesar_pendientes)
        except Exception:
            log.exception("Error procesando recordatorios")
        await asyncio.sleep(settings.REMINDER_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app):
    db.init_db()
    if notify.modo() == "dry-run":
        log.warning("WhatsApp en DRY-RUN: no se envía nada real (faltan WHATSAPP_TOKEN / WHATSAPP_PHONE_NUMBER_ID)")
    if not settings.ADMIN_PHONES:
        log.warning("ADMIN_PHONES vacío: nadie podrá usar los comandos de administración")
    if not settings.WHATSAPP_APP_SECRET:
        log.warning("WHATSAPP_APP_SECRET vacío: no se valida la firma de los webhooks; configura el secreto de Meta en producción")
    if not settings.ANTHROPIC_API_KEY:
        log.warning("ANTHROPIC_API_KEY vacío: el agente no podrá responder con IA")
    tarea = asyncio.create_task(_bucle_recordatorios())
    yield
    tarea.cancel()


app = FastAPI(title="Garage Detailing", lifespan=lifespan)
app.include_router(router)


@app.get("/")
@app.get("/health")
def health():
    return {"status": "ok", "whatsapp": notify.modo(),
            "claude": "configurado" if settings.ANTHROPIC_API_KEY else "sin-clave"}
