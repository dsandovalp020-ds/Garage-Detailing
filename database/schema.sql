-- SQLite. Todas las fechas se guardan como hora local del taller: 'YYYY-MM-DD HH:MM:SS'.

CREATE TABLE IF NOT EXISTS clientes(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  telefono TEXT NOT NULL UNIQUE,
  nombre TEXT,
  creado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vehiculos(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cliente_id INTEGER NOT NULL REFERENCES clientes(id),
  placa TEXT NOT NULL,
  marca TEXT, modelo TEXT, color TEXT,
  creado_en TEXT NOT NULL,
  UNIQUE(cliente_id, placa)
);

CREATE TABLE IF NOT EXISTS tecnicos(
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL,
  telefono TEXT NOT NULL DEFAULT '',
  activo INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS citas(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cliente_id INTEGER NOT NULL REFERENCES clientes(id),
  vehiculo_id INTEGER NOT NULL REFERENCES vehiculos(id),
  tecnico_id INTEGER NOT NULL REFERENCES tecnicos(id),
  servicio TEXT NOT NULL,
  inicio TEXT NOT NULL,
  fin TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'programada'
    CHECK(estado IN ('programada','cancelada','atendida','no_asistio')),
  creado_en TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_citas_tecnico ON citas(tecnico_id, inicio);
CREATE INDEX IF NOT EXISTS idx_citas_cliente ON citas(cliente_id, inicio);

CREATE TABLE IF NOT EXISTS ordenes(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  numero TEXT NOT NULL UNIQUE,
  cita_id INTEGER REFERENCES citas(id),
  cliente_id INTEGER NOT NULL REFERENCES clientes(id),
  vehiculo_id INTEGER NOT NULL REFERENCES vehiculos(id),
  tecnico_id INTEGER REFERENCES tecnicos(id),
  servicio TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'recibido'
    CHECK(estado IN ('recibido','en_proceso','control_calidad','listo','entregado','cancelada')),
  notas TEXT,
  valor INTEGER,          -- pagado, en pesos (lo fija /recibo)
  medio_pago TEXT,
  pagado_en TEXT,
  creado_en TEXT NOT NULL,
  actualizado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS historial_estados(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  orden_id INTEGER NOT NULL REFERENCES ordenes(id),
  estado_anterior TEXT,
  estado_nuevo TEXT NOT NULL,
  actor TEXT NOT NULL,
  nota TEXT,
  creado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recordatorios(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cita_id INTEGER NOT NULL REFERENCES citas(id),
  tipo TEXT NOT NULL,
  enviar_en TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente'
    CHECK(estado IN ('pendiente','enviado','cancelado','error')),
  intentos INTEGER NOT NULL DEFAULT 0,
  enviado_en TEXT,
  error TEXT
);
CREATE INDEX IF NOT EXISTS idx_recordatorios_pend ON recordatorios(estado, enviar_en);

-- Historial de conversación (también sirve para deduplicar webhooks y para la ventana de 24 h de WhatsApp)
CREATE TABLE IF NOT EXISTS mensajes(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  wa_message_id TEXT UNIQUE,
  telefono TEXT NOT NULL,
  direccion TEXT NOT NULL CHECK(direccion IN ('entrante','saliente')),
  origen TEXT NOT NULL,
  texto TEXT,
  creado_en TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_mensajes_tel ON mensajes(telefono, id);

-- Control: bloqueo permanente y pausa (por chat, o global con telefono='*')
CREATE TABLE IF NOT EXISTS bloqueados(
  telefono TEXT PRIMARY KEY,
  motivo TEXT,
  creado_en TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pausas(
  telefono TEXT PRIMARY KEY,
  motivo TEXT,
  hasta TEXT,
  creado_en TEXT NOT NULL
);
