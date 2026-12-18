#!/usr/bin/env python3
"""Tareas de administración.

  python manage.py init                       crea la base y los premios de ejemplo
  python manage.py usuario Claudio --rol admin   crea o cambia un usuario (pide el PIN)
  python manage.py demo                       carga clientes de ejemplo para mostrar el panel
  python manage.py backup /ruta/copia.db      copia segura de la base
"""
from __future__ import annotations

import argparse
import getpass
import sqlite3
import sys
from datetime import timedelta

from app import db
from app.seguridad import hash_pin


def cmd_init(_a) -> None:
    con = db.conectar()
    db.init(con)
    print(f"Base lista en {db.ruta_db().resolve()}")


def cmd_usuario(a) -> None:
    con = db.conectar()
    db.init(con)
    pin = a.pin
    if pin is None:
        pin = getpass.getpass("PIN o contraseña (mínimo 4 caracteres): ")
        if getpass.getpass("Repetilo: ") != pin:
            sys.exit("No coinciden.")
    if len(pin) < 4:
        sys.exit("Muy corto: mínimo 4 caracteres.")
    con.execute(
        "INSERT INTO usuarios(nombre, hash, rol) VALUES (?, ?, ?) "
        "ON CONFLICT(nombre) DO UPDATE SET hash = excluded.hash, rol = excluded.rol, activo = 1",
        (a.nombre, hash_pin(pin), a.rol))
    print(f"Usuario «{a.nombre}» listo ({a.rol}).")


# Clientes de ejemplo: nombre, teléfono, visitas, días desde la última compra, saldo, cumpleaños
EJEMPLOS = [
    ("Martín Gómez", "3794555011", 6, 8, 84, "05-14"),
    ("Lucía Benítez", "3794555012", 3, 20, 132, "+3"),
    ("Ramón Acosta", "3794555013", 9, 4, 310, "09-02"),
    ("Sofía Ojeda", "3794555014", 1, 6, 35, None),
    ("Javier Romero", "3794555015", 4, 62, 70, "03-21"),
    ("Carla Fernández", "3794555016", 2, 75, 48, None),
    ("Hernán Sosa", "3794555017", 5, 118, 160, "08-09"),
    ("Natalia Aquino", "3794555018", 1, 140, 22, None),
    ("Pablo Leiva", "3794555019", 7, 15, 215, "11-30"),
]


def cmd_demo(a) -> None:
    con = db.conectar()
    db.init(con)
    if con.execute("SELECT 1 FROM clientes LIMIT 1").fetchone() and not a.forzar:
        sys.exit("Ya hay clientes cargados. Usá --forzar si igual querés sumar los de ejemplo.")
    cfg = db.config(con)
    ahora = db.ahora()
    with db.tx(con):
        for nombre, tel, visitas, dias, saldo, cumple in EJEMPLOS:
            if con.execute("SELECT 1 FROM clientes WHERE telefono = ?", (tel,)).fetchone():
                continue
            if cumple == "+3":
                f = (ahora + timedelta(days=3)).date()
                cumple = f"{f.month:02d}-{f.day:02d}"
            alta = ahora - timedelta(days=dias + visitas * 10)
            cid = con.execute(
                "INSERT INTO clientes(nombre, telefono, cumple, consentimiento_at, creado_at) VALUES (?,?,?,?,?)",
                (nombre, tel, cumple, db.txt(alta), db.txt(alta))).lastrowid
            bienvenida = min(cfg["bienvenida"], saldo)
            con.execute("INSERT INTO movimientos(cliente_id, tipo, puntos, creado_at) VALUES (?, 'alta', ?, ?)",
                        (cid, bienvenida, db.txt(alta)))
            resto = saldo - bienvenida
            base = resto // visitas
            for i in range(visitas):
                pts = base + (resto - base * visitas if i == visitas - 1 else 0)
                cuando = ahora - timedelta(days=dias + (visitas - 1 - i) * 10, hours=1)
                con.execute(
                    "INSERT INTO movimientos(cliente_id, tipo, importe, puntos, creado_at) VALUES (?, 'compra', ?, ?, ?)",
                    (cid, pts * cfg["pesos_por_punto"], pts, db.txt(cuando)))
    print(f"Listo: {len(EJEMPLOS)} clientes de ejemplo (teléfonos 555).")


def cmd_backup(a) -> None:
    src = db.conectar()
    dst = sqlite3.connect(a.destino)
    with dst:
        src.backup(dst)
    dst.close()
    print(f"Copia guardada en {a.destino}")


def main() -> None:
    p = argparse.ArgumentParser(description="Administración de Puntos Palermo")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="crea la base").set_defaults(f=cmd_init)
    u = sub.add_parser("usuario", help="crea o cambia un usuario de caja o panel")
    u.add_argument("nombre")
    u.add_argument("--rol", choices=["cajero", "admin"], default="cajero")
    u.add_argument("--pin", help="si no lo pasás, te lo pide (mejor: no queda en el historial)")
    u.set_defaults(f=cmd_usuario)
    d = sub.add_parser("demo", help="carga clientes de ejemplo")
    d.add_argument("--forzar", action="store_true")
    d.set_defaults(f=cmd_demo)
    b = sub.add_parser("backup", help="copia la base a un archivo")
    b.add_argument("destino")
    b.set_defaults(f=cmd_backup)
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
