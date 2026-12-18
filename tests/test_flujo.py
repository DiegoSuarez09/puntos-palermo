"""Recorrido completo: alta, compra en caja, canje, panel y borrado."""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def app_ctx(tmp_path, monkeypatch):
    monkeypatch.setenv("PP_DB", str(tmp_path / "test.db"))
    from app import db, main
    from app.seguridad import hash_pin
    main.limite_cliente.hist.clear()
    main.limite_login.hist.clear()
    with TestClient(main.app) as tc:  # corre el arranque (crea la base)
        con = db.conectar()
        con.execute("INSERT INTO usuarios(nombre, hash, rol) VALUES ('admin', ?, 'admin')", (hash_pin("1234"),))
        con.execute("INSERT INTO usuarios(nombre, hash, rol) VALUES ('caja1', ?, 'cajero')", (hash_pin("5678"),))
        con.close()
        yield main, tc


def test_flujo_completo(app_ctx):
    main, _ = app_ctx
    cli, caja = TestClient(main.app), TestClient(main.app)

    # El cliente escanea: número nuevo
    r = cli.post("/api/c/identificar", json={"telefono": "0379 4555-099"})
    assert r.status_code == 200 and r.json() == {"nuevo": True, "telefono": "3794555099"}
    assert cli.post("/api/c/identificar", json={"telefono": "123"}).status_code == 422

    # Alta: sin consentimiento no se puede
    alta = {"telefono": "3794555099", "nombre": "Ana  Prueba", "cumple": "3/4", "acepto": False}
    assert cli.post("/api/c/alta", json=alta).status_code == 422
    r = cli.post("/api/c/alta", json={**alta, "acepto": True})
    assert r.status_code == 200
    d = r.json()
    assert d["nombre"] == "Ana Prueba" and d["saldo"] == 20 and d["en_mostrador"]

    # La caja necesita login
    assert caja.get("/api/caja/estado").status_code == 401
    assert caja.post("/api/login", json={"nombre": "caja1", "pin": "mal"}).status_code == 401
    assert caja.post("/api/login", json={"nombre": "CAJA1", "pin": "5678"}).status_code == 200
    e = caja.get("/api/caja/estado").json()
    assert [c["nombre"] for c in e["mostrador"]] == ["Ana Prueba"]

    # Compra: $85.000 con 1 punto cada $1.000 = 85 puntos
    cid = e["mostrador"][0]["id"]
    assert caja.post("/api/caja/compras", json={"cliente_id": cid, "importe": 500}).status_code == 422
    r = caja.post("/api/caja/compras", json={"cliente_id": cid, "importe": 85000}).json()
    assert r["puntos"] == 85 and r["saldo"] == 105
    e = caja.get("/api/caja/estado").json()
    assert e["mostrador"] == [] and e["hoy"]["compras"] == 1 and e["hoy"]["puntos"] == 85

    # Canje: el casco no le alcanza, el aceite (100) sí
    premios = {p["nombre"]: p["id"] for p in cli.get("/api/c/yo").json()["premios"]}
    assert cli.post("/api/c/canjes", json={"premio_id": premios["Casco"]}).status_code == 409
    d = cli.post("/api/c/canjes", json={"premio_id": premios["Aceite 4T 1 litro"]}).json()
    assert d["canje"]["estado"] == "pendiente" and len(d["canje"]["codigo"]) == 4
    pend = caja.get("/api/caja/estado").json()["pendientes"]
    assert len(pend) == 1
    r = caja.post(f"/api/caja/canjes/{pend[0]['id']}/entregar").json()
    assert r["estado"] == "entregado" and r["saldo"] == 5
    assert caja.post(f"/api/caja/canjes/{pend[0]['id']}/entregar").status_code == 404
    d = cli.get("/api/c/yo").json()
    assert d["saldo"] == 5 and d["canje"]["estado"] == "entregado"

    # El cajero no entra al panel
    assert caja.get("/api/panel/clientes").status_code == 403

    adm = TestClient(main.app)
    assert adm.post("/api/login", json={"nombre": "admin", "pin": "1234"}).status_code == 200
    lista = adm.get("/api/panel/clientes").json()
    assert lista[0]["segmento"] == "Nuevo" and lista[0]["visitas"] == 1
    assert lista[0]["mensaje"]["wa"].startswith("https://wa.me/5493794555099?text=")
    # A un cliente nuevo no le corresponde regalo
    assert adm.post("/api/panel/regalos", json={"cliente_id": cid}).status_code == 409

    # Reglas y premios
    cfg = adm.put("/api/panel/config", json={"pesos_por_punto": 500, "bienvenida": 10, "regalo": 50}).json()
    assert cfg["pesos_por_punto"] == 500
    assert adm.post("/api/panel/premios", json={"nombre": "Guantes", "puntos": 250, "icono": "nada"}).status_code == 200
    g = [p for p in adm.get("/api/panel/premios").json() if p["nombre"] == "Guantes"][0]
    assert g["icono"] == "caja"

    # Borrar al cliente cierra su sesión
    assert adm.delete(f"/api/panel/clientes/{cid}").status_code == 200
    assert cli.get("/api/c/yo").status_code == 401


def test_regalo_a_cliente_en_riesgo(app_ctx):
    main, _ = app_ctx
    from app import db
    con = db.conectar()
    viejo = db.txt(db.ahora().replace(year=db.ahora().year - 1))
    cid = con.execute("INSERT INTO clientes(nombre, telefono, consentimiento_at, creado_at) VALUES "
                      "('Hernán Sosa', '3794555017', ?, ?)", (viejo, viejo)).lastrowid
    con.close()
    adm = TestClient(main.app)
    adm.post("/api/login", json={"nombre": "admin", "pin": "1234"})
    c = adm.get("/api/panel/clientes").json()[0]
    assert c["segmento"] == "No volvió" and c["mensaje"]["regalo"] == 30
    assert adm.post("/api/panel/regalos", json={"cliente_id": cid}).json()["saldo"] == 30
    assert adm.post("/api/panel/regalos", json={"cliente_id": cid}).status_code == 409


def test_limite_de_intentos(app_ctx):
    main, _ = app_ctx
    cli = TestClient(main.app)
    codigos = [cli.post("/api/c/identificar", json={"telefono": "3794555000"}).status_code for _ in range(12)]
    assert codigos[:10] == [200] * 10 and codigos[10] == 429


def test_paginas_y_qr(app_ctx):
    _, tc = app_ctx
    for p in ("/c", "/caja", "/panel", "/login", "/cartel", "/manifest.webmanifest", "/static/app.js"):
        assert tc.get(p).status_code == 200, p
    r = tc.get("/qr.svg")
    assert r.status_code == 200 and r.text.lstrip().startswith("<svg")
