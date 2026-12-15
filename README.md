# Helpdesk Tollocan

Sistema web de tickets de soporte técnico desarrollado con Django 5 y PostgreSQL. Los usuarios reportan incidencias, el equipo de soporte las atiende y el sistema da seguimiento y envía avisos por correo. Está diseñado para ejecutarse en un servidor propio dentro de la red local.

## Características

- Gestión de tickets con estados (abierto, en proceso, en espera de materiales, por confirmar y cerrado), prioridades, comentarios, historial y archivos adjuntos.
- Cierre automático de tickets sin confirmar, con recordatorios previos, y avisos de SLA.
- Cola de correos con reintentos y encuestas de satisfacción.
- Catálogos administrables: sucursales (con logotipo y colores), áreas, categorías y puestos.
- Biblioteca de manuales con flujo de aprobación.
- Reportes con exportación y registro de actividad.
- Respaldos automáticos y manuales de la base de datos y de los archivos, con copia verificada a un disco externo y un panel de control para super administradores.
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
| `BACKUP_DIR`, `PG_BIN` | Carpeta de respaldos del servidor y carpeta `bin` de PostgreSQL |
| `BACKUP_COPIA_DIR` | Opcional. Ruta fija del disco externo; si se define, no se usa el marcador del disco |
| `BACKUP_ACTIVO`, `BACKUP_HORA`, `BACKUP_DIAS_SERVIDOR` | Valores iniciales de la automatización (activado, hora y días en el servidor). Después se cambian desde el panel Respaldos |
| `BACKUP_INCLUIR_ENV` | `True` agrega una copia del `.env` a cada respaldo (por defecto `False`) |
| `BACKUP_TOKEN` | Token secreto de la API de respaldos. Vacío = API desactivada (ver [API de respaldos](#api-de-respaldos)) |
| `BACKUP_MAX_SUBIDA_MB` | Tamaño máximo de un respaldo subido desde la web, en MB (por defecto 10240) |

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
3. Abre en una ventana minimizada `ejecutar_tareas`, que envía la cola de correos, cierra tickets vencidos, avisa los SLA, ejecuta los respaldos automáticos y los pasa al disco externo. Por eso no se ejecutan por separado `enviar_correos` ni `cerrar_tickets_vencidos`.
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

> **Servidor nuevo:** el certificado y la entidad certificadora **no viajan con el proyecto ni con los respaldos**. Cada servidor genera los suyos, y los equipos de los usuarios deben volver a instalar el certificado raíz del servidor nuevo. Sigue los pasos 1 a 5 en orden.

### 1. Instalar mkcert (una vez, en el servidor)

Abre PowerShell **como administrador** e instala mkcert:

```powershell
winget install FiloSottile.mkcert
```

Si no tienes `winget`, descarga `mkcert-vX.X.X-windows-amd64.exe` desde [github.com/FiloSottile/mkcert/releases](https://github.com/FiloSottile/mkcert/releases), renómbralo a `mkcert.exe` y colócalo en una carpeta del `PATH`. Cierra y vuelve a abrir PowerShell para que lo reconozca.

### 2. Generar el certificado (una vez, en el servidor)

En la misma PowerShell de administrador:

```powershell
mkcert -install
mkdir C:\certificados
cd C:\certificados
mkcert -key-file helpdesk.key -cert-file helpdesk.crt helpdesk.tollocan.local IP_DEL_SERVIDOR 127.0.0.1 localhost
```

- `mkcert -install` crea la entidad certificadora propia del servidor y la instala en su almacén de Windows. Debe responder `The local CA is now installed in the system trust store`.
- Incluye **todos** los nombres e IPs con los que se entrará al sistema. Si falta alguno, el navegador mostrará la advertencia al usarlo.
- Al terminar, mkcert indica la fecha de vencimiento del certificado (unos 27 meses). Antes de esa fecha, repite el comando `mkcert -key-file ...` para generar uno nuevo con los mismos nombres y reinicia el servidor. No hace falta repartir nada a los equipos, porque la entidad certificadora no cambia.

### 3. Indicar dónde están los archivos del certificado

Por defecto, `config/uvicorn_run.py` busca el certificado en la ruta del servidor original (`C:\Users\systems-becario\Desktop\certificados\`). **En un servidor nuevo esa ruta no existe y el modo HTTPS no arranca.**

Para evitarlo, agrega estas dos líneas en `iniciar_https.bat`, junto a las demás variables `set` del inicio:

```bat
set "SSL_KEY=C:\certificados\helpdesk.key"
set "SSL_CERT=C:\certificados\helpdesk.crt"
```

Deja los archivos `.key` y `.crt` solo en el servidor y no los subas a Git. La llave `helpdesk.key` es privada.

### 4. Publicar el certificado raíz

Ejecuta `mkcert -CAROOT` para ver la carpeta de la entidad certificadora. Copia **solo** `rootCA.pem` al proyecto y calcula su huella:

```bat
mkdir static\certs
copy "%LOCALAPPDATA%\mkcert\rootCA.pem" static\certs\rootCA.pem
certutil -hashfile static\certs\rootCA.pem SHA256
```

Nunca copies ni compartas `rootCA-key.pem`, que está en la misma carpeta: con ese archivo cualquiera podría emitir certificados que tus equipos aceptarían.

El proyecto puede traer un `static/certs/rootCA.pem` del servidor anterior. **Reemplázalo** por el del servidor nuevo; si no, los equipos instalarían la entidad equivocada y el navegador seguiría mostrando advertencias.

Reinicia el servidor con `iniciar_https.bat`; `collectstatic` publica el archivo en `/static/certs/rootCA.pem`.

### 5. Instalar en los equipos de los usuarios

Entrega `abrir_helpdesk.bat`. En cada equipo, el usuario lo copia a una carpeta local (por ejemplo `C:\Helpdesk\`) y crea un acceso directo en el escritorio con la opción **Ejecutar: Minimizada**.

Antes de repartirlo, edita en el archivo estas líneas:

```bat
set "HOST_IP=IP_DEL_SERVIDOR"
set "HUELLA=huella-sha256-del-paso-4"
```

Funcionamiento:

- **Primera ejecución:** descarga `rootCA.pem` del servidor, verifica que su huella coincida con `HUELLA` y lo instala en el perfil del usuario. Windows pide confirmar con **Sí**. No requiere permisos de administrador.
- **Siguientes ejecuciones:** abre directamente el sistema en el navegador predeterminado y cierra la terminal.

### Nombre del servidor (`helpdesk.tollocan.local`)

Un nombre como `helpdesk.tollocan.local` solo funciona si tu red lo resuelve. Hay dos opciones:

- Crea un registro DNS en tu red que apunte el nombre a la IP del servidor.
- O entra siempre por la IP (`https://IP_DEL_SERVIDOR:8100`), que ya está incluida en el certificado.

Si usas un nombre distinto, cámbialo en el comando `mkcert` del paso 2, en `NOMBRE` dentro de los `.bat`, y agrégalo a `ALLOWED_HOSTS` en el `.env`.

### Lista de verificación para un servidor nuevo

| Qué | Dónde | Si se omite |
|---|---|---|
| `mkcert -install` y certificado generado | Servidor | No existen `helpdesk.key` y `helpdesk.crt` |
| `SSL_KEY` y `SSL_CERT` apuntando a los archivos | `iniciar_https.bat` | El servidor falla al iniciar en HTTPS |
| `HOST_IP` y `NOMBRE` | `iniciar_https.bat` e `iniciar_http.bat` | Enlaces de correo y CSRF apuntan a la IP vieja |
| IP y nombre en `ALLOWED_HOSTS` | `.env` | Django responde error 400 |
| `rootCA.pem` del servidor nuevo | `static/certs/` | Los equipos instalan la entidad equivocada |
| `HOST_IP` y `HUELLA` nuevas | `abrir_helpdesk.bat` | El equipo reporta que el certificado no coincide |
| Puertos 8100 y 8000 abiertos | Firewall del servidor | Los equipos no pueden conectarse |
| Registro DNS o uso de la IP | Red | El nombre `.local` no se resuelve |

### Notas

- Chrome y Edge usan el almacén de Windows. Firefox usa el suyo: importa `rootCA.pem` en Configuración, Certificados, Autoridades.
- La primera ejecución de `abrir_helpdesk.bat` requiere que el servidor esté encendido en modo HTTPS.
- Si regeneras la entidad certificadora (por ejemplo, al reinstalar el servidor), publica el nuevo `rootCA.pem`, actualiza `HUELLA` y reparte el `.bat` actualizado. Los equipos reinstalan el certificado automáticamente.
- Si aparece "el certificado descargado no coincide", revisa que la línea de la huella conserve el nombre de la variable: `set "HUELLA=..."`.
- Si el navegador sigue mostrando advertencia en un equipo ya configurado, comprueba que la dirección que escribe el usuario esté en el certificado (paso 2).

## Respaldos

Los respaldos se crean solos todos los días. Todo se controla desde **Respaldos** en el menú (solo Super administrador). Define `BACKUP_DIR` y `PG_BIN` en el `.env` para que funcionen.

### Cómo funcionan

Hay dos lugares donde se guardan:

| Lugar | Qué guarda | Cuánto dura |
|---|---|---|
| **Servidor** (`BACKUP_DIR`) | Los respaldos recientes, en las subcarpetas `diarios`, `semanales`, `mensuales` y `manuales` | Se borra lo que pase el plazo del panel (90 días por defecto) y ya esté verificado en el disco |
| **Disco externo** | Una copia de todos los respaldos | Permanente: nunca se borra nada |

El proceso es este:

1. `ejecutar_tareas` crea el respaldo del día a la hora configurada (02:00 por defecto). Si falla, espera una hora antes de reintentar y avisa por correo a los Super administradores (máximo un correo al día).
2. Cuando conectas el disco al servidor, el sistema lo detecta solo. Una vez al día copia lo que falte y comprueba cada copia con SHA-256.
3. Solo después de comprobar la copia, borra del servidor lo que ya pasó el plazo. Siempre conserva el respaldo más reciente, y sin disco no borra nada.
4. Si el disco lleva más de 7 días sin conectarse y hay respaldos pendientes, avisa por correo (máximo uno al día).

### Panel de Respaldos

La tarjeta **Automatización** permite cambiar, sin tocar el `.env`:

| Ajuste | Función |
|---|---|
| Crear el respaldo automático cada día | Activa o desactiva los respaldos automáticos |
| Hora del respaldo diario | Hora a partir de la cual se crea el respaldo del día |
| Días que se conservan en el servidor | Plazo antes de borrar del servidor lo que ya está en el disco (mínimo 7) |
| Pasar los respaldos al disco permanente | Activa o desactiva la copia al disco |

Junto a los ajustes se ven el último respaldo, el último pase al disco, cuántos respaldos faltan por pasar y el último error. Los valores del `.env` (`BACKUP_ACTIVO`, `BACKUP_HORA`, `BACKUP_DIAS_SERVIDOR`) solo se usan la primera vez.

### Disco externo

#### Prepararlo (una sola vez)

El sistema reconoce el disco por un archivo marcador (`.helpdesk_respaldos`) que guarda un identificador único, así que no importa qué letra le asigne Windows. Al prepararlo se crea la carpeta `respaldos/` y se **registra** su identificador: desde entonces solo se acepta ese disco. Si no hay ninguno registrado, se acepta cualquier disco con marcador, por eso conviene registrarlo.

Con el disco conectado, hay dos formas:

- **Desde la web:** en **Respaldos**, en la tarjeta **Disco permanente**, elige la unidad y pulsa **Preparar disco**. Solo funciona con el usuario maestro (superusuario) y abriendo el sistema desde el propio servidor. No muestra la unidad del sistema ni las unidades de red. Queda registrado en Actividad.
- **Desde la consola:**

```powershell
python manage.py preparar_disco E
```

Si el disco ya tiene marcador, solo se registra. Para reemplazar el marcador por uno nuevo, agrega `--sobrescribir`.

#### Qué muestra la tarjeta "Disco permanente"

Todos los Super administradores ven si el disco está conectado, su unidad y nombre, el identificador (y si es el registrado), el espacio total, ocupado y libre, cuántos respaldos tiene, desde qué fecha tiene respaldos y cuál es el último.

#### Pasar al disco a mano

```powershell
python manage.py pasar_a_disco
```

Fuerza el pase aunque ya se haya hecho hoy. El disco debe estar conectado.

### Descargar varios respaldos

La lista muestra cada archivo una sola vez, con sus etiquetas de tipo. Marca los que quieras (o la casilla de arriba para todos los que se ven) y pulsa **Descargar seleccionados**. Se descargan uno tras otro; la primera vez el navegador puede pedir permiso para descargar varios archivos.

La lista solo incluye los respaldos que siguen en el servidor, no los que ya quedaron solo en el disco.

### Qué contiene un respaldo

Cada respaldo es un `.zip` llamado `helpdesk_AAAAMMDD_HHMMSS.zip` con:

- `base_de_datos.dump`: la base de datos completa.
- `media/`: manuales, fotos y adjuntos.
- `manifiesto.json`: fecha, origen y huella de verificación.
- `env_respaldo.txt`: copia del `.env`, solo si `BACKUP_INCLUIR_ENV=True`.

Se guardan en `BACKUP_DIR` (por defecto la carpeta `respaldos/` del proyecto), separados en las subcarpetas `diarios`, `semanales`, `mensuales` y `manuales`. El mismo archivo puede estar en varias subcarpetas, porque el primer respaldo del mes cuenta también como semanal y diario.

### Crear un respaldo

Desde la web, entra como Super administrador y abre **Respaldos** en el menú. O desde la consola, con el entorno virtual activo:

```powershell
python manage.py respaldar
```

El respaldo se guarda en la subcarpeta `manuales`. Opciones disponibles:

| Opción | Función |
|---|---|
| `--destino RUTA` | Carpeta donde se guarda (por defecto `BACKUP_DIR`) |
| `--pg-bin RUTA` | Carpeta `bin` de PostgreSQL (por defecto `PG_BIN`) |
| `--incluir-env` | Agrega una copia del `.env` al respaldo |

### Restaurar un respaldo

Restaurar **reemplaza todos los datos** de la base indicada en `DB_NAME`. Los archivos de `media/` se mezclan con los existentes: se sobrescriben los que coinciden y no se borra ninguno. Antes de restaurar, crea un respaldo del estado actual.

#### Desde la web

1. Entra como Super administrador y abre **Respaldos**.
2. Si el respaldo viene de otro servidor, súbelo con el formulario de subida. El sistema verifica que el `.zip` no esté dañado ni alterado.
3. Elige el respaldo en la lista y pulsa restaurar.
4. Escribe `RESTAURAR` para confirmar.

Al terminar, el sistema aplica las migraciones pendientes y te lleva al inicio de sesión. Se conserva el estado del disco y de los respaldos (disco registrado, fechas del último respaldo y del último pase, errores), pero los ajustes de Automatización (hora, días en el servidor e interruptores) vuelven a los del respaldo, así que revísalos. Entra con un usuario que exista en el respaldo, porque las sesiones también se restauran. La restauración queda registrada en la actividad.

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

### API de respaldos

Permite que otro equipo (por ejemplo un NAS o un segundo servidor) consulte y descargue los respaldos sin iniciar sesión en la web. Sirve para sacar copias fuera del servidor de forma automática. Solo lee: no crea, restaura ni borra respaldos.

#### Activarla

1. Genera un token largo y aleatorio:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

2. Pégalo en el `.env` y reinicia el sistema:

```
BACKUP_TOKEN=el-token-generado
```

Si `BACKUP_TOKEN` está vacío, la API queda desactivada. Si el token es incorrecto o falta, la respuesta es `404`, para no revelar que la API existe.

#### Endpoints

| Método y ruta | Respuesta |
|---|---|
| `GET /tickets/respaldos/api/` | JSON con la lista: `nombre`, `tipo` (`diarios`, `semanales`, `mensuales` o `manuales`), `bytes` y `fecha` |
| `GET /tickets/respaldos/api/<nombre>/` | Descarga el `.zip` indicado |

El token se envía en la cabecera `Authorization: Bearer <token>`:

```powershell
# Listar
curl.exe -H "Authorization: Bearer TU_TOKEN" https://IP_DEL_SERVIDOR:8100/tickets/respaldos/api/

# Descargar uno
curl.exe -H "Authorization: Bearer TU_TOKEN" -o respaldo.zip https://IP_DEL_SERVIDOR:8100/tickets/respaldos/api/helpdesk_20261208_020000.zip
```

Si el equipo que descarga no ha instalado el certificado raíz (ver [HTTPS](#https-sin-advertencias-en-la-red-local)), agrega `--cacert ruta\rootCA.pem` al comando.

#### Seguridad

- El token da acceso a **toda la base de datos y los archivos** del sistema, porque eso contienen los respaldos. Guárdalo como una contraseña.
- Úsalo solo por HTTPS. En HTTP viaja sin cifrar.
- No lo subas a Git ni lo compartas. Si se filtra, genera uno nuevo en el `.env` y reinicia el sistema.
- La API no limita intentos fallidos, así que usa un token largo.

### Problemas comunes

| Mensaje | Causa y solución |
|---|---|
| `No encuentro 'pg_dump'` o `'pg_restore'` | Define `PG_BIN` en el `.env` con la carpeta `bin` de PostgreSQL, por ejemplo `C:\Program Files\PostgreSQL\17\bin` |
| `Falló pg_restore` | Detén el servidor y la ventana "Helpdesk tareas" para liberar la base, y vuelve a intentar |
| `El zip está dañado` | Usa otro respaldo; el archivo se corrompió al copiarlo o descargarlo |
| `Ya hay una restauración en curso` | Espera a que termine la anterior; el bloqueo se libera solo después de una hora |
| El servidor no inicia en HTTPS y menciona `helpdesk.key` o `helpdesk.crt` | La ruta del certificado no existe en este servidor. Define `SSL_KEY` y `SSL_CERT` en `iniciar_https.bat` |
| Contraseñas guardadas vacías tras restaurar | `CLAVE_PASSWORDS` es distinta a la del servidor original |
| El panel dice que el disco está desconectado, pero sí está puesto | No tiene marcador o es distinto al registrado. Con el usuario maestro, desde el servidor, usa **Preparar disco** en la tarjeta del disco (o `preparar_disco`) |
| Error 403 al preparar el disco | Solo se puede con el usuario maestro y abriendo el sistema desde el propio servidor |
| `Pase al disco incompleto` en el último error | El disco dejó de responder o una copia no coincidió. Revisa el disco, vuelve a conectarlo y ejecuta `python manage.py pasar_a_disco` |
| Un respaldo viejo no aparece en la lista | Ya se borró del servidor y solo está en el disco. Copia el `.zip` del disco y súbelo con el formulario de subida para restaurarlo |

## Autor

Hecho por Juls.