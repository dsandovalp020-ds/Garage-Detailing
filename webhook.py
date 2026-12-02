import hashlib
import hmac
import json

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, Response

from app import bot, settings

router = APIRouter()


@router.get("/webhook")
def verificar(mode: str = Query(None, alias="hub.mode"),
              token: str = Query(None, alias="hub.verify_token"),
              challenge: str = Query(None, alias="hub.challenge")):
    """Verificación inicial de Meta al registrar el webhook."""
    if (mode == "subscribe" and settings.WHATSAPP_VERIFY_TOKEN
            and hmac.compare_digest(token or "", settings.WHATSAPP_VERIFY_TOKEN)):
        return Response(content=challenge or "", media_type="text/plain")
    raise HTTPException(status_code=403, detail="Token de verificación inválido")


@router.post("/webhook")
async def recibir(request: Request, background: BackgroundTasks):
    cuerpo = await request.body()
    if settings.WHATSAPP_APP_SECRET:
        esperado = "sha256=" + hmac.new(settings.WHATSAPP_APP_SECRET.encode(), cuerpo, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(request.headers.get("X-Hub-Signature-256", ""), esperado):
            raise HTTPException(status_code=403, detail="Firma inválida")
    try:
        payload = json.loads(cuerpo or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="JSON inválido")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Formato de webhook inválido")
    # Se responde 200 rápido y se procesa en segundo plano (Meta reintenta si tardas).
    for m in bot.extraer_mensajes(payload):
        background.add_task(bot.procesar_mensaje, **m)
    return {"received": True}
