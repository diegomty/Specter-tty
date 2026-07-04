"""
banner.py — Emblema de Specter-TTY para la terminal.

Al iniciar muestra el logo del gremio:
  * Si existe un archivo de imagen (por defecto 'logo.png') y esta instalado
    Pillow, lo renderiza a color real (truecolor) usando medio-bloques ▀,
    reproduciendo fielmente tu logo dentro de la terminal.
  * Si no, dibuja un emblema ASCII de respaldo (caballos + yelmo + espada)
    en rojo sobre negro.

Nada de esto se escribe a disco.
"""

import os
import sys
import shutil

# --- Paleta ANSI ----------------------------------------------------------
RED   = "\033[38;5;196m"
DRED  = "\033[38;5;88m"
GREY  = "\033[38;5;240m"
BOLD  = "\033[1m"
RESET = "\033[0m"


def enable_ansi():
    """Habilita ANSI + salida UTF-8 en la consola de Windows (VT processing)."""
    # Asegura que los caracteres de bloque Unicode se puedan imprimir.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    if os.name != "nt":
        return
    try:
        import ctypes
        k = ctypes.windll.kernel32
        # STDOUT (-11): activa ENABLE_VIRTUAL_TERMINAL_PROCESSING (0x0004)
        h = k.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        k.GetConsoleMode(h, ctypes.byref(mode))
        k.SetConsoleMode(h, mode.value | 0x0004)
    except Exception:
        pass


# --- Emblema ASCII de respaldo -------------------------------------------
_CREST = r"""
             ▟▛
     ▐▙      ▐▌      ▟▌
    ▟███▖    ▐▌    ▗███▙
   ▟█████▖   ▐▌   ▗█████▙
  ▐███▘ ▜▌ ▗▄▟█▙▄▖ ▐▛ ▝███▌
  ▐██▌    ▟███████▙    ▐██▌
   ▜█▌   ▟███▀▀▀███▙   ▐█▛
    ▜▌  ▐██▘ ▟█▙ ▝██▌  ▐▛
        ▐█▙ ▐███▌ ▟█▌
         ▜██▙▟█▙██▛
          ▜███████▛
           ▝▜███▛▘
             ▜█▛
"""

# --- Wordmark "SPECTER-TTY" en bloques ------------------------------------
_FONT = {
    "S": ["███", "█  ", "███", "  █", "███"],
    "P": ["███", "█ █", "███", "█  ", "█  "],
    "E": ["███", "█  ", "██ ", "█  ", "███"],
    "C": ["███", "█  ", "█  ", "█  ", "███"],
    "T": ["███", " █ ", " █ ", " █ ", " █ "],
    "R": ["███", "█ █", "██ ", "█ █", "█ █"],
    "Y": ["█ █", "█ █", " █ ", " █ ", " █ "],
    "-": ["   ", "   ", "███", "   ", "   "],
    " ": ["  ", "  ", "  ", "  ", "  "],
}


def _wordmark(text: str) -> list[str]:
    rows = ["", "", "", "", ""]
    for ch in text.upper():
        glyph = _FONT.get(ch, _FONT[" "])
        for i in range(5):
            rows[i] += glyph[i] + " "
    return rows


def _center(line: str, width: int) -> str:
    pad = max(0, (width - _visible_len(line)) // 2)
    return " " * pad + line


def _visible_len(s: str) -> int:
    # longitud sin contar secuencias ANSI
    out, i = 0, 0
    while i < len(s):
        if s[i] == "\033":
            while i < len(s) and s[i] != "m":
                i += 1
            i += 1
        else:
            out += 1
            i += 1
    return out


def _render_zeros(path: str, cols: int, thresh: int = 55) -> bool:
    """Renderiza la imagen como arte de CEROS rojos. True si tuvo exito.

    Pixel oscuro (fondo) -> espacio.  Pixel con color -> '0' en un tono de rojo
    proporcional a su brillo. Reproduce tu logo del gremio en la terminal.
    """
    try:
        from PIL import Image
    except ImportError:
        return False
    try:
        img = Image.open(path).convert("RGB")
    except Exception:
        return False

    w, h = img.size
    cols = min(cols, 100)
    rows = max(1, int(h / w * cols * 0.5))  # los caracteres son ~2x mas altos
    img = img.resize((cols, rows))
    px = img.load()

    pad = max(0, (shutil.get_terminal_size((80, 24)).columns - cols) // 2)
    prefix = " " * pad
    for y in range(rows):
        parts, prev = [prefix], None
        for x in range(cols):
            r, g, b = px[x, y]
            bright = max(r, g, b)
            if bright < thresh:
                if prev is not None:
                    parts.append(RESET); prev = None
                parts.append(" ")
            else:
                col = 196 if bright > 200 else 160 if bright > 140 else 124 if bright > 90 else 88
                if col != prev:
                    parts.append(f"\033[38;5;{col}m"); prev = col
                parts.append("0")
        if prev is not None:
            parts.append(RESET)
        print("".join(parts))
    return True


def _render_image(path: str, cols: int) -> bool:
    """Renderiza una imagen a la terminal con medio-bloques truecolor. True si OK."""
    try:
        from PIL import Image
    except ImportError:
        return False
    try:
        img = Image.open(path).convert("RGB")
    except Exception:
        return False

    max_w = min(cols, 100)
    w, h = img.size
    # cada caracter ▀ representa 2 pixeles verticales -> corrige el aspecto
    new_w = max_w
    new_h = max(2, int(h / w * new_w * 0.5))
    if new_h % 2:
        new_h += 1
    img = img.resize((new_w, new_h))
    px = img.load()

    lines = []
    for y in range(0, new_h, 2):
        row = []
        for x in range(new_w):
            rt, gt, bt = px[x, y]       # pixel superior -> color de texto
            rb, gb, bb = px[x, y + 1]   # pixel inferior -> color de fondo
            row.append(f"\033[38;2;{rt};{gt};{bt}m\033[48;2;{rb};{gb};{bb}m▀")
        row.append(RESET)
        lines.append("".join(row))
    print("\n".join(lines))
    return True


def _find_logo(logo_path: str | None) -> str:
    """Devuelve la primera ruta de logo existente (permite varios nombres)."""
    for cand in (logo_path, "logo.png", "Troyan2.jpg", "logo.jpg"):
        if cand and os.path.isfile(cand):
            return cand
    return ""


def show_banner(logo_path: str | None = "logo.png", subtitle: str = "",
                style: str = "zeros"):
    """Muestra el emblema y el wordmark al arrancar.

    style="zeros" -> arte de ceros rojos (por defecto).
    style="half"  -> medio-bloques truecolor (mas fotografico).
    """
    enable_ansi()
    cols = shutil.get_terminal_size((80, 24)).columns

    print()
    rendered = False
    candidate = _find_logo(logo_path)
    if candidate:
        if style == "zeros":
            rendered = _render_zeros(candidate, cols)
        else:
            rendered = _render_image(candidate, cols)

    if not rendered:
        for line in _CREST.strip("\n").splitlines():
            print(RED + _center(line, cols) + RESET)

    print()
    for row in _wordmark("SPECTER-TTY"):
        print(BOLD + RED + _center(row, cols) + RESET)
    print()
    tag = GREY + _center("« teletype specter :: comunicacion efimera »", cols) + RESET
    print(tag)
    if subtitle:
        print(DRED + _center(subtitle, cols) + RESET)
    print()


if __name__ == "__main__":
    # Vista previa:  python banner.py [ruta_logo] [zeros|half]
    path = sys.argv[1] if len(sys.argv) > 1 else "logo.png"
    style = sys.argv[2] if len(sys.argv) > 2 else "zeros"
    show_banner(path, subtitle="vista previa del banner", style=style)
