"""
common.py — Utilidades compartidas por Specter-TTY (servidor y cliente).

Contiene:
  1. Framing de mensajes con prefijo de longitud (evita fragmentación TCP).
  2. Capa de cifrado opcional basada en PSK (AES-256-GCM).
  3. Serialización JSON de los frames de la aplicacion.

Diseño anti-forense: nada de esto toca el disco. Todo vive en memoria.
"""

import os
import json
import base64
import struct
import hashlib
import asyncio

# --- Cifrado opcional (defensa en profundidad sobre Tor) ------------------
# Tor ya cifra el transporte y el .onion da E2E hasta el servicio, pero una
# PSK compartida protege el contenido incluso si la clave del hidden service
# se ve comprometida. Si no hay PSK, se opera en texto plano sobre Tor.
try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric.x25519 import (
        X25519PrivateKey, X25519PublicKey,
    )
    from cryptography.hazmat.primitives.serialization import (
        Encoding, PublicFormat,
    )
    _CRYPTO_OK = True
except ImportError:  # pragma: no cover
    _CRYPTO_OK = False

# Salt estatico de la aplicacion. Con una PSK de alta entropia un salt fijo es
# aceptable; el objetivo aqui no es proteger passwords debiles sino derivar una
# clave simetrica estable a ambos lados sin intercambio previo.
_APP_SALT = b"specter-tty::psk::v1"

MAX_FRAME = 64 * 1024  # limite anti-abuso: 64 KiB por frame


class ProtocolError(Exception):
    """Error de framing o de handshake."""


def derive_key(psk: str) -> bytes:
    """Deriva una clave AES-256 de 32 bytes a partir de la PSK."""
    if not _CRYPTO_OK:
        raise RuntimeError(
            "Falta la libreria 'cryptography'. Instala con: pip install cryptography"
        )
    kdf = Scrypt(salt=_APP_SALT, length=32, n=2**15, r=8, p=1)
    return kdf.derive(psk.encode("utf-8"))


def encrypt(key: bytes, plaintext: bytes) -> bytes:
    """AES-256-GCM. Devuelve nonce(12) || ciphertext||tag."""
    aead = AESGCM(key)
    nonce = os.urandom(12)
    return nonce + aead.encrypt(nonce, plaintext, None)


def decrypt(key: bytes, blob: bytes) -> bytes:
    """Inverso de encrypt()."""
    if len(blob) < 13:
        raise ProtocolError("blob cifrado demasiado corto")
    aead = AESGCM(key)
    nonce, ct = blob[:12], blob[12:]
    return aead.decrypt(nonce, ct, None)


# --- Framing asyncio ------------------------------------------------------
# Formato del frame en el cable:  [ uint32 big-endian: longitud ][ payload ]
# El payload es JSON UTF-8, opcionalmente cifrado con AES-GCM si hay key.

async def send_frame(writer: asyncio.StreamWriter, obj: dict, key: bytes | None = None):
    """Serializa obj a JSON, lo cifra si hay key y lo envia con prefijo de longitud."""
    payload = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    if key is not None:
        payload = encrypt(key, payload)
    if len(payload) > MAX_FRAME:
        raise ProtocolError("frame excede el tamano maximo")
    writer.write(struct.pack(">I", len(payload)) + payload)
    await writer.drain()


async def recv_frame(reader: asyncio.StreamReader, key: bytes | None = None) -> dict:
    """Lee un frame completo y devuelve el dict deserializado."""
    header = await reader.readexactly(4)
    (length,) = struct.unpack(">I", header)
    if length == 0 or length > MAX_FRAME:
        raise ProtocolError(f"longitud de frame invalida: {length}")
    payload = await reader.readexactly(length)
    if key is not None:
        payload = decrypt(key, payload)
    return json.loads(payload.decode("utf-8"))


# --- Handshake autenticado X25519 (ECDH) ----------------------------------
# Reemplaza a la PSK estatica como mecanismo principal y aporta:
#   * Forward secrecy: claves efimeras por sesion. Si mañana se filtra la
#     identidad del servidor, las sesiones pasadas NO se pueden descifrar.
#   * Autenticacion del servidor: el servidor tiene una clave de identidad
#     estatica; su 'fingerprint' se comparte fuera de banda y el cliente la
#     fija (--server-key) para impedir un MITM que suplante el .onion.
#   * La PSK, si se aporta, se MEZCLA en la derivacion (defensa extra).
#
# Patron (tipo Noise, simplificado):
#   cliente -> servidor:  E_c            (efimera del cliente)
#   servidor -> cliente:  E_s, S_s       (efimera + estatica del servidor)
#   secreto = DH(E_c,E_s) || DH(E_c,S_s)
#   key     = HKDF(secreto || psk)

def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64d(s: str) -> bytes:
    return base64.b64decode(s.encode("ascii"))


def generate_identity():
    """Genera una clave de identidad estatica X25519 (solo en RAM)."""
    if not _CRYPTO_OK:
        raise RuntimeError("Falta 'cryptography'. Instala: pip install cryptography")
    return X25519PrivateKey.generate()


def _pub_raw(priv) -> bytes:
    return priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def identity_fingerprint(priv) -> str:
    """Fingerprint legible de una clave de identidad (privada) X25519."""
    return fingerprint(_pub_raw(priv))


def fingerprint(pub_raw: bytes) -> str:
    """Huella corta y legible de una clave publica (para verificar fuera de banda)."""
    digest = hashlib.sha256(pub_raw).digest()[:15]
    b32 = base64.b32encode(digest).decode("ascii").lower().rstrip("=")
    return "-".join(b32[i:i + 4] for i in range(0, len(b32), 4))


def _session_key(secret: bytes, psk: str | None) -> bytes:
    ikm = secret + (psk.encode("utf-8") if psk else b"")
    hkdf = HKDF(algorithm=hashes.SHA256(), length=32,
                salt=_APP_SALT, info=b"specter-tty session v1")
    return hkdf.derive(ikm)


async def server_handshake(reader, writer, static_priv, psk: str | None = None) -> bytes:
    """Lado servidor. Devuelve la clave de sesion simetrica (AES-256)."""
    eph = X25519PrivateKey.generate()
    m = await recv_frame(reader)  # sin cifrar: solo claves publicas
    if m.get("type") != "hs_c":
        raise ProtocolError("handshake: mensaje de cliente invalido")
    ec_pub = X25519PublicKey.from_public_bytes(_b64d(m["e"]))
    await send_frame(writer, {
        "type": "hs_s",
        "e": _b64(_pub_raw(eph)),
        "s": _b64(_pub_raw(static_priv)),
    })
    secret = eph.exchange(ec_pub) + static_priv.exchange(ec_pub)
    return _session_key(secret, psk)


async def client_handshake(reader, writer, psk: str | None = None,
                           pin_fpr: str | None = None) -> tuple[bytes, str]:
    """Lado cliente. Devuelve (clave_de_sesion, fingerprint_del_servidor)."""
    eph = X25519PrivateKey.generate()
    await send_frame(writer, {"type": "hs_c", "e": _b64(_pub_raw(eph))})
    m = await recv_frame(reader)
    if m.get("type") != "hs_s":
        raise ProtocolError("handshake: mensaje de servidor invalido")
    es_pub = X25519PublicKey.from_public_bytes(_b64d(m["e"]))
    ss_raw = _b64d(m["s"])
    ss_pub = X25519PublicKey.from_public_bytes(ss_raw)
    srv_fpr = fingerprint(ss_raw)
    if pin_fpr and pin_fpr.strip().lower() != srv_fpr:
        raise ProtocolError(
            f"fingerprint del servidor NO coincide (posible MITM): {srv_fpr}")
    secret = eph.exchange(es_pub) + eph.exchange(ss_pub)
    return _session_key(secret, psk), srv_fpr
