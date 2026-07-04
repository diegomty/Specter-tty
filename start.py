#!/usr/bin/env python3
"""
start.py — Lanzador de Specter-TTY.

Menu unico para arrancar el servidor o conectar como cliente sin recordar los
argumentos. Uso:

    python start.py            # menu interactivo
    python start.py server     # arranca el servidor directo
    python start.py client     # conecta como cliente directo
    python start.py banner      # solo la vista previa del emblema
"""

import os
import sys
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable

RED = "\033[38;5;196m"
GREY = "\033[38;5;240m"
BOLD = "\033[1m"
RESET = "\033[0m"


def _run(script: str, args: list[str]):
    """Ejecuta un modulo heredando la consola (stdin/stdout/stderr)."""
    try:
        subprocess.run([PY, os.path.join(HERE, script), *args], cwd=HERE)
    except KeyboardInterrupt:
        pass


def ask(prompt: str, default: str = "") -> str:
    sufijo = f" [{default}]" if default else ""
    val = input(f"{prompt}{sufijo}: ").strip()
    return val or default


def start_server():
    print(f"\n{BOLD}{RED}== Iniciar SERVIDOR =={RESET}")
    port = ask("Puerto local", "9000")
    tokens = ask("Cuantos tokens de invitacion generar", "3")
    psk = ask("PSK opcional (Enter para omitir)", "")
    args = ["--port", port, "--tokens", tokens]
    if psk:
        args += ["--psk", psk]
    print(f"{GREY}Sugerencia: en otra terminal expon el puerto {port} como .onion "
          f"(ver README).{RESET}\n")
    _run("server.py", args)


def start_client():
    print(f"\n{BOLD}{RED}== Conectar como CLIENTE =={RESET}")
    modo = ask("Modo: [L]ocal (pruebas, sin Tor) o [T]or", "L").lower()
    port = ask("Puerto del servicio", "9000")
    token = ask("Token de invitacion")
    nick = ask("Tu alias (nick)", "anon")
    args = ["--port", port, "--token", token, "--nick", nick]

    if modo.startswith("t"):
        onion = ask("Direccion .onion del servidor")
        if not onion:
            print(f"{RED}Necesitas la direccion .onion. Abortado.{RESET}")
            return
        proxy = ask("Proxy SOCKS5 de Tor", "127.0.0.1:9050")
        args += ["--onion", onion, "--proxy", proxy]
    else:
        host = ask("Host del servidor", "127.0.0.1")
        args += ["--host", host]

    server_key = ask("Fingerprint del servidor (--server-key, recomendado)", "")
    psk = ask("PSK opcional (debe coincidir con el servidor)", "")
    if server_key:
        args += ["--server-key", server_key]
    if psk:
        args += ["--psk", psk]
    _run("client.py", args)


def menu():
    print(f"\n{BOLD}{RED}  S P E C T E R - T T Y{RESET}")
    print(f"{GREY}  teletype specter :: comunicacion efimera sobre Tor{RESET}\n")
    print(f"  {BOLD}1{RESET}) Iniciar SERVIDOR  (hospedar el canal)")
    print(f"  {BOLD}2{RESET}) Conectar como CLIENTE  (unirse a un canal)")
    print(f"  {BOLD}3{RESET}) Vista previa del emblema")
    print(f"  {BOLD}0{RESET}) Salir\n")
    op = input("Elige una opcion: ").strip()
    if op == "1":
        start_server()
    elif op == "2":
        start_client()
    elif op == "3":
        _run("banner.py", ["Troyan2.jpg", "zeros"])
    else:
        print("Hasta la proxima, fantasma.")


def main():
    # habilita ANSI/UTF-8 en Windows
    try:
        from banner import enable_ansi
        enable_ansi()
    except Exception:
        pass

    arg = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    if arg in ("server", "servidor", "s"):
        start_server()
    elif arg in ("client", "cliente", "c"):
        start_client()
    elif arg in ("banner", "logo"):
        _run("banner.py", ["Troyan2.jpg", "zeros"])
    else:
        menu()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nHasta la proxima, fantasma.")
