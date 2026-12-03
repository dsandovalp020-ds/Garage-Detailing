"""Recibos de pago en PDF. Es un comprobante de pago, NO una factura electrónica de la DIAN.

El equipo lo emite con /recibo (queda guardado en la orden: valor, medio de pago y fecha) y se envía
al cliente por WhatsApp como documento. El PDF no se guarda: se regenera desde la base cuando se pide.
"""
import re
from datetime import datetime

from app import db, settings
from app.errors import ErrorNegocio
from app.services import notify, orders

MEDIOS = {"efectivo": "Efectivo", "nequi": "Nequi", "daviplata": "Daviplata", "transferencia": "Transferencia",
          "bancolombia": "Transferencia Bancolombia", "tarjeta": "Tarjeta", "datafono": "Tarjeta"}
AVISO_LEGAL = "Este documento es un comprobante de pago. No es una factura electrónica de venta."


def parsear_valor(texto):
    """'180000', '180.000', '$180.000' o '180k' -> 180000. None si no es un valor válido."""
    t = (texto or "").strip().lower().replace("$", "")
    mil = t.endswith("k")
    digitos = re.sub(r"\D", "", t[:-1] if mil else t)
    if not digitos:
        return None
    valor = int(digitos) * (1000 if mil else 1)
    return valor if valor > 0 else None


def pesos(valor):
    return "$" + f"{valor:,.0f}".replace(",", ".")


def precio_servicio(codigo):
    for s in settings.SERVICIOS:
        if s["codigo"] == codigo:
            return s.get("precio")
    return None


def _datos(numero):
    d = orders.obtener(numero)
    if not d:
        raise ErrorNegocio(f"No existe la orden {numero}")
    return d


def emitir(numero, valor=None, medio="", actor="admin"):
    """Registra el pago en la orden y envía el PDF al cliente. Devuelve (datos, enviado)."""
    d = _datos(numero)
    if d["estado"] == "cancelada":
        raise ErrorNegocio("La orden está cancelada; no se le puede emitir recibo")
    valor = valor or precio_servicio(d["servicio_codigo"])
    if not valor:
        raise ErrorNegocio(f"Falta el valor. Uso: /recibo {d['numero']} VALOR [medio de pago]")
    medio_txt = MEDIOS.get((medio or "").strip().lower(), (medio or "").strip().capitalize())
    ahora = settings.iso(settings.now())
    with db.tx() as c:
        c.execute("UPDATE ordenes SET valor=?, medio_pago=?, pagado_en=?, actualizado_en=? WHERE id=?",
                  (valor, medio_txt, ahora, ahora, d["id"]))
        c.execute("INSERT INTO historial_estados(orden_id, estado_anterior, estado_nuevo, actor, nota, creado_en) "
                  "VALUES(?,?,?,?,?,?)", (d["id"], d["estado"], d["estado"], actor,
                                         f"Recibo emitido por {pesos(valor)}" + (f" ({medio_txt})" if medio_txt else ""), ahora))
    d = _datos(numero)
    return d, enviar(d)


def enviar(d):
    """Envía el PDF del recibo de la orden al cliente. True si WhatsApp lo aceptó."""
    nombre = f"Recibo-{d['numero']}.pdf"
    caption = f"Recibo de pago {d['numero']} · {d['servicio']} · {pesos(d['valor'])}"
    return notify.enviar_documento(d["cliente_tel"], generar_pdf(d), nombre, caption, origen="sistema")


def recibos_del_cliente(cliente_id, limite=5):
    with db.conn() as c:
        nums = [r["numero"] for r in c.execute(
            "SELECT numero FROM ordenes WHERE cliente_id=? AND valor IS NOT NULL ORDER BY pagado_en DESC LIMIT ?",
            (cliente_id, limite))]
    return [orders.obtener(n) for n in nums]


def _txt(s):
    """Las fuentes base del PDF solo cubren latin-1 (incluye tildes y ñ); lo demás (emojis) se omite."""
    return " ".join(str(s or "").encode("latin-1", "ignore").decode("latin-1").split())


def generar_pdf(d):
    from fpdf import FPDF

    neg = settings.TALLER.get("negocio", {})
    pagado = datetime.fromisoformat(d["pagado_en"]) if d.get("pagado_en") else settings.now()
    pdf = FPDF(format="A5")
    pdf.set_margins(12, 12, 12)
    pdf.set_auto_page_break(True, 12)
    pdf.add_page()

    def linea(texto, size=10, estilo="", align="L", alto=6):
        pdf.set_font("Helvetica", estilo, size)
        pdf.multi_cell(0, alto, _txt(texto), align=align, new_x="LMARGIN", new_y="NEXT")

    linea(neg.get("nombre") or "Garage Detailing", 16, "B", "C", 8)
    for k in ("nit", "direccion", "telefono"):
        if neg.get(k):
            linea(("NIT " if k == "nit" else "") + neg[k], 9, align="C", alto=5)
    pdf.ln(3)
    linea("RECIBO DE PAGO", 13, "B", "C", 7)
    linea(f"No. {d['numero']}", 10, align="C")
    pdf.ln(2)
    pdf.set_draw_color(180, 180, 180)
    pdf.line(12, pdf.get_y(), pdf.w - 12, pdf.get_y())
    pdf.ln(3)

    filas = [("Fecha", f"{pagado:%d/%m/%Y %I:%M %p}".replace("AM", "a. m.").replace("PM", "p. m.")),
             ("Cliente", d.get("cliente") or "-"), ("Teléfono", "+" + d["cliente_tel"]),
             ("Vehículo", d.get("vehiculo") or "-")]
    for k, v in filas:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(28, 6, _txt(k + ":"))
        pdf.set_font("Helvetica", "", 10)
        pdf.multi_cell(0, 6, _txt(v), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    ancho = pdf.w - 24
    pdf.set_fill_color(235, 235, 235)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(ancho - 35, 7, _txt("Servicio"), border=1, fill=True)
    pdf.cell(35, 7, _txt("Valor"), border=1, fill=True, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(ancho - 35, 7, _txt(d["servicio"]), border=1)
    pdf.cell(35, 7, _txt(pesos(d["valor"])), border=1, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(ancho - 35, 8, _txt("TOTAL PAGADO"), border=1, align="R")
    pdf.cell(35, 8, _txt(pesos(d["valor"])), border=1, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    if d.get("medio_pago"):
        linea(f"Medio de pago: {d['medio_pago']}", 10)
    pdf.ln(6)
    linea("¡Gracias por confiar en nosotros!", 10, "B", "C")
    pdf.ln(2)
    linea(AVISO_LEGAL, 7, "I", "C", 4)
    return bytes(pdf.output())
