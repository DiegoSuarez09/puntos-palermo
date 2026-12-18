"""PIN de los usuarios de la caja, sesiones con cookie y límite de intentos."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
from collections import defaultdict, deque
from datetime import timedelta

from fastapi import HTTPException

from . import db

_SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def hash_pin(pin: str) -> str:
    salt = secrets.token_bytes(16)
    return salt.hex() + "$" + hashlib.scrypt(pin.encode(), salt=salt, **_SCRYPT).hex()


_FALSO = hash_pin("no-existe")  # para tardar lo mismo cuando el usuario no existe


def verificar_pin(pin: str, guardado: str | None) -> bool:
    salt_hex, _, esperado = (guardado or _FALSO).partition("$")
    calculado = hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt_hex), **_SCRYPT).hex()
    return hmac.compare_digest(calculado, esperado) and guardado is not None


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def crear_sesion(con: sqlite3.Connection, tipo: str, ref_id: int, horas: float) -> tuple[str, int]:
    token = secrets.token_urlsafe(32)
    vence = db.txt(db.ahora() + timedelta(hours=horas))
    con.execute(
        "INSERT INTO sesiones(token, tipo, ref_id, vence_at) VALUES (?, ?, ?, ?)",
        (_h(token), tipo, ref_id, vence),
    )
    return token, int(horas * 3600)


def leer_sesion(con: sqlite3.Connection, token: str | None, tipo: str) -> int | None:
    if not token:
        return None
    r = con.execute(
        "SELECT ref_id FROM sesiones WHERE token = ? AND tipo = ? AND vence_at > ?",
        (_h(token), tipo, db.ahora_txt()),
    ).fetchone()
    return r["ref_id"] if r else None


def borrar_sesion(con: sqlite3.Connection, token: str | None) -> None:
    if token:
        con.execute("DELETE FROM sesiones WHERE token = ?", (_h(token),))


def limpiar_sesiones(con: sqlite3.Connection) -> None:
    con.execute("DELETE FROM sesiones WHERE vence_at <= ?", (db.ahora_txt(),))


class Limite:
    """Límite de intentos en memoria, por IP. Alcanza con un solo proceso (--workers 1)."""

    def __init__(self, maximo: int, segundos: int):
        self.maximo = maximo
        self.segundos = segundos
        self.hist: dict[str, deque] = defaultdict(deque)

    def check(self, clave: str) -> None:
        t = time.monotonic()
        q = self.hist[clave]
        while q and t - q[0] > self.segundos:
            q.popleft()
        if len(q) >= self.maximo:
            raise HTTPException(429, "Demasiados intentos. Esperá un minuto y probá de nuevo.")
        q.append(t)
