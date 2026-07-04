#!/usr/bin/env python3
"""
server.py — Servidor de Specter-TTY.

Chat efimero cliente-servidor:
  * asyncio + sockets, multiples conexiones concurrentes.
  * Cero logging a disco. Historial y estado SOLO en RAM.
  * Control de acceso por 'Token de Invitacion' de un solo uso.
  * Cifrado de aplicacion opcional via PSK (--psk).

El servidor escucha en 127.0.0.1:<puerto>. Es el demonio de Tor quien expone
ese puerto local como un Hidden Service .onion (ver README.md).

Al detener el proceso (Ctrl+C) toda la memoria se destruye: no queda rastro.
"""

import os
import sys
import time
import signal
import secrets
import asyncio
import argparse

from common import (
    send_frame, recv_frame, ProtocolError,
    generate_identity, identity_fingerprint, server_handshake,
)
from banner import show_banner

# --- Estado global EN MEMORIA (se pierde al cerrar el proceso) -------------
MESSAGES: list[dict] = []          # historial efimero
CLIENTS: dict[str, dict] = {}      # nick -> {"writer":..., "key":...}
TOKENS: set[str] = set()           # tokens de invitacion validos (un solo uso)
HISTORY_LIMIT = 200                # cuantos mensajes retiene la RAM

STATIC_PRIV = None                 # clave de identidad X25519 del servidor
PSK: str | None = None             # frase precompartida opcional (se mezcla en HKDF)


def gen_token() -> str:
    """Genera un token de invitacion aleatorio y criptograficamente seguro."""
    return secrets.token_urlsafe(24)


def now() -> str:
    return time.strftime("%H:%M:%S", time.localtime())


async def broadcast(obj: dict, exclude: str | None = None):
    """Envia un frame a todos los clientes (cada uno con SU clave de sesion)."""
    dead = []
    for nick, conn in list(CLIENTS.items()):
        if nick == exclude:
            continue
        try:
            await send_frame(conn["writer"], obj, conn["key"])
        except Exception:
            dead.append(nick)
    for nick in dead:
        CLIENTS.pop(nick, None)


def add_message(nick: str, text: str) -> dict:
    """Registra un mensaje en la lista temporal (con recorte de historial)."""
    msg = {"type": "msg", "nick": nick, "text": text, "ts": now()}
    MESSAGES.append(msg)
    if len(MESSAGES) > HISTORY_LIMIT:
        del MESSAGES[: len(MESSAGES) - HISTORY_LIMIT]
    return msg


async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    """Maneja una conexion: handshake de token -> loop de chat."""
    peer = "unknown"
    nick = None
    key = None
    try:
        # --- Handshake criptografico X25519 (forward secrecy + auth servidor) ---
        key = await asyncio.wait_for(
            server_handshake(reader, writer, STATIC_PRIV, PSK), timeout=30)

        # --- Handshake / control de acceso ---
        await send_frame(writer, {"type": "banner",
                                  "text": "Specter-TTY :: presenta AUTH <token> <nick>"}, key)
        hello = await asyncio.wait_for(recv_frame(reader, key), timeout=30)

        if hello.get("type") != "auth":
            await send_frame(writer, {"type": "auth_fail", "reason": "handshake invalido"}, key)
            return

        token = str(hello.get("token", ""))
        want_nick = str(hello.get("nick", "")).strip()[:24] or "anon"

        # Validacion del token de un solo uso: se consume al usarse.
        if token not in TOKENS:
            await send_frame(writer, {"type": "auth_fail", "reason": "token invalido o ya usado"}, key)
            return
        TOKENS.discard(token)  # quemar el token: un solo uso

        # Nick unico
        nick = want_nick
        suffix = 1
        while nick in CLIENTS:
            suffix += 1
            nick = f"{want_nick}#{suffix}"

        CLIENTS[nick] = {"writer": writer, "key": key}
        peer = nick
        await send_frame(writer, {"type": "auth_ok", "nick": nick,
                                  "history": MESSAGES[-HISTORY_LIMIT:]}, key)
        await broadcast({"type": "system", "text": f"*** {nick} entro al canal", "ts": now()},
                        exclude=nick)
        print(f"[+] {nick} conectado  (activos: {len(CLIENTS)})")

        # --- Loop de chat ---
        while True:
            frame = await recv_frame(reader, key)
            ftype = frame.get("type")
            if ftype == "msg":
                text = str(frame.get("text", ""))[:4096].strip()
                if not text:
                    continue
                msg = add_message(nick, text)
                await broadcast(msg)  # incluye al emisor: eco unico
            elif ftype == "quit":
                break
            elif ftype == "ping":
                await send_frame(writer, {"type": "pong"}, key)

    except (asyncio.IncompleteReadError, ConnectionResetError):
        pass
    except asyncio.TimeoutError:
        pass
    except ProtocolError as e:
        print(f"[!] error de protocolo con {peer}: {e}")
    except Exception as e:  # pragma: no cover
        print(f"[!] error con {peer}: {e}")
    finally:
        if nick and CLIENTS.get(nick, {}).get("writer") is writer:
            CLIENTS.pop(nick, None)
            await broadcast({"type": "system", "text": f"*** {nick} salio del canal", "ts": now()})
            print(f"[-] {nick} desconectado  (activos: {len(CLIENTS)})")
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def admin_console():
    """
    Consola de administracion en el mismo proceso (stdin).
    Comandos:
      /token          genera y muestra un nuevo token de invitacion
      /token N        genera N tokens
      /who            lista clientes conectados
      /tokens         cuantos tokens sin usar quedan
      /wipe           borra el historial en RAM inmediatamente
      /quit           apaga el servidor (destruye toda la memoria)
    """
    loop = asyncio.get_running_loop()
    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:
            # stdin cerrado (p.ej. ejecucion sin terminal): no hacer busy-loop
            await asyncio.sleep(1.0)
            continue
        cmd, *rest = line.strip().split()
        if not cmd:
            continue
        if cmd == "/token":
            n = int(rest[0]) if rest and rest[0].isdigit() else 1
            for _ in range(n):
                t = gen_token()
                TOKENS.add(t)
                print(f"    token: {t}")
        elif cmd == "/tokens":
            print(f"    tokens sin usar: {len(TOKENS)}")
        elif cmd == "/who":
            print(f"    conectados ({len(CLIENTS)}): {', '.join(CLIENTS) or '-'}")
        elif cmd == "/wipe":
            MESSAGES.clear()
            print("    historial en RAM borrado.")
        elif cmd == "/quit":
            print("    apagando... la memoria se destruye.")
            os.kill(os.getpid(), signal.SIGINT)
            return
        else:
            print("    comandos: /token [N] /tokens /who /wipe /quit")


async def main_async(args):
    global STATIC_PRIV, PSK
    PSK = args.psk

    # Identidad criptografica del servidor (solo en RAM). Su fingerprint se
    # comparte fuera de banda; los clientes lo fijan con --server-key.
    STATIC_PRIV = generate_identity()
    srv_fpr = identity_fingerprint(STATIC_PRIV)

    show_banner(args.logo, subtitle="SERVIDOR :: nodo de mando")

    print(f"[*] Identidad del servidor (fingerprint): {srv_fpr}")
    print( "    -> comparte esto fuera de banda; el cliente lo fija con --server-key")
    if PSK:
        print("[*] PSK adicional: ACTIVADA (mezclada en la derivacion de clave)")
    print("[*] Forward secrecy: ACTIVA (X25519 efimero por sesion, AES-256-GCM)")

    # Tokens iniciales de arranque
    for _ in range(args.tokens):
        TOKENS.add(gen_token())
    if TOKENS:
        print(f"[*] {len(TOKENS)} token(s) de invitacion generados al arranque:")
        for t in sorted(TOKENS):
            print(f"    token: {t}")

    server = await asyncio.start_server(handle_client, args.host, args.port)
    addr = ", ".join(str(s.getsockname()) for s in server.sockets)
    print(f"[*] Specter-TTY escuchando en {addr}")
    print("[*] Expon este puerto como Hidden Service via torrc (ver README.md).")
    print("[*] Consola admin lista. Escribe /token para invitar, /quit para apagar.\n")

    console = asyncio.create_task(admin_console())
    async with server:
        try:
            await server.serve_forever()
        except asyncio.CancelledError:
            pass
        finally:
            console.cancel()


def main():
    parser = argparse.ArgumentParser(description="Specter-TTY :: servidor de chat efimero")
    parser.add_argument("--host", default="127.0.0.1", help="interfaz local (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=9000, help="puerto local (default 9000)")
    parser.add_argument("--psk", default=os.environ.get("SPECTER_PSK"),
                        help="clave precompartida para cifrado de aplicacion (o env SPECTER_PSK)")
    parser.add_argument("--tokens", type=int, default=1,
                        help="cuantos tokens de invitacion generar al arrancar (default 1)")
    parser.add_argument("--logo", default="logo.png",
                        help="ruta del logo del gremio para el banner (default logo.png)")
    args = parser.parse_args()

    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        # Anti-forense: al morir el proceso, RAM liberada. Nada persiste.
        MESSAGES.clear()
        CLIENTS.clear()
        TOKENS.clear()
        print("\n[*] Servidor detenido. Memoria destruida. Sin rastro en disco.")


if __name__ == "__main__":
    main()
