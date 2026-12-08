@echo off
cd /d "%~dp0"

set "HOST_IP=10.48.30.54"
set "NOMBRE=helpdesk.tollocan.local"
set "MODO_SERVIDOR=https"
set "PUERTO=8100"
set "COOKIES_SEGURAS=True"
set "FORZAR_HTTPS=True"
set "SITE_URL=https://%HOST_IP%:8100"
set "CSRF_TRUSTED_ORIGINS=https://%NOMBRE%:8100,https://%HOST_IP%:8100"

call venv\Scripts\activate.bat

python manage.py migrate --noinput
if errorlevel 1 goto error
python manage.py createcachetable
if errorlevel 1 goto error
python manage.py collectstatic --noinput
if errorlevel 1 goto error
python manage.py crear_admin_inicial
if errorlevel 1 goto error

start "Helpdesk tareas" /min cmd /k python manage.py ejecutar_tareas

echo Servidor en HTTPS en el puerto %PUERTO%
echo Abre en el navegador: https://localhost:%PUERTO% o https://%HOST_IP%:%PUERTO%
echo No uses 0.0.0.0, esa direccion no sirve en el navegador
python -m config.uvicorn_run
pause
exit /b 0

:error
echo Fallo la preparacion. Revisa el mensaje de arriba.
pause
exit /b 1