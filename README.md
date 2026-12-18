# Puntos Palermo

Programa de puntos para Nuevo Palermo Repuestos. El cliente escanea un QR en el mostrador, la caja carga lo que ya cobró y le suma puntos, y el panel muestra quién no volvió y arma el mensaje de WhatsApp.

| Dirección | Para quién |
| --- | --- |
| `/c` | El celular del cliente (lo abre el QR) |
| `/caja` | Los vendedores (usuario y PIN) |
| `/panel` | El administrador: clientes, reglas y premios |
| `/cartel` | El cartel con el QR, listo para imprimir |

Stack: Python 3.10 o más, FastAPI y SQLite. El frontend es HTML y JavaScript sin compilar, en `static/`.

## Probarlo en tu compu

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python manage.py init
python manage.py usuario Claudio --rol admin
python manage.py usuario caja1
python manage.py demo            # opcional: 9 clientes de ejemplo para ver el panel
uvicorn app.main:app --reload --port 8010
```

Abrí `http://localhost:8010/caja` en una ventana y `http://localhost:8010/c?qr=1` en una ventana de incógnito (así son dos "personas" distintas). Cuando el cliente se identifica, aparece en la caja; cargás el importe y el celular se actualiza solo.

Para probar con tu celular en la misma red: corré `PP_BASE_URL=http://IP-de-tu-compu:8010 uvicorn app.main:app --host 0.0.0.0 --port 8010` y abrí `/cartel`: el QR va a apuntar a tu compu.

Tests: `pytest`

## Subirlo al VPS (Ubuntu)

### 1. Subdominio

En el panel de DNS donde tengas el dominio, creá un registro **A**: `puntos` → la IP del VPS. Puede tardar unos minutos en propagarse.

### 2. Archivos, usuario y entorno

```bash
# en tu compu
scp puntos-palermo.zip usuario@IP-DEL-VPS:/tmp/

# en el VPS
sudo apt update && sudo apt install -y python3-venv unzip sqlite3
sudo unzip /tmp/puntos-palermo.zip -d /opt/
sudo adduser --system --group --no-create-home --home /opt/puntos-palermo puntos
cd /opt/puntos-palermo
sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt
sudo cp .env.example .env
sudo nano .env                      # cambiá PP_BASE_URL por tu subdominio
sudo mkdir -p data && sudo chown -R puntos:puntos /opt/puntos-palermo
sudo chmod 600 .env
```

### 3. Base y usuarios

Un atajo para correr `manage.py` como el usuario del servicio y con el `.env` cargado:

```bash
pp() { sudo -u puntos bash -c "cd /opt/puntos-palermo && set -a && . ./.env && set +a && .venv/bin/python manage.py $*"; }

pp init
pp usuario Claudio --rol admin      # te pide el PIN
pp usuario caja1                    # un usuario por vendedor o uno compartido
```

### 4. Servicio

```bash
sudo cp deploy/puntos-palermo.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now puntos-palermo
systemctl status puntos-palermo
curl -I http://127.0.0.1:8010/c      # tiene que dar 200
```

### 5. HTTPS

Primero fijate si ya hay algo escuchando en los puertos 80 y 443:

```bash
sudo ss -tlnp | grep -E ':(80|443) '
```

**Si no hay nada: Caddy.** Instalalo con el paquete para Ubuntu (instrucciones en caddyserver.com/docs/install), copiá `deploy/Caddyfile` a `/etc/caddy/Caddyfile`, cambiá el dominio y corré `sudo systemctl reload caddy`. Caddy saca y renueva el certificado solo.

**Si ya usás Nginx:** copiá `deploy/nginx.conf` a `/etc/nginx/sites-available/puntos-palermo`, cambiá el dominio, y:

```bash
sudo ln -s /etc/nginx/sites-available/puntos-palermo /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d puntos.tudominio.com
```

### 6. Firewall

```bash
sudo ufw allow OpenSSH              # primero SSH, para no quedarte afuera
sudo ufw allow 80,443/tcp
sudo ufw enable
```

### 7. Backup diario

```bash
sudo mkdir -p /var/backups/puntos-palermo
sudo chown puntos:puntos /var/backups/puntos-palermo
sudo chmod +x /opt/puntos-palermo/deploy/backup.sh
sudo crontab -u puntos -e
# agregá esta línea (todos los días a las 3:15):
# 15 3 * * * /opt/puntos-palermo/deploy/backup.sh
```

Guarda 30 días de copias en el mismo VPS. Conviene sacarlas también a otro lado (rclone, scp a otra máquina): si se pierde el VPS, se pierden con él.

### 8. Probar

Entrá a `https://puntos.tudominio.com/cartel`, imprimí el cartel y escanealo con el celular. En otra pestaña, `https://puntos.tudominio.com/caja`.

### Actualizar y ver errores

```bash
# después de subir los archivos nuevos
sudo chown -R puntos:puntos /opt/puntos-palermo
sudo systemctl restart puntos-palermo
journalctl -u puntos-palermo -f     # logs en vivo
```

## Cómo está hecho

```
app/main.py        páginas y API (cliente, caja, panel)
app/db.py          esquema SQLite, configuración y consultas
app/seguridad.py   PIN (scrypt), sesiones con cookie, límite de intentos
static/            HTML, CSS y JS de cada pantalla
manage.py          init, usuario, demo, backup
deploy/            systemd, Caddy, Nginx, backup
tests/             recorrido completo con pytest
```

- **Puntos:** cada alta, compra, canje y regalo es un movimiento. El saldo es la suma, así cualquier número se puede rastrear y nada se pisa.
- **Mostrador:** al escanear el QR (`/c?qr=1`) el cliente aparece en la caja durante 15 minutos o hasta que le cargan una compra.
- **Tiempo real:** la caja consulta cada 2,5 segundos y el celular cada 3. Para un local alcanza; si hiciera falta, se pasa a SSE.
- **Estados del cliente:** Nuevo (una visita), Recurrente, En riesgo (46 a 90 días sin comprar) y No volvió (más de 90). Se cambian en `db.segmento()`.
- **Sesiones:** cookie `httpOnly`. El cliente queda recordado un año y la caja 12 horas. En la base se guarda el hash del token, no el token.
- **Un solo proceso** (`--workers 1`): SQLite y el límite de intentos en memoria lo necesitan así. Sobra para un local.
- **Reglas** (pesos por punto, bienvenida, regalo) y **premios** se cambian desde el panel. Al cliente nunca se le muestra cuántos pesos vale un punto.

## Antes de usarlo con clientes reales

- **Identificación:** hoy alcanza con el número de teléfono. Alguien que sepa el número de otro podría ver sus puntos y pedir un canje (la caja igual ve el nombre antes de entregar). Para cerrarlo: un código por WhatsApp (la API de WhatsApp Business cobra por mensaje) o que la caja confirme el primer ingreso de cada cliente.
- **Premios y regla de puntos:** los que vienen son de ejemplo; los define el local.
- **Datos personales:** el texto de consentimiento y la política de privacidad conviene revisarlos con quien corresponda (Ley 25.326). El panel ya permite borrar a un cliente con todos sus datos.
- **Logo:** las páginas usan el nombre escrito en los colores de la marca. Si hay un SVG del logo, va en `static/` y se reemplaza el bloque `.logo` de cada página.
