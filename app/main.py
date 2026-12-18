"""Servidor de Puntos Palermo: páginas, API del cliente, de la caja y del panel."""
from __future__ import annotations

import io
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote

import segno
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db
from .seguridad import (
    Limite, borrar_sesion, crear_sesion, leer_sesion, limpiar_sesiones, verificar_pin,
)

BASE_URL = os.environ.get("PP_BASE_URL", "http://localhost:8010").rstrip("/")
COOKIE_SECURE = os.environ.get("PP_COOKIE_SECURE", "0") == "1"
STATIC = Path(__file__).resolve().parent.parent / "static"
C_COOKIE, U_COOKIE = "pp_c", "pp_u"
HORAS_CLIENTE, HORAS_USUARIO = 24 * 365, 12

limite_cliente = Limite(10, 60)   # identificarse / crear cuenta: 10 por minuto por IP
limite_login = Limite(8, 300)     # login de caja: 8 cada 5 minutos por IP


@asynccontextmanager
async def lifespan(_app: FastAPI):
    con = db.conectar()
    db.init(con)
    limpiar_sesiones(con)
    con.close()
    yield


app = FastAPI(title="Puntos Palermo", docs_url=None, redoc_url=None, openapi_url=None,
              lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


# ---------- utilidades ----------

def get_con():
    con = db.conectar()
    try:
        yield con
    finally:
        con.close()


def ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def poner_cookie(resp: Response, nombre: str, token: str, max_age: int) -> None:
    resp.set_cookie(nombre, token, max_age=max_age, httponly=True, secure=COOKIE_SECURE,
                    samesite="lax", path="/")


def normalizar_tel(raw: str) -> str:
    d = "".join(ch for ch in raw if ch.isdigit())
    if d.startswith("549") and len(d) == 13:
        d = d[3:]
    elif d.startswith("54") and len(d) == 12:
        d = d[2:]
    if d.startswith("0"):
        d = d[1:]
    if len(d) != 10:
        raise HTTPException(422, "Revisá el número: son 10 dígitos con característica, sin 0 ni 15.")
    return d


def parse_cumple(txt: str) -> str | None:
    txt = txt.strip()
    if not txt:
        return None
    partes = txt.replace("-", "/").replace(".", "/").split("/")
    try:
        d, m = int(partes[0]), int(partes[1])
    except (ValueError, IndexError):
        raise HTTPException(422, "El cumpleaños va como día/mes, por ejemplo 14/05.")
    if not (1 <= m <= 12 and 1 <= d <= 31):
        raise HTTPException(422, "Revisá la fecha del cumpleaños.")
    return f"{m:02d}-{d:02d}"


def cliente_actual(request: Request, con: sqlite3.Connection = Depends(get_con)) -> int:
    cid = leer_sesion(con, request.cookies.get(C_COOKIE), "cliente")
    if not cid or not con.execute("SELECT 1 FROM clientes WHERE id = ?", (cid,)).fetchone():
        raise HTTPException(401, "Escaneá el QR del mostrador para entrar.")
    return cid


def usuario_actual(request: Request, con: sqlite3.Connection = Depends(get_con)) -> sqlite3.Row:
    uid = leer_sesion(con, request.cookies.get(U_COOKIE), "usuario")
    u = uid and con.execute(
        "SELECT id, nombre, rol FROM usuarios WHERE id = ? AND activo = 1", (uid,)
    ).fetchone()
    if not u:
        raise HTTPException(401, "Iniciá sesión.")
    return u


def admin_actual(u: sqlite3.Row = Depends(usuario_actual)) -> sqlite3.Row:
    if u["rol"] != "admin":
        raise HTTPException(403, "Solo el administrador puede ver el panel.")
    return u


def estado_cliente(con: sqlite3.Connection, cid: int) -> dict:
    c = con.execute("SELECT id, nombre FROM clientes WHERE id = ?", (cid,)).fetchone()
    movs = con.execute(
        """SELECT m.tipo, m.puntos, m.creado_at, p.nombre AS premio
           FROM movimientos m LEFT JOIN premios p ON p.id = m.premio_id
           WHERE m.cliente_id = ? ORDER BY m.id DESC LIMIT 5""", (cid,)).fetchall()
    canje = con.execute(
        """SELECT k.id, k.codigo, k.estado, p.nombre AS premio, p.puntos, p.icono
           FROM canjes k JOIN premios p ON p.id = k.premio_id
           WHERE k.cliente_id = ? AND k.creado_at >= ? ORDER BY k.id DESC LIMIT 1""",
        (cid, db.txt(db.ahora() - timedelta(minutes=30)))).fetchone()
    return {
        "nombre": c["nombre"],
        "saldo": db.saldo(con, cid),
        "premios": db.premios_activos(con),
        "movimientos": [dict(m) for m in movs],
        "canje": dict(canje) if canje else None,
        "en_mostrador": db.en_mostrador(con, cid),
    }


# ---------- páginas ----------

def pagina(nombre: str) -> FileResponse:
    return FileResponse(STATIC / nombre, headers={"Cache-Control": "no-cache"})


@app.get("/", include_in_schema=False)
def raiz():
    return RedirectResponse("/c")


@app.get("/c", include_in_schema=False)
def p_cliente():
    return pagina("cliente.html")


@app.get("/caja", include_in_schema=False)
def p_caja():
    return pagina("caja.html")


@app.get("/panel", include_in_schema=False)
def p_panel():
    return pagina("panel.html")


@app.get("/login", include_in_schema=False)
def p_login():
    return pagina("login.html")


@app.get("/cartel", include_in_schema=False)
def p_cartel():
    return pagina("cartel.html")


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/qr.svg", include_in_schema=False)
def qr():
    buf = io.BytesIO()
    segno.make(f"{BASE_URL}/c?qr=1", error="m").save(buf, kind="svg", scale=10, border=2,
                                                    dark="#0000fe", xmldecl=False)
    return Response(buf.getvalue(), media_type="image/svg+xml",
                    headers={"Cache-Control": "no-cache"})


# ---------- API del cliente (celular) ----------

class TelIn(BaseModel):
    telefono: str = Field(max_length=30)


class AltaIn(BaseModel):
    telefono: str = Field(max_length=30)
    nombre: str = Field(max_length=80)
    cumple: str = Field(default="", max_length=10)
    acepto: bool = False


class CanjeIn(BaseModel):
    premio_id: int


@app.post("/api/c/identificar")
def identificar(body: TelIn, request: Request, response: Response,
                con: sqlite3.Connection = Depends(get_con)):
    limite_cliente.check(ip(request))
    tel = normalizar_tel(body.telefono)
    r = con.execute("SELECT id FROM clientes WHERE telefono = ?", (tel,)).fetchone()
    if not r:
        return {"nuevo": True, "telefono": tel}
    with db.tx(con):
        token, edad = crear_sesion(con, "cliente", r["id"], HORAS_CLIENTE)
        db.al_mostrador(con, r["id"])
    poner_cookie(response, C_COOKIE, token, edad)
    return {"nuevo": False, **estado_cliente(con, r["id"])}


@app.post("/api/c/alta")
def alta(body: AltaIn, request: Request, response: Response,
         con: sqlite3.Connection = Depends(get_con)):
    limite_cliente.check(ip(request))
    tel = normalizar_tel(body.telefono)
    nombre = " ".join(body.nombre.split())
    if len(nombre) < 2:
        raise HTTPException(422, "Escribí tu nombre.")
    cumple = parse_cumple(body.cumple)
    if not body.acepto:
        raise HTTPException(422, "Para sumar puntos tenés que aceptar el uso de tus datos.")
    cfg = db.config(con)
    ahora = db.ahora_txt()
    with db.tx(con):
        if con.execute("SELECT 1 FROM clientes WHERE telefono = ?", (tel,)).fetchone():
            raise HTTPException(409, "Ese número ya tiene cuenta. Volvé y entrá con tu número.")
        cid = con.execute(
            "INSERT INTO clientes(nombre, telefono, cumple, consentimiento_at, creado_at) "
            "VALUES (?, ?, ?, ?, ?)", (nombre, tel, cumple, ahora, ahora)).lastrowid
        if cfg["bienvenida"]:
            con.execute("INSERT INTO movimientos(cliente_id, tipo, puntos, creado_at) "
                        "VALUES (?, 'alta', ?, ?)", (cid, cfg["bienvenida"], ahora))
        token, edad = crear_sesion(con, "cliente", cid, HORAS_CLIENTE)
        db.al_mostrador(con, cid)
    poner_cookie(response, C_COOKIE, token, edad)
    return {"bienvenida": cfg["bienvenida"], **estado_cliente(con, cid)}


@app.get("/api/c/yo")
def yo_cliente(cid: int = Depends(cliente_actual), con: sqlite3.Connection = Depends(get_con)):
    return estado_cliente(con, cid)


@app.post("/api/c/estoy")
def estoy(cid: int = Depends(cliente_actual), con: sqlite3.Connection = Depends(get_con)):
    db.al_mostrador(con, cid)
    return estado_cliente(con, cid)


@app.post("/api/c/canjes")
def pedir_canje(body: CanjeIn, cid: int = Depends(cliente_actual),
                con: sqlite3.Connection = Depends(get_con)):
    with db.tx(con):
        p = con.execute("SELECT id, puntos FROM premios WHERE id = ? AND activo = 1",
                        (body.premio_id,)).fetchone()
        if not p:
            raise HTTPException(404, "Ese premio ya no está disponible.")
        if db.saldo(con, cid) < p["puntos"]:
            raise HTTPException(409, "Todavía no te alcanzan los puntos para ese premio.")
        con.execute("UPDATE canjes SET estado = 'cancelado', resuelto_at = ? "
                    "WHERE cliente_id = ? AND estado = 'pendiente'", (db.ahora_txt(), cid))
        con.execute("INSERT INTO canjes(cliente_id, premio_id, codigo, creado_at) VALUES (?, ?, ?, ?)",
                    (cid, p["id"], f"{secrets.randbelow(9000) + 1000}", db.ahora_txt()))
        db.al_mostrador(con, cid)
    return estado_cliente(con, cid)


@app.post("/api/c/canjes/{kid}/cancelar")
def cancelar_canje(kid: int, cid: int = Depends(cliente_actual),
                   con: sqlite3.Connection = Depends(get_con)):
    con.execute("UPDATE canjes SET estado = 'cancelado', resuelto_at = ? "
                "WHERE id = ? AND cliente_id = ? AND estado = 'pendiente'",
                (db.ahora_txt(), kid, cid))
    return estado_cliente(con, cid)


@app.post("/api/c/salir")
def salir_cliente(request: Request, response: Response, con: sqlite3.Connection = Depends(get_con)):
    borrar_sesion(con, request.cookies.get(C_COOKIE))
    response.delete_cookie(C_COOKIE, path="/")
    return {"ok": True}


# ---------- usuarios de la caja ----------

class LoginIn(BaseModel):
    nombre: str = Field(max_length=60)
    pin: str = Field(max_length=100)


@app.post("/api/login")
def login(body: LoginIn, request: Request, response: Response,
          con: sqlite3.Connection = Depends(get_con)):
    limite_login.check(ip(request))
    u = con.execute("SELECT id, nombre, rol, hash FROM usuarios WHERE nombre = ? AND activo = 1",
                    (body.nombre.strip(),)).fetchone()
    if not verificar_pin(body.pin, u["hash"] if u else None):
        raise HTTPException(401, "Usuario o PIN incorrectos.")
    token, edad = crear_sesion(con, "usuario", u["id"], HORAS_USUARIO)
    poner_cookie(response, U_COOKIE, token, edad)
    return {"nombre": u["nombre"], "rol": u["rol"]}


@app.post("/api/logout")
def logout(request: Request, response: Response, con: sqlite3.Connection = Depends(get_con)):
    borrar_sesion(con, request.cookies.get(U_COOKIE))
    response.delete_cookie(U_COOKIE, path="/")
    return {"ok": True}


@app.get("/api/yo")
def yo_usuario(u: sqlite3.Row = Depends(usuario_actual)):
    return {"nombre": u["nombre"], "rol": u["rol"]}


# ---------- API de la caja ----------

class CompraIn(BaseModel):
    cliente_id: int
    importe: int = Field(gt=0, le=100_000_000)


def _con_saldo(con: sqlite3.Connection, rows) -> list[dict]:
    out = []
    for r in rows:
        d = dict(r)
        d["saldo"] = db.saldo(con, d["id"])
        out.append(d)
    return out


@app.get("/api/caja/estado")
def caja_estado(_u: sqlite3.Row = Depends(usuario_actual), con: sqlite3.Connection = Depends(get_con)):
    cfg = db.config(con)
    hoy = db.hoy().isoformat()
    mostrador = _con_saldo(con, con.execute(
        """SELECT c.id, c.nombre, c.telefono, MAX(m.creado_at) AS desde
           FROM mostrador m JOIN clientes c ON c.id = m.cliente_id
           WHERE m.atendido = 0 AND m.creado_at >= ?
           GROUP BY c.id ORDER BY desde DESC""", (db.corte_mostrador(con),)))
    pendientes = [dict(r) for r in con.execute(
        """SELECT k.id, k.codigo, k.creado_at, c.id AS cliente_id, c.nombre, p.nombre AS premio,
                  p.puntos, (SELECT COALESCE(SUM(puntos), 0) FROM movimientos
                             WHERE cliente_id = c.id) AS saldo
           FROM canjes k JOIN clientes c ON c.id = k.cliente_id JOIN premios p ON p.id = k.premio_id
           WHERE k.estado = 'pendiente' ORDER BY k.id""")]
    h = con.execute(
        """SELECT SUM(tipo = 'compra') AS compras,
                  COALESCE(SUM(CASE WHEN tipo = 'compra' THEN puntos END), 0) AS puntos,
                  SUM(tipo = 'canje') AS canjes
           FROM movimientos WHERE substr(creado_at, 1, 10) = ?""", (hoy,)).fetchone()
    return {"mostrador": mostrador, "pendientes": pendientes,
            "hoy": {"compras": h["compras"] or 0, "puntos": h["puntos"], "canjes": h["canjes"] or 0},
            "pesos_por_punto": cfg["pesos_por_punto"]}


@app.get("/api/caja/buscar")
def caja_buscar(q: str, _u: sqlite3.Row = Depends(usuario_actual),
                con: sqlite3.Connection = Depends(get_con)):
    q = q.strip()
    if len(q) < 2:
        return []
    dig = "".join(ch for ch in q if ch.isdigit())
    rows = con.execute(
        "SELECT id, nombre, telefono FROM clientes WHERE nombre LIKE ? OR (? != '' AND telefono LIKE ?) "
        "ORDER BY nombre LIMIT 6", (f"%{q}%", dig if len(dig) >= 3 else "", f"%{dig}%"))
    return _con_saldo(con, rows)


@app.post("/api/caja/compras")
def caja_compra(body: CompraIn, u: sqlite3.Row = Depends(usuario_actual),
                con: sqlite3.Connection = Depends(get_con)):
    cfg = db.config(con)
    puntos = body.importe // cfg["pesos_por_punto"]
    if puntos < 1:
        raise HTTPException(422, f"No llega a un punto (mínimo ${cfg['pesos_por_punto']:,}).".replace(",", "."))
    with db.tx(con):
        c = con.execute("SELECT id, nombre FROM clientes WHERE id = ?", (body.cliente_id,)).fetchone()
        if not c:
            raise HTTPException(404, "No encontré ese cliente.")
        con.execute("INSERT INTO movimientos(cliente_id, tipo, importe, puntos, usuario_id, creado_at) "
                    "VALUES (?, 'compra', ?, ?, ?, ?)",
                    (c["id"], body.importe, puntos, u["id"], db.ahora_txt()))
        con.execute("UPDATE mostrador SET atendido = 1 WHERE cliente_id = ? AND atendido = 0", (c["id"],))
    return {"nombre": c["nombre"], "puntos": puntos, "saldo": db.saldo(con, c["id"])}


def _resolver_canje(con: sqlite3.Connection, kid: int, u: sqlite3.Row, entregar: bool) -> dict:
    with db.tx(con):
        k = con.execute(
            """SELECT k.id, k.cliente_id, p.id AS premio_id, p.nombre, p.puntos FROM canjes k
               JOIN premios p ON p.id = k.premio_id WHERE k.id = ? AND k.estado = 'pendiente'""",
            (kid,)).fetchone()
        if not k:
            raise HTTPException(404, "Ese canje ya no está pendiente.")
        estado = "entregado" if entregar else "rechazado"
        if entregar:
            if db.saldo(con, k["cliente_id"]) < k["puntos"]:
                raise HTTPException(409, "Al cliente ya no le alcanzan los puntos.")
            con.execute("INSERT INTO movimientos(cliente_id, tipo, puntos, premio_id, usuario_id, creado_at) "
                        "VALUES (?, 'canje', ?, ?, ?, ?)",
                        (k["cliente_id"], -k["puntos"], k["premio_id"], u["id"], db.ahora_txt()))
        con.execute("UPDATE canjes SET estado = ?, resuelto_at = ?, usuario_id = ? WHERE id = ?",
                    (estado, db.ahora_txt(), u["id"], kid))
    return {"estado": estado, "premio": k["nombre"], "saldo": db.saldo(con, k["cliente_id"])}


@app.post("/api/caja/canjes/{kid}/entregar")
def caja_entregar(kid: int, u: sqlite3.Row = Depends(usuario_actual),
                  con: sqlite3.Connection = Depends(get_con)):
    return _resolver_canje(con, kid, u, True)


@app.post("/api/caja/canjes/{kid}/rechazar")
def caja_rechazar(kid: int, u: sqlite3.Row = Depends(usuario_actual),
                  con: sqlite3.Connection = Depends(get_con)):
    return _resolver_canje(con, kid, u, False)


# ---------- API del panel (solo administrador) ----------

class RegaloIn(BaseModel):
    cliente_id: int


class ConfigIn(BaseModel):
    pesos_por_punto: int = Field(ge=1, le=1_000_000)
    bienvenida: int = Field(ge=0, le=100_000)
    regalo: int = Field(ge=0, le=100_000)


class PremioIn(BaseModel):
    nombre: str = Field(min_length=2, max_length=60)
    puntos: int = Field(gt=0, le=10_000_000)
    icono: str = "caja"
    activo: bool = True


def mensaje(c: dict, cfg: dict, premios: list[dict]) -> dict:
    f = c["nombre"].split()[0]
    g = cfg["regalo"]
    if g and c["cumple_en"] is not None and c["cumple_en"] <= 7:
        texto = (f"¡Feliz cumple, {f}! Desde {cfg['local']} te regalamos {g} puntos. "
                 f"Pasá cuando quieras por {cfg['direccion']}.")
    elif g and c["segmento"] in ("En riesgo", "No volvió"):
        texto = (f"Hola {f}, hace rato que no pasás por {cfg['nombre_corto']}. Te cargamos {g} puntos "
                 f"de regalo para tu próxima compra. Te esperamos en {cfg['direccion']}, {cfg['horario']}.")
    else:
        g = 0
        nx = next((p for p in premios if p["puntos"] > c["saldo"]), None)
        falta = f" y te faltan {nx['puntos'] - c['saldo']} para {nx['nombre']}" if nx else ""
        texto = (f"Hola {f}, ¡gracias por elegirnos! Ya tenés {c['saldo']} puntos{falta}. "
                 "Acordate de escanear el QR del mostrador en tu próxima compra.")
    return {"texto": texto, "regalo": 0 if c["regalo_hoy"] else g,
            "wa": f"https://wa.me/549{c['telefono']}?text={quote(texto)}"}


@app.get("/api/panel/clientes")
def panel_clientes(_u: sqlite3.Row = Depends(admin_actual), con: sqlite3.Connection = Depends(get_con)):
    cfg = db.config(con)
    premios = db.premios_activos(con)
    lista = db.clientes_resumen(con)
    for c in lista:
        c["mensaje"] = mensaje(c, cfg, premios)
    lista.sort(key=lambda c: c["dias"])
    return lista


@app.post("/api/panel/regalos")
def panel_regalo(body: RegaloIn, u: sqlite3.Row = Depends(admin_actual),
                 con: sqlite3.Connection = Depends(get_con)):
    cfg = db.config(con)
    with db.tx(con):
        lista = db.clientes_resumen(con, " WHERE c.id = ?", (body.cliente_id,))
        if not lista:
            raise HTTPException(404, "No encontré ese cliente.")
        m = mensaje(lista[0], cfg, db.premios_activos(con))
        if lista[0]["regalo_hoy"]:
            raise HTTPException(409, "Ya le regalaste puntos hoy.")
        if not m["regalo"]:
            raise HTTPException(409, "A este cliente no le corresponde regalo ahora.")
        con.execute("INSERT INTO movimientos(cliente_id, tipo, puntos, usuario_id, creado_at) "
                    "VALUES (?, 'regalo', ?, ?, ?)", (body.cliente_id, m["regalo"], u["id"], db.ahora_txt()))
    return {"regalo": m["regalo"], "saldo": db.saldo(con, body.cliente_id)}


@app.delete("/api/panel/clientes/{cid}")
def panel_borrar_cliente(cid: int, _u: sqlite3.Row = Depends(admin_actual),
                         con: sqlite3.Connection = Depends(get_con)):
    """Borra al cliente y todo lo suyo (derecho de supresión, Ley 25.326)."""
    with db.tx(con):
        n = con.execute("DELETE FROM clientes WHERE id = ?", (cid,)).rowcount
        con.execute("DELETE FROM sesiones WHERE tipo = 'cliente' AND ref_id = ?", (cid,))
    if not n:
        raise HTTPException(404, "No encontré ese cliente.")
    return {"ok": True}


@app.get("/api/panel/config")
def panel_config(_u: sqlite3.Row = Depends(admin_actual), con: sqlite3.Connection = Depends(get_con)):
    return db.config(con)


@app.put("/api/panel/config")
def panel_config_guardar(body: ConfigIn, _u: sqlite3.Row = Depends(admin_actual),
                         con: sqlite3.Connection = Depends(get_con)):
    with db.tx(con):
        for k, v in body.model_dump().items():
            con.execute("INSERT INTO config(clave, valor) VALUES (?, ?) "
                        "ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor", (k, str(v)))
    return db.config(con)


@app.get("/api/panel/premios")
def panel_premios(_u: sqlite3.Row = Depends(admin_actual), con: sqlite3.Connection = Depends(get_con)):
    return [dict(r) for r in con.execute(
        "SELECT id, nombre, puntos, icono, activo FROM premios ORDER BY puntos, orden, id")]


def _icono(nombre: str) -> str:
    return nombre if nombre in db.ICONOS else "caja"


@app.post("/api/panel/premios")
def panel_premio_nuevo(body: PremioIn, _u: sqlite3.Row = Depends(admin_actual),
                       con: sqlite3.Connection = Depends(get_con)):
    pid = con.execute("INSERT INTO premios(nombre, puntos, icono, activo) VALUES (?, ?, ?, ?)",
                      (body.nombre.strip(), body.puntos, _icono(body.icono), int(body.activo))).lastrowid
    return {"id": pid}


@app.put("/api/panel/premios/{pid}")
def panel_premio_guardar(pid: int, body: PremioIn, _u: sqlite3.Row = Depends(admin_actual),
                         con: sqlite3.Connection = Depends(get_con)):
    n = con.execute("UPDATE premios SET nombre = ?, puntos = ?, icono = ?, activo = ? WHERE id = ?",
                    (body.nombre.strip(), body.puntos, _icono(body.icono), int(body.activo), pid)).rowcount
    if not n:
        raise HTTPException(404, "No encontré ese premio.")
    return {"ok": True}
