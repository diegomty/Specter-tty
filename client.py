#!/usr/bin/env python3
"""
client.py — Cliente CLI de Specter-TTY.

Se conecta al servidor a traves del proxy SOCKS5 de Tor para alcanzar la
direccion .onion. Toda la interaccion es texto puro en la terminal; no se
escribe nada al disco.

Uso tipico (Tor Browser expone SOCKS5 en 127.0.0.1:9150; el demonio tor en 9050):

    python client.py --onion abcdef...xyz.onion --port 9000 \\
                     --token <TOKEN> --nick alice \\
                     --proxy 127.0.0.1:9050 --psk "mi-clave-secreta"

Comandos dentro del chat:
    /quit      salir
    /who       (informativo local) muestra tu nick
    cualquier otra linea se envia como mensaje.
"""

import sys
import socket
import asyncio
import argparse

import socks  # PySocks: pip install PySocks

from common import send_frame, recv_frame, client_handshake, ProtocolError
from banner import show_banner

KEY = None
MY_NICK = None


def connect_via_socks(onion: str, port: int, proxy_host: str, proxy_port: int) -> socket.socket:
    """
    Crea un socket enrutado por SOCKS5 y lo conecta a la direccion .onion.
    rdns=True: la resolucion DNS la hace el proxy (Tor), no la maquina local.
    Esto es CLAVE en OPSEC: evita fugas de DNS que revelarian el .onion.
    """
    s = socks.socksocket()
    s.set_proxy(socks.SOCKS5, proxy_host, proxy_port, rdns=True)
    s.settimeout(60)
    s.connect((onion, port))
    s.settimeout(None)
    return s


async def reader_loop(reader: asyncio.StreamReader):
    """Recibe frames del servidor y los pinta en la terminal."""
    try:
        while True:
            frame = await recv_frame(reader, KEY)
            ftype = frame.get("type")
            if ftype == "msg":
                print(f"[{frame.get('ts','')}] {frame.get('nick','?')}: {frame.get('text','')}")
            elif ftype == "system":
                print(f"[{frame.get('ts','')}] {frame.get('text','')}")
            elif ftype == "banner":
                pass  # ya negociamos en el handshake
            elif ftype == "pong":
                pass
    except (asyncio.IncompleteReadError, ConnectionResetError):
        print("\n[*] Conexion cerrada por el servidor.")
    except ProtocolError as e:
        print(f"\n[!] Error de protocolo: {e}")
    except asyncio.CancelledError:
        pass


async def stdin_loop(writer: asyncio.StreamWriter):
    """Lee lineas de la terminal y las envia como mensajes."""
    loop = asyncio.get_running_loop()
    try:
        while True:
            line = await loop.run_in_executor(None, sys.stdin.readline)
            if not line:  # EOF (Ctrl+D)
                break
            text = line.rstrip("\n")
            if not text:
                continue
            if text in ("/quit", "/exit"):
                await send_frame(writer, {"type": "quit"}, KEY)
                break
            if text == "/who":
                print(f"    tu nick: {MY_NICK}")
                continue
            await send_frame(writer, {"type": "msg", "text": text}, KEY)
    except (ConnectionResetError, BrokenPipeError):
        print("\n[*] No se pudo enviar: conexion perdida.")
    except asyncio.CancelledError:
        pass


async def main_async(args):
    global KEY, MY_NICK
    show_banner(args.logo, subtitle="CLIENTE :: enlace fantasma")

    loop = asyncio.get_running_loop()
    if args.host:
        # --- Modo DIRECTO (pruebas locales, sin Tor) ---
        print(f"[*] Conexion directa a {args.host}:{args.port} (sin Tor)...")
        try:
            reader, writer = await asyncio.open_connection(args.host, args.port)
        except Exception as e:
            print(f"[!] No se pudo conectar: {e}")
            print(f"    Verifica que el servidor este escuchando en {args.host}:{args.port}.")
            return
    else:
        # --- Modo TOR (SOCKS5 -> .onion) ---
        if not args.onion:
            print("[!] Falta --onion (o usa --host para pruebas locales).")
            return
        proxy_host, proxy_port = args.proxy.rsplit(":", 1)
        print(f"[*] Enrutando por SOCKS5 {args.proxy} -> {args.onion}:{args.port} ...")
        try:
            raw = await loop.run_in_executor(
                None, connect_via_socks, args.onion, args.port, proxy_host, int(proxy_port)
            )
        except Exception as e:
            print(f"[!] No se pudo conectar por Tor: {e}")
            print("    Verifica que Tor este corriendo y el .onion sea correcto.")
            return
        raw.setblocking(False)
        reader, writer = await asyncio.open_connection(sock=raw)

    # --- Handshake criptografico X25519 (deriva la clave de sesion) ---
    try:
        KEY, srv_fpr = await client_handshake(reader, writer, args.psk, args.server_key)
    except ProtocolError as e:
        print(f"[!] Handshake abortado: {e}")
        writer.close()
        return
    if args.server_key:
        print(f"[*] Identidad del servidor verificada: {srv_fpr}")
    else:
        print(f"[*] Fingerprint del servidor: {srv_fpr}")
        print( "    (fijalo con --server-key para protegerte de un MITM)")

    # --- Autenticacion con token ---
    banner = await recv_frame(reader, KEY)
    if banner.get("type") == "banner":
        print(f"[*] {banner.get('text','')}")

    await send_frame(writer, {"type": "auth", "token": args.token, "nick": args.nick}, KEY)
    resp = await recv_frame(reader, KEY)

    if resp.get("type") != "auth_ok":
        print(f"[!] Autenticacion fallida: {resp.get('reason','desconocido')}")
        writer.close()
        return

    MY_NICK = resp.get("nick", args.nick)
    print(f"[*] Autenticado como '{MY_NICK}'. Escribe y pulsa Enter. /quit para salir.\n")

    # Historial efimero que el servidor tenia en RAM
    for m in resp.get("history", []):
        print(f"[{m.get('ts','')}] {m.get('nick','?')}: {m.get('text','')}")

    r_task = asyncio.create_task(reader_loop(reader))
    s_task = asyncio.create_task(stdin_loop(writer))
    done, pending = await asyncio.wait({r_task, s_task}, return_when=asyncio.FIRST_COMPLETED)
    for t in pending:
        t.cancel()
    try:
        writer.close()
        await writer.wait_closed()
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser(description="Specter-TTY :: cliente de chat efimero (Tor)")
    parser.add_argument("--onion", help="direccion .onion del servidor (modo Tor)")
    parser.add_argument("--host", help="conexion DIRECTA sin Tor (p.ej. 127.0.0.1 para pruebas locales)")
    parser.add_argument("--port", type=int, default=9000, help="puerto del servicio (default 9000)")
    parser.add_argument("--token", required=True, help="token de invitacion de un solo uso")
    parser.add_argument("--nick", default="anon", help="alias para el chat")
    parser.add_argument("--proxy", default="127.0.0.1:9050",
                        help="proxy SOCKS5 de Tor (default 127.0.0.1:9050; Tor Browser: 9150)")
    parser.add_argument("--psk", help="clave precompartida opcional (debe coincidir con el servidor)")
    parser.add_argument("--server-key", dest="server_key",
                        help="fingerprint esperado del servidor (anti-MITM; recomendado)")
    parser.add_argument("--logo", default="logo.png",
                        help="ruta del logo del gremio para el banner (default logo.png)")
    args = parser.parse_args()

    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        print("\n[*] Cliente cerrado. Sin rastro en disco.")


if __name__ == "__main__":
    main()
