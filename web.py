#!/usr/bin/env python3
"""Interfaz web para la agenda de Garage Detailing (usa agendador.py)."""

from contextlib import closing
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
import hashlib
import hmac
import json
import os
import sqlite3

from agendador import abrir_agenda, agendar, cancelar, listar

DB = os.environ.get("CITAS_DB", "citas.db")
MAX_CUERPO = 10_000

PAGINA = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><title>Garage Detailing - Citas</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{{font-family:system-ui,sans-serif;max-width:760px;margin:2rem auto;padding:0 1rem;color:#222}}
fieldset{{margin-bottom:1.5rem}}label{{display:block;margin:.4rem 0 .2rem}}
input{{width:100%;padding:.4rem;box-sizing:border-box}}button{{margin-top:.6rem;padding:.4rem .9rem}}
table{{width:100%;border-collapse:collapse}}td,th{{border-bottom:1px solid #ddd;padding:.3rem;text-align:left}}
.msg{{padding:.6rem;background:#f2f6ff;border-left:4px solid #3a6ef0}}</style></head>
<body><h1>Citas - Garage Detailing</h1>{mensaje}
<fieldset><legend>Agendar cita</legend>
<form method="post" action="/agendar">
<label>Nombre<input name="nombre" required></label>
<label>Teléfono o contacto<input name="contacto" required></label>
<label>Servicio<input name="servicio" required></label>
<label>Fecha (AAAA-MM-DD)<input name="fecha" placeholder="2026-12-15" required></label>
<label>Hora (HH:00)<input name="hora" placeholder="10:00" required></label>
<button type="submit">Agendar</button></form></fieldset>
<fieldset><legend>Citas</legend>{tabla}</fieldset>
<fieldset><legend>Cancelar cita</legend>
<form method="post" action="/cancelar">
<label>Número de cita<input name="id" inputmode="numeric" required></label>
<button type="submit">Cancelar</button></form></fieldset>
</body></html>"""


def render(mensaje=""):
    with closing(abrir_agenda(DB)) as conexion:
        citas = listar(conexion)
    filas = "".join(
        "<tr>" + "".join(
            f"<td>{escape(str(valor))}</td>"
            for valor in (identificador, fecha_hora.replace("T", " "), nombre, contacto, servicio)
        ) + "</tr>"
        for identificador, nombre, contacto, servicio, fecha_hora in citas
    )
    tabla = (
        "<table><tr><th>N°</th><th>Fecha y hora</th><th>Nombre</th><th>Contacto</th><th>Servicio</th></tr>"
        f"{filas}</table>"
        if citas else "<p>No hay citas registradas.</p>"
    )
    bloque = f'<p class="msg">{escape(mensaje)}</p>' if mensaje else ""
    return PAGINA.format(mensaje=bloque, tabla=tabla).encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    def _enviar(self, codigo, cuerpo):
        self.send_response(codigo)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):
        if self.path.split("?")[0] == "/webhook":
            # Verificación de Meta: devuelve hub.challenge si el token coincide.
            q = parse_qs(urlparse(self.path).query)
            token = os.environ.get("META_VERIFY_TOKEN", "")
            if (token and q.get("hub.mode", [""])[0] == "subscribe"
                    and hmac.compare_digest(q.get("hub.verify_token", [""])[0], token)):
                self._texto(200, q.get("hub.challenge", [""])[0])
            else:
                self._texto(403, "Forbidden")
        elif self.path.split("?")[0] == "/":
            self._enviar(200, render())
        else:
            self._enviar(404, render("Página no encontrada."))

    def _texto(self, codigo, texto):
        cuerpo = texto.encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _webhook(self):
        largo = max(0, min(int(self.headers.get("Content-Length") or 0), 1_000_000))
        crudo = self.rfile.read(largo)
        secreto = os.environ.get("META_APP_SECRET", "")
        if secreto:
            esperado = "sha256=" + hmac.new(secreto.encode(), crudo, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(esperado, self.headers.get("X-Hub-Signature-256", "")):
                self._texto(403, "Firma inválida")
                return
        try:
            print("webhook:", json.dumps(json.loads(crudo)), flush=True)
        except ValueError:
            pass
        self._texto(200, "EVENT_RECEIVED")

    def do_POST(self):
        if self.path.split("?")[0] == "/webhook":
            try:
                self._webhook()
            except ValueError:
                self._texto(400, "Bad Request")
            return
        try:
            largo = max(0, min(int(self.headers.get("Content-Length") or 0), MAX_CUERPO))
        except ValueError:
            largo = 0
        cuerpo = self.rfile.read(largo).decode("utf-8", "replace")
        datos = {k: v[0] for k, v in parse_qs(cuerpo, keep_blank_values=True).items()}
        mensaje = ""
        try:
            with closing(abrir_agenda(DB)) as conexion:
                if self.path == "/agendar":
                    numero = agendar(
                        conexion,
                        datos.get("nombre", ""),
                        datos.get("contacto", ""),
                        datos.get("servicio", ""),
                        datos.get("fecha", "").strip(),
                        datos.get("hora", "").strip(),
                    )
                    mensaje = f"Cita agendada. Número de cita: {numero}"
                elif self.path == "/cancelar":
                    identificador = datos.get("id", "").strip()
                    if (identificador.isascii() and identificador.isdigit()
                            and len(identificador) <= 18 and cancelar(conexion, int(identificador))):
                        mensaje = "Cita cancelada."
                    else:
                        mensaje = "No se encontró esa cita."
                else:
                    self._enviar(404, render("Página no encontrada."))
                    return
        except ValueError as error:
            mensaje = f"No se pudo completar: {error}"
        except sqlite3.Error:
            self._enviar(500, render("Error interno de la agenda."))
            return
        self._enviar(200, render(mensaje))


if __name__ == "__main__":
    puerto = int(os.environ.get("PORT", "8000"))
    servidor = ThreadingHTTPServer(("0.0.0.0", puerto), Handler)
    print(f"Servidor escuchando en 0.0.0.0:{puerto}", flush=True)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
