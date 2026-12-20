"""Verschlüsselung, damit nur du die Treffer siehst.

Das Projekt liegt öffentlich auf GitHub (nur so ist die Handy-Seite kostenlos).
Darum werden die Tagesdaten und das Journal mit deinem Passwort verschlüsselt
(AES-256-GCM, Schlüssel per PBKDF2 aus dem Passwort). Die Seite entschlüsselt
erst auf deinem Handy, nachdem du das Passwort eingegeben hast.
Das Passwort liegt als GitHub-Secret RADAR_PASSWORT, nie im Code.
"""
from __future__ import annotations

import base64
import json
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

RUNDEN = 250_000


def _schluessel(passwort: str, salz: bytes) -> bytes:
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salz, iterations=RUNDEN).derive(passwort.encode())


def verschluesseln(text: str, passwort: str) -> str:
    salz, nonce = os.urandom(16), os.urandom(12)
    geheim = AESGCM(_schluessel(passwort, salz)).encrypt(nonce, text.encode(), None)
    b64 = lambda b: base64.b64encode(b).decode()
    return json.dumps({"v": 1, "runden": RUNDEN, "salz": b64(salz), "nonce": b64(nonce), "daten": b64(geheim)})


def entschluesseln(paket: str, passwort: str) -> str:
    p = json.loads(paket)
    d = lambda k: base64.b64decode(p[k])
    return AESGCM(_schluessel(passwort, d("salz"))).decrypt(d("nonce"), d("daten"), None).decode()
