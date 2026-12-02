import re

from app import db, settings
from app.errors import ErrorNegocio
from app.utils import normalize_phone

PLACA_RE = re.compile(r"^[A-Z0-9]{5,7}$")


def normalizar_placa(placa):
    return re.sub(r"[\s\-]", "", placa or "").upper()


def obtener_por_telefono(telefono):
    with db.conn() as c:
        r = c.execute("SELECT * FROM clientes WHERE telefono=?", (normalize_phone(telefono),)).fetchone()
    return dict(r) if r else None


def registrar_cliente(telefono, nombre):
    tel = normalize_phone(telefono)
    nombre = (nombre or "").strip()
    if not tel:
        raise ErrorNegocio("Teléfono inválido")
    if len(nombre) < 2:
        raise ErrorNegocio("Necesito el nombre del cliente")
    with db.tx() as c:
        c.execute(
            """INSERT INTO clientes(telefono, nombre, creado_en) VALUES(?,?,?)
               ON CONFLICT(telefono) DO UPDATE SET nombre=excluded.nombre""",
            (tel, nombre, settings.iso(settings.now())),
        )
        r = c.execute("SELECT * FROM clientes WHERE telefono=?", (tel,)).fetchone()
    return dict(r)


def agregar_vehiculo(cliente_id, placa, marca="", modelo="", color=""):
    placa = normalizar_placa(placa)
    if not PLACA_RE.match(placa):
        raise ErrorNegocio("La placa no parece válida (5 a 7 letras/números). Pídela de nuevo.")
    with db.tx() as c:
        c.execute(
            """INSERT INTO vehiculos(cliente_id, placa, marca, modelo, color, creado_en)
               VALUES(?,?,?,?,?,?)
               ON CONFLICT(cliente_id, placa) DO UPDATE SET
                 marca=COALESCE(NULLIF(excluded.marca,''), marca),
                 modelo=COALESCE(NULLIF(excluded.modelo,''), modelo),
                 color=COALESCE(NULLIF(excluded.color,''), color)""",
            (cliente_id, placa, (marca or "").strip(), (modelo or "").strip(),
             (color or "").strip(), settings.iso(settings.now())),
        )
        r = c.execute("SELECT * FROM vehiculos WHERE cliente_id=? AND placa=?", (cliente_id, placa)).fetchone()
    return dict(r)


def listar_vehiculos(cliente_id):
    with db.conn() as c:
        rows = c.execute("SELECT * FROM vehiculos WHERE cliente_id=? ORDER BY id", (cliente_id,)).fetchall()
    return [dict(r) for r in rows]
