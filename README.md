# Specter-TTY

**Teletype Specter** — comunicación fantasma efímera por línea de comandos sobre un
Tor Hidden Service. Existe solo en el momento y no deja rastro en disco.

> Herramienta de privacidad / comunicación segura. Úsala solo en entornos y
> comunicaciones para los que tengas autorización.

## Inicio rápido

Un solo comando prepara el entorno (crea `.venv`, instala dependencias) y abre el menú:

**Windows**
```bat
start.bat
```

**Linux / macOS**
```bash
chmod +x start.sh   # solo la primera vez
./start.sh
```

El menú te deja **iniciar el servidor**, **conectarte como cliente** o **ver el emblema**.
También puedes saltarte el menú:

```bash
python start.py server     # arranca el servidor y te pregunta puerto/tokens/psk
python start.py client     # conecta y te pregunta onion/token/nick/proxy...
python start.py banner      # solo la vista previa del logo en ceros
```

> Requiere Python 3.10+. El resto se instala solo en el primer arranque.

## Principios de diseño

| Capa | Implementación |
|------|----------------|
| **Red** | Servicio oculto de Tor (`.onion`). Sin IP pública, no indexable, tráfico multicapa cifrado. |
| **Aplicación** | Python + `asyncio` + sockets. El servidor escucha en `127.0.0.1`; Tor expone ese puerto como `.onion`. |
| **Anti-forense** | Sin base de datos. Historial y estado **solo en RAM**. Al cerrar el proceso, todo se destruye. |
| **Cripto** | Handshake **X25519** con *forward secrecy* + **AES-256-GCM** por sesión. El servidor tiene identidad fijable (anti-MITM). PSK opcional que se mezcla en la derivación. |
| **Acceso** | Token de invitación de un solo uso. Sin correos, sin registro. |
| **Interfaz** | 100% CLI, texto puro en la terminal, con banner/emblema del gremio al arrancar. |

## Estructura

```
start.py    lanzador con menu (servidor / cliente / banner)
start.bat   arranque de un clic para Windows (crea venv + instala + menu)
start.sh    arranque para Linux / macOS
common.py   framing con prefijo de longitud + handshake X25519 + AES-256-GCM
server.py   servidor asyncio, RAM-only, control de acceso por token, consola admin
client.py   cliente CLI, enruta por SOCKS5 hacia el .onion
banner.py   emblema del gremio en la terminal (ceros rojos o ASCII de respaldo)
```

## La capa criptográfica (X25519)

Cada conexión negocia una clave de sesión con Diffie-Hellman de curva elíptica:

- **Forward secrecy**: las claves efímeras se generan por sesión y se descartan. Si
  mañana se filtra la identidad del servidor, las sesiones pasadas **no** se pueden
  descifrar.
- **Autenticación del servidor**: el servidor tiene una clave de identidad estática.
  Su *fingerprint* (p. ej. `ipka-ywnb-z6z3-bebi-bmrv-ewzv`) se muestra al arrancar.
  Compártelo **fuera de banda** y en el cliente fíjalo con `--server-key`: si un
  atacante intenta suplantar tu `.onion`, el handshake se aborta.
- **PSK opcional**: si pasas `--psk`, la frase se mezcla en la derivación HKDF como
  capa extra (hay que aportarla en servidor y cliente).

## El banner / logo del gremio

Al iniciar, el servidor y el cliente muestran el emblema del gremio en la terminal.
Se detecta automáticamente el logo (`logo.png`, `Troyan2.jpg`, `logo.jpg`) y se
renderiza con `Pillow`. Hay dos estilos:

- **`zeros`** (por defecto): tu logo dibujado con `0` en tonos de rojo sobre negro.
- **`half`**: medio-bloques `▀` a color verdadero (más fotográfico).

Si no hay imagen o falta `Pillow`, se usa un emblema ASCII de respaldo.

```bash
pip install Pillow                    # para renderizar el logo real
python banner.py Troyan2.jpg zeros    # vista previa en ceros (por defecto)
python banner.py Troyan2.jpg half     # vista previa a color verdadero
```

Puedes forzar la ruta con `--logo mi_logo.png` tanto en el servidor como en el cliente.

## Instalación

```bash
python -m venv .venv && source .venv/bin/activate   # (opcional)
pip install -r requirements.txt
```

## 1. Arrancar el servidor (en la máquina que hospedará el .onion)

```bash
# Genera 3 tokens al arrancar y activa cifrado de aplicación con PSK
python server.py --port 9000 --tokens 3 --psk "una-frase-larga-y-secreta"
```

Consola de administración (stdin del servidor):

```
/token       genera y muestra un token de invitación nuevo
/token 5     genera 5 tokens
/tokens      cuántos tokens sin usar quedan
/who         clientes conectados
/wipe        borra el historial en RAM al instante
/quit        apaga el servidor (destruye toda la memoria)
```

También puedes pasar la PSK por variable de entorno en vez de la línea de comandos
(evita que quede en el historial del shell):

```bash
export SPECTER_PSK="una-frase-larga-y-secreta"
python server.py --port 9000 --tokens 3
```

## 2. Exponer el servidor como Hidden Service (`torrc` en Linux)

Instala Tor: `sudo apt install tor` (Debian/Ubuntu).

Edita `/etc/tor/torrc` y añade:

```
# --- Specter-TTY Hidden Service ---
HiddenServiceDir /var/lib/tor/specter_tty/
HiddenServicePort 9000 127.0.0.1:9000
```

- `HiddenServiceDir`: carpeta donde Tor guarda la clave privada y el hostname del servicio.
- `HiddenServicePort 9000 127.0.0.1:9000`: el puerto **virtual** 9000 del `.onion`
  se reenvía al puerto **local** 9000 donde escucha `server.py`.

Reinicia Tor y lee la dirección `.onion` generada:

```bash
sudo systemctl restart tor
sudo cat /var/lib/tor/specter_tty/hostname
# -> algo como: k7f...v3qd.onion
```

> La carpeta `HiddenServiceDir` contiene la **clave privada** del servicio.
> Protégela: quien la tenga puede suplantar tu `.onion`. Para un despliegue
> verdaderamente efímero puedes montar esa carpeta en un `tmpfs` (RAM) para
> que la identidad del servicio también desaparezca al reiniciar.

## 3. Conectar el cliente

El cliente necesita un proxy SOCKS5 de Tor:
- Demonio `tor` del sistema: `127.0.0.1:9050`
- Tor Browser: `127.0.0.1:9150`

```bash
python client.py \
  --onion k7f...v3qd.onion \
  --port 9000 \
  --token <TOKEN_QUE_TE_PASARON> \
  --nick alice \
  --proxy 127.0.0.1:9050 \
  --server-key ipka-ywnb-z6z3-bebi-bmrv-ewzv \
  --psk "una-frase-larga-y-secreta"
```

- El **token** se quema al usarse (un solo uso).
- `--server-key` es el *fingerprint* que el servidor imprime al arrancar; fíjalo para
  garantizar que hablas con TU servidor y no con un impostor (protección anti-MITM).
- La `--psk`, si la usas, debe coincidir exactamente con la del servidor.

Comandos dentro del chat: `/quit` para salir, `/who` para ver tu nick. Cualquier
otra línea se envía como mensaje.

## Notas de OPSEC

- **DNS por el proxy** (`rdns=True`): la resolución la hace Tor, no tu máquina.
  Evita fugas de DNS que revelarían qué `.onion` visitas.
- **Sin logging**: ni servidor ni cliente escriben a disco. La consola es volátil.
- **Doble cifrado**: Tor ya cifra el transporte; la PSK añade una capa de aplicación
  que protege el contenido incluso si la clave del hidden service se compromete.
- **Historial acotado**: el servidor retiene como máximo `HISTORY_LIMIT` (200) mensajes
  en RAM; `/wipe` los elimina al instante.
- La PSK y los tokens son secretos: compártelos por un canal seguro y fuera de banda.
