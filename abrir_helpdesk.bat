    @echo off
    set "HOST_IP=10.48.30.54"
    set "URL=https://%HOST_IP%:8100"
    set "HUELLA=7bb0a7e9318ef62b60a79f8295dd70a0e3df3ac7d495b85892256563949315bb"
    set "CARPETA=%LOCALAPPDATA%\HelpdeskATO"
    set "MARCA=%CARPETA%\certificado_%HUELLA%.txt"
    set "TEMPORAL=%TEMP%\helpdesk_rootCA.pem"

    if exist "%MARCA%" goto abrir

    curl.exe -k -s -f -o "%TEMPORAL%" "%URL%/static/certs/rootCA.pem"
    if errorlevel 1 (
        echo No se pudo descargar el certificado. Verifica que el servidor este encendido y que estes en la red.
        pause
        exit /b 1
    )

    set "HASH="
    for /f "skip=1 delims=" %%H in ('certutil -hashfile "%TEMPORAL%" SHA256') do if not defined HASH set "HASH=%%H"
    if not defined HASH (
        echo No se pudo verificar el certificado descargado.
        pause
        exit /b 1
    )
    set "HASH=%HASH: =%"

    if /i not "%HASH%"=="%HUELLA%" (
        echo El certificado descargado no coincide con el esperado. No se instalo.
        del "%TEMPORAL%" >nul 2>&1
        pause
        exit /b 1
    )

    certutil -user -addstore -f "ROOT" "%TEMPORAL%" >nul
    if errorlevel 1 (
        echo No se pudo instalar el certificado. Abre este archivo otra vez y presiona Si en el aviso de Windows.
        del "%TEMPORAL%" >nul 2>&1
        pause
        exit /b 1
    )

    del "%TEMPORAL%" >nul 2>&1
    if not exist "%CARPETA%" mkdir "%CARPETA%"
    echo instalado> "%MARCA%"

    :abrir
    start "" "%URL%"
    exit