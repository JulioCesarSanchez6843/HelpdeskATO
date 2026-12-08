@echo off
cd /d "%~dp0"

set "HOST_IP=10.48.30.54"
set "NOMBRE=helpdesk.tollocan.local"
set "MODO_SERVIDOR=http"
set "PUERTO=8000"
set "COOKIES_SEGURAS=False"
set "FORZAR_HTTPS=False"
set "SITE_URL=http://%HOST_IP%:8000"
set "CSRF_TRUSTED_ORIGINS=http://%NOMBRE%:8000,http://%HOST_IP%:8000"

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

echo Servidor en HTTP en el puerto %PUERTO%
echo Abre en el navegador: http://localhost:%PUERTO% o http://%HOST_IP%:%PUERTO%
echo No uses 0.0.0.0, esa direccion no sirve en el navegador
python -m config.uvicorn_run
pause
exit /b 0

:error
echo Fallo la preparacion. Revisa el mensaje de arriba.
pause
exit /b 1