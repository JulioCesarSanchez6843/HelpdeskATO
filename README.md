# Helpdesk Tollocan

Sistema web de tickets de soporte técnico desarrollado con Django 5 y PostgreSQL. Los usuarios reportan incidencias, el equipo de soporte las atiende y el sistema da seguimiento y envía avisos por correo. Está diseñado para ejecutarse en un servidor propio dentro de la red local.

## Características

- Gestión de tickets con estados (abierto, en proceso, en espera de materiales, por confirmar y cerrado), prioridades, comentarios, historial y archivos adjuntos.
- Cierre automático de tickets sin confirmar, con recordatorios previos, y avisos de SLA.
- Cola de correos con reintentos y encuestas de satisfacción.
- Catálogos administrables: sucursales (con logotipo y colores), áreas, categorías y puestos.
- Biblioteca de manuales con flujo de aprobación.
- Reportes con exportación y registro de actividad.
- Respaldos automáticos y manuales de la base de datos y de los archivos, con rotación diaria, semanal y mensual.
- Cuatro roles: Super administrador, Encargado, Becario y Usuario.

## Estructura

| Aplicación | Función |
|---|---|
| `apps/accounts` | Usuarios, roles, perfiles y preferencias |
| `apps/tickets` | Tickets, correos, SLA, cierre automático y respaldos |
| `apps/catalog` | Sucursales, áreas, categorías y puestos |
| `apps/manuales` | Manuales y su aprobación |
| `apps/dashboard` | Reportes y exportación |
| `apps/actividad` | Registro de actividad |
| `config` | Configuración de Django y arranque |

## Requisitos

- Python 3.12 o superior (en Windows marca "Add python.exe to PATH").
- PostgreSQL 14 o superior (anota la contraseña del usuario `postgres`).
- Git.
- Para HTTPS con certificado propio: [mkcert](https://github.com/FiloSottile/mkcert).

## Instalación

### 1. Descargar el proyecto

```bash
git clone https://github.com/JulioCesarSanchez6843/HelpdesATO.git
cd HelpdesATO
```

### 2. Entorno virtual y dependencias

El entorno virtual debe llamarse `venv`, porque los archivos `.bat` de arranque lo buscan con ese nombre.

Windows (PowerShell):

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements/base.txt
```

Si PowerShell bloquea la activación, ejecuta una vez: `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`

### 3. Crear la base de datos

El nombre debe coincidir con `DB_NAME` del `.env`. Se pedirá la contraseña del usuario `postgres`.

Windows (PowerShell), ajustando el número de versión a la que tengas instalada:

```powershell
& "C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -c "CREATE DATABASE helpdesk_db;"
```

Windows (símbolo del sistema):

```bat
"C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -c "CREATE DATABASE helpdesk_db;"
```

También se puede crear desde pgAdmin: clic derecho en Databases, Create, Database.

### 4. Configurar el archivo .env

Copia la plantilla (en Windows usa `copy`):

```bash
cp .env.example .env
```

Edita `.env` con tus datos. Estos son los valores mínimos para la primera ejecución:

```env
SECRET_KEY=pega-una-clave-larga-y-aleatoria
DEBUG=False
ALLOWED_HOSTS=localhost,127.0.0.1,IP_DEL_SERVIDOR
DB_NAME=helpdesk_db
DB_USER=postgres
DB_PASSWORD=la-contraseña-de-postgres
DB_HOST=localhost
DB_PORT=5432
ADMIN_CORREO=admin@tudominio.com
ADMIN_NOMBRE=Administrador
ADMIN_PASSWORD=una-contraseña-temporal
```

Para generar la `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

El administrador inicial se crea automáticamente al arrancar con los datos `ADMIN_*`, y se le pedirá cambiar la contraseña al entrar por primera vez.

Referencia de todas las variables:

| Variable | Descripción |
|---|---|
| `SECRET_KEY` | Clave secreta de Django |
| `DEBUG` | Debe ser `False` en el servidor |
| `ALLOWED_HOSTS` | Nombres e IPs permitidas, separados por coma |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | Conexión a PostgreSQL |
| `ADMIN_CORREO`, `ADMIN_NOMBRE`, `ADMIN_PASSWORD` | Administrador inicial |
| `SITE_URL` | Dirección base de los enlaces en los correos |
| `CSRF_TRUSTED_ORIGINS` | Orígenes completos permitidos, con esquema y puerto |
| `COOKIES_SEGURAS` | `True` solo si se usa HTTPS |
| `FORZAR_HTTPS` | `True` redirige todo a HTTPS |
| `HSTS_SEGUNDOS` | Tiempo que el navegador recordará usar solo HTTPS (si `FORZAR_HTTPS=True` el valor por defecto es 30 días) |
| `SESION_HORAS` | Duración de la sesión en horas (por defecto 12) |
| `LOG_DIR`, `LOG_NIVEL` | Carpeta de logs (por defecto `logs/`) y nivel de detalle (por defecto `INFO`) |
| `MEDIA_ROOT` | Carpeta de archivos subidos (por defecto `media/`) |
| `CLAVE_PASSWORDS` | Clave para cifrar contraseñas guardadas |
| `BACKUP_DIR`, `BACKUP_COPIA_DIR`, `PG_BIN` | Destino de respaldos, copia secundaria y carpeta `bin` de PostgreSQL |
| `BACKUP_ACTIVO`, `BACKUP_HORA` | Activa los respaldos automáticos y define la hora diaria |
| `BACKUP_DIARIOS`, `BACKUP_SEMANALES`, `BACKUP_MENSUALES` | Cuántos respaldos conservar de cada tipo |

`SITE_URL`, `CSRF_TRUSTED_ORIGINS`, `COOKIES_SEGURAS` y `FORZAR_HTTPS` los define automáticamente el archivo `.bat` según el modo de arranque y tienen prioridad sobre el `.env`, por lo que no necesitas configurarlos ahí.

#### Correos (opcional)

Sin configuración, los correos solo se imprimen en la consola del servidor. Para enviarlos, agrega al `.env` (con Gmail se necesita una contraseña de aplicación):

```env
EMAIL_HOST_USER=tu-cuenta@gmail.com
EMAIL_HOST_PASSWORD=tu-contraseña-de-aplicación
DEFAULT_FROM_EMAIL=Helpdesk Tollocan <tu-cuenta@gmail.com>
```

Para otro servidor SMTP, define también `EMAIL_HOST` y `EMAIL_PORT`. Prueba el envío con:

```bash
python manage.py probar_correo tucorreo@gmail.com
```

### 5. Iniciar el sistema

El proyecto incluye dos archivos en la raíz. Haz doble clic en el que necesites:

| Archivo | Modo | Puerto |
|---|---|---|
| `iniciar_https.bat` | HTTPS | 8100 |
| `iniciar_http.bat` | HTTP | 8000 |

Antes del primer uso, edita al inicio de cada archivo `HOST_IP` y `NOMBRE` con los datos de tu servidor. Cada archivo hace lo siguiente:

1. Define las variables del modo elegido (puerto, cookies seguras, redirección, `SITE_URL` y orígenes CSRF).
2. Ejecuta `migrate`, `createcachetable`, `collectstatic` y `crear_admin_inicial`. Este último no modifica un administrador que ya exista.
3. Abre en una ventana minimizada `ejecutar_tareas`, que envía la cola de correos, cierra tickets vencidos, avisa los SLA y ejecuta los respaldos automáticos. Por eso no se ejecutan por separado `enviar_correos` ni `cerrar_tickets_vencidos`.
4. Inicia el servidor con `python -m config.uvicorn_run`.

Para detener el sistema, cierra el servidor con Ctrl + C y cierra también la ventana "Helpdesk tareas". Si arrancas otra vez sin cerrarla, quedan dos procesos de tareas.

Para probar, usa `iniciar_http.bat` y abre `http://localhost:8000`. El modo HTTPS requiere el certificado descrito más abajo.

HTTP envía las contraseñas sin cifrar. Úsalo solo en pruebas o en una red de confianza.

## Primeros pasos

Entra como administrador y da de alta, en este orden: sucursales, catálogos (áreas, categorías y puestos) y usuarios.

## Acceso desde la red local

Abre los puertos en el firewall del servidor, una sola vez, desde un símbolo del sistema como administrador:

```bat
netsh advfirewall firewall add rule name="Helpdesk HTTPS" dir=in action=allow protocol=TCP localport=8100
netsh advfirewall firewall add rule name="Helpdesk HTTP" dir=in action=allow protocol=TCP localport=8000
```

Los usuarios entran por `https://IP_DEL_SERVIDOR:8100` o `http://IP_DEL_SERVIDOR:8000`. La IP debe estar en `ALLOWED_HOSTS`.

`config/uvicorn_run.py` lee las variables de entorno `MODO_SERVIDOR` (`http` o `https`), `PUERTO`, `SSL_KEY` y `SSL_CERT`.

## HTTPS sin advertencias en la red local

Los navegadores solo confían en certificados firmados por entidades públicas, y ninguna emite certificados para IPs privadas ni para nombres `.local`. La solución es crear una entidad certificadora propia con mkcert y hacer que cada equipo confíe en ella.

### 1. Generar el certificado (una vez, en el servidor)

```powershell
mkcert -install
mkdir C:\certificados
cd C:\certificados
mkcert -key-file helpdesk.key -cert-file helpdesk.crt helpdesk.tollocan.local IP_DEL_SERVIDOR 127.0.0.1 localhost
```

Incluye todas las direcciones con las que se entrará al sistema. Si falta alguna, el navegador mostrará la advertencia al usarla. Los archivos deben estar en las rutas que usa `config/uvicorn_run.py`, o define `SSL_KEY` y `SSL_CERT` en el `.bat`.

### 2. Publicar el certificado raíz

Ejecuta `mkcert -CAROOT` para ver la carpeta de la entidad certificadora. Copia **solo** `rootCA.pem` al proyecto y calcula su huella:

```bat
mkdir static\certs
copy "%LOCALAPPDATA%\mkcert\rootCA.pem" static\certs\rootCA.pem
certutil -hashfile static\certs\rootCA.pem SHA256
```

Reinicia el servidor con `iniciar_https.bat`; `collectstatic` publica el archivo en `/static/certs/rootCA.pem`.

### 3. Instalar en los equipos de los usuarios

Entrega `abrir_helpdesk.bat`. En cada equipo, el usuario lo copia a una carpeta local (por ejemplo `C:\Helpdesk\`) y crea un acceso directo en el escritorio con la opción **Ejecutar: Minimizada**.

Antes de repartirlo, edita en el archivo estas líneas:

```bat
set "HOST_IP=IP_DEL_SERVIDOR"
set "HUELLA=huella-sha256-del-paso-2"
```

Funcionamiento:

- **Primera ejecución:** descarga `rootCA.pem` del servidor, verifica que su huella coincida con `HUELLA` y lo instala en el perfil del usuario. Windows pide confirmar con **Sí**. No requiere permisos de administrador.
- **Siguientes ejecuciones:** abre directamente el sistema en el navegador predeterminado y cierra la terminal.

### Notas

- Chrome y Edge usan el almacén de Windows. Firefox usa el suyo: importa `rootCA.pem` en Configuración, Certificados, Autoridades.
- La primera ejecución requiere que el servidor esté encendido en modo HTTPS.
- Si regeneras la entidad certificadora, publica el nuevo `rootCA.pem`, actualiza `HUELLA` y reparte el `.bat` actualizado. Los equipos reinstalan el certificado automáticamente.
- Si aparece "el certificado descargado no coincide", revisa que la línea de la huella conserve el nombre de la variable: `set "HUELLA=..."`.

## Respaldos

Los respaldos automáticos los ejecuta `ejecutar_tareas` a la hora indicada en `BACKUP_HORA`. También se pueden lanzar a mano o desde la web. Define `BACKUP_DIR` y `PG_BIN` en el `.env` para que funcionen.

### Qué contiene un respaldo

Cada respaldo es un `.zip` llamado `helpdesk_AAAAMMDD_HHMMSS.zip` con:

- `base_de_datos.dump`: la base de datos completa.
- `media/`: manuales, fotos y adjuntos.
- `manifiesto.json`: fecha, origen y huella de verificación.
- `env_respaldo.txt`: copia del `.env`, solo si `BACKUP_INCLUIR_ENV=True`.

Se guardan en `BACKUP_DIR` (por defecto la carpeta `respaldos/` del proyecto), separados en las subcarpetas `diarios`, `semanales`, `mensuales` y `manuales`. Si defines `BACKUP_COPIA_DIR`, cada respaldo se copia también ahí.

### Crear un respaldo

Desde la web, entra como Super administrador y abre **Respaldos** en el menú. O desde la consola, con el entorno virtual activo:

```powershell
python manage.py respaldar
```

El respaldo se guarda en la subcarpeta `manuales`. Opciones disponibles:

| Opción | Función |
|---|---|
| `--destino RUTA` | Carpeta donde se guarda (por defecto `BACKUP_DIR`) |
| `--copia RUTA` | Carpeta de la copia secundaria (por defecto `BACKUP_COPIA_DIR`) |
| `--pg-bin RUTA` | Carpeta `bin` de PostgreSQL (por defecto `PG_BIN`) |
| `--diarios N`, `--semanales N`, `--mensuales N` | Cuántos respaldos conservar de cada tipo |
| `--incluir-env` | Agrega una copia del `.env` al respaldo |

### Restaurar un respaldo

Restaurar **reemplaza todos los datos** de la base indicada en `DB_NAME`. Los archivos de `media/` se mezclan con los existentes: se sobrescriben los que coinciden y no se borra ninguno. Antes de restaurar, crea un respaldo del estado actual.

#### Desde la web

1. Entra como Super administrador y abre **Respaldos**.
2. Si el respaldo viene de otro servidor, súbelo con el formulario de subida. El sistema verifica que el `.zip` no esté dañado ni alterado.
3. Elige el respaldo en la lista y pulsa restaurar.
4. Escribe `RESTAURAR` para confirmar.

Al terminar, el sistema aplica las migraciones pendientes y te lleva al inicio de sesión. Entra con un usuario que exista en el respaldo, porque las sesiones también se restauran. La restauración queda registrada en la actividad.

#### Desde la consola

1. Detén el servidor y cierra la ventana "Helpdesk tareas".
2. Con el entorno virtual activo, ejecuta:

```powershell
python manage.py restaurar "C:\ruta\al\helpdesk_20260101_020000.zip"
```

3. Escribe `SI` cuando lo pida.
4. Aplica las migraciones pendientes:

```powershell
python manage.py migrate
```

5. Inicia el sistema de nuevo con el `.bat` que uses.

Opciones disponibles:

| Opción | Función |
|---|---|
| `--solo-bd` | Restaura únicamente la base de datos |
| `--solo-media` | Restaura únicamente los archivos |
| `--si` | Omite la pregunta de confirmación |
| `--pg-bin RUTA` | Carpeta `bin` de PostgreSQL (por defecto `PG_BIN`) |

### Restaurar en un servidor nuevo

1. Sigue los pasos 1, 2 y 3 de la instalación: descargar el proyecto, crear el entorno virtual y crear la base de datos vacía.
2. Crea el `.env` con los mismos `DB_NAME`, `DB_USER` y `DB_PASSWORD` de ese servidor, y define `PG_BIN`.
3. Usa el mismo valor de `CLAVE_PASSWORDS` que el servidor anterior. Si estaba vacío, usa la misma `SECRET_KEY`. Con otra clave, las contraseñas guardadas cifradas no se pueden leer.
4. Copia el `.zip` al servidor y restáuralo desde la consola, como se explica arriba.
5. Ejecuta `python manage.py migrate` e inicia el sistema con el `.bat`.

### Problemas comunes

| Mensaje | Causa y solución |
|---|---|
| `No encuentro 'pg_dump'` o `'pg_restore'` | Define `PG_BIN` en el `.env` con la carpeta `bin` de PostgreSQL, por ejemplo `C:\Program Files\PostgreSQL\17\bin` |
| `Falló pg_restore` | Detén el servidor y la ventana "Helpdesk tareas" para liberar la base, y vuelve a intentar |
| `El zip está dañado` | Usa otro respaldo; el archivo se corrompió al copiarlo o descargarlo |
| `Ya hay una restauración en curso` | Espera a que termine la anterior; el bloqueo se libera solo después de una hora |
| Contraseñas guardadas vacías tras restaurar | `CLAVE_PASSWORDS` es distinta a la del servidor original |
## Autor

Hecho por Juls.