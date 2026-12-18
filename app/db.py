"""Base de datos SQLite: esquema, configuración y consultas que usan varias pantallas."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS clientes(
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL,
  telefono TEXT NOT NULL UNIQUE,          -- 10 dígitos, sin 0 ni 15
  cumple TEXT,                            -- MM-DD
  consentimiento_at TEXT NOT NULL,        -- cuándo aceptó el uso de sus datos
  creado_at TEXT NOT NULL
);

-- Libro de puntos: el saldo de un cliente es la suma de sus movimientos.
CREATE TABLE IF NOT EXISTS movimientos(
  id INTEGER PRIMARY KEY,
  cliente_id INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
  tipo TEXT NOT NULL CHECK(tipo IN ('alta','compra','canje','regalo','ajuste')),
  importe INTEGER,                        -- pesos, solo en compras
  puntos INTEGER NOT NULL,
  premio_id INTEGER REFERENCES premios(id),
  usuario_id INTEGER REFERENCES usuarios(id),
  creado_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_mov_cliente ON movimientos(cliente_id, creado_at);

CREATE TABLE IF NOT EXISTS premios(
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL,
  puntos INTEGER NOT NULL CHECK(puntos > 0),
  icono TEXT NOT NULL DEFAULT 'caja',
  activo INTEGER NOT NULL DEFAULT 1,
  orden INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS canjes(
  id INTEGER PRIMARY KEY,
  cliente_id INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
  premio_id INTEGER NOT NULL REFERENCES premios(id),
  codigo TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente'
    CHECK(estado IN ('pendiente','entregado','rechazado','cancelado')),
  creado_at TEXT NOT NULL,
  resuelto_at TEXT,
  usuario_id INTEGER REFERENCES usuarios(id)
);
CREATE INDEX IF NOT EXISTS ix_canjes_estado ON canjes(estado, creado_at);

-- Quién escaneó el QR y está esperando en el mostrador.
CREATE TABLE IF NOT EXISTS mostrador(
  id INTEGER PRIMARY KEY,
  cliente_id INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
  creado_at TEXT NOT NULL,
  atendido INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_mostrador ON mostrador(atendido, creado_at);

CREATE TABLE IF NOT EXISTS usuarios(
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL UNIQUE COLLATE NOCASE,
  hash TEXT NOT NULL,
  rol TEXT NOT NULL CHECK(rol IN ('cajero','admin')),
  activo INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS sesiones(
  token TEXT PRIMARY KEY,                 -- sha256 del token de la cookie
  tipo TEXT NOT NULL CHECK(tipo IN ('cliente','usuario')),
  ref_id INTEGER NOT NULL,
  vence_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS config(
  clave TEXT PRIMARY KEY,
  valor TEXT NOT NULL
);
"""

DEFAULT_CONFIG = {
    "pesos_por_punto": 1000,
    "bienvenida": 20,
    "regalo": 30,
    "mostrador_min": 15,
    "local": "Nuevo Palermo Repuestos",
    "nombre_corto": "Palermo",
    "direccion": "Cazadores Correntinos 3084",
    "horario": "todos los días de 8 a 21:30",
}
NUM_KEYS = {"pesos_por_punto", "bienvenida", "regalo", "mostrador_min"}

# Premios de ejemplo: los reemplaza el local desde el panel.
DEFAULT_PREMIOS = [
    ("Lubricante de cadena", 60, "spray"),
    ("Aceite 4T 1 litro", 100, "bottle"),
    ("Cámara de rueda", 150, "ring"),
    ("Kit de transmisión 110", 600, "gear"),
    ("Casco", 900, "helmet"),
]
ICONOS = ("spray", "bottle", "ring", "gear", "helmet", "caja")


def ruta_db() -> Path:
    return Path(os.environ.get("PP_DB", "data/puntos.db"))


def tz() -> ZoneInfo:
    return ZoneInfo(os.environ.get("PP_TZ", "America/Argentina/Buenos_Aires"))


def ahora() -> datetime:
    """Hora local del negocio, sin zona, al segundo."""
    return datetime.now(tz()).replace(tzinfo=None, microsecond=0)


def txt(dt: datetime) -> str:
    return dt.isoformat(sep=" ")


def ahora_txt() -> str:
    return txt(ahora())


def hoy() -> date:
    return ahora().date()


def conectar() -> sqlite3.Connection:
    p = ruta_db()
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=10, isolation_level=None, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


@contextmanager
def tx(con: sqlite3.Connection):
    """Transacción con bloqueo de escritura desde el inicio."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    else:
        con.execute("COMMIT")


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    for k, v in DEFAULT_CONFIG.items():
        con.execute("INSERT OR IGNORE INTO config(clave, valor) VALUES (?, ?)", (k, str(v)))
    if not con.execute("SELECT 1 FROM premios LIMIT 1").fetchone():
        con.executemany(
            "INSERT INTO premios(nombre, puntos, icono, orden) VALUES (?, ?, ?, ?)",
            [(n, p, i, o) for o, (n, p, i) in enumerate(DEFAULT_PREMIOS)],
        )


def config(con: sqlite3.Connection) -> dict:
    cfg = dict(DEFAULT_CONFIG)
    for r in con.execute("SELECT clave, valor FROM config"):
        cfg[r["clave"]] = r["valor"]
    for k in NUM_KEYS:
        cfg[k] = int(cfg[k])
    return cfg


def saldo(con: sqlite3.Connection, cliente_id: int) -> int:
    return con.execute(
        "SELECT COALESCE(SUM(puntos), 0) FROM movimientos WHERE cliente_id = ?", (cliente_id,)
    ).fetchone()[0]


def premios_activos(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute(
        "SELECT id, nombre, puntos, icono FROM premios WHERE activo = 1 ORDER BY puntos, orden, id"
    )
    return [dict(r) for r in rows]


# ---------- estado de los clientes ----------

def segmento(visitas: int, dias: int) -> str:
    if dias > 90:
        return "No volvió"
    if dias > 45:
        return "En riesgo"
    if visitas <= 1:
        return "Nuevo"
    return "Recurrente"


def dias_para_cumple(mmdd: str | None, ref: date) -> int | None:
    if not mmdd:
        return None
    m, d = map(int, mmdd.split("-"))
    for y in (ref.year, ref.year + 1):
        try:
            f = date(y, m, d)
        except ValueError:  # 29/2 en un año que no es bisiesto
            f = date(y, 3, 1)
        if f >= ref:
            return (f - ref).days
    return None


RESUMEN_SQL = """
SELECT c.id, c.nombre, c.telefono, c.cumple, c.creado_at,
  COALESCE((SELECT SUM(puntos) FROM movimientos WHERE cliente_id = c.id), 0) AS saldo,
  (SELECT COUNT(DISTINCT substr(creado_at, 1, 10)) FROM movimientos
     WHERE cliente_id = c.id AND tipo = 'compra') AS visitas,
  COALESCE((SELECT MAX(creado_at) FROM movimientos
     WHERE cliente_id = c.id AND tipo = 'compra'), c.creado_at) AS ultima,
  (SELECT MAX(substr(creado_at, 1, 10)) FROM movimientos
     WHERE cliente_id = c.id AND tipo = 'regalo') AS ultimo_regalo
FROM clientes c
"""


def clientes_resumen(con: sqlite3.Connection, where: str = "", params: tuple = ()) -> list[dict]:
    ref = hoy()
    out = []
    for r in con.execute(RESUMEN_SQL + where, params):
        d = dict(r)
        dias = (ref - date.fromisoformat(d["ultima"][:10])).days
        d["dias"] = dias
        d["segmento"] = segmento(d["visitas"], dias)
        d["cumple_en"] = dias_para_cumple(d["cumple"], ref)
        d["regalo_hoy"] = d["ultimo_regalo"] == ref.isoformat()
        out.append(d)
    return out


# ---------- mostrador ----------

def corte_mostrador(con: sqlite3.Connection) -> str:
    minutos = config(con)["mostrador_min"]
    return txt(ahora() - timedelta(minutes=minutos))


def en_mostrador(con: sqlite3.Connection, cliente_id: int) -> bool:
    return bool(con.execute(
        "SELECT 1 FROM mostrador WHERE cliente_id = ? AND atendido = 0 AND creado_at >= ?",
        (cliente_id, corte_mostrador(con)),
    ).fetchone())


def al_mostrador(con: sqlite3.Connection, cliente_id: int) -> None:
    r = con.execute(
        "SELECT id FROM mostrador WHERE cliente_id = ? AND atendido = 0 AND creado_at >= ?",
        (cliente_id, corte_mostrador(con)),
    ).fetchone()
    if r:
        con.execute("UPDATE mostrador SET creado_at = ? WHERE id = ?", (ahora_txt(), r["id"]))
    else:
        con.execute(
            "INSERT INTO mostrador(cliente_id, creado_at) VALUES (?, ?)", (cliente_id, ahora_txt())
        )
