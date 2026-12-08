import logging
import os

import uvicorn


class FiltroResetWindows(logging.Filter):
    def filter(self, record):
        if record.exc_info:
            excepcion = record.exc_info[1]
            if isinstance(excepcion, ConnectionResetError):
                return False
        return True


logging.getLogger("asyncio").addFilter(FiltroResetWindows())


if __name__ == "__main__":
    modo = os.environ.get("MODO_SERVIDOR", "https").strip().lower()
    puerto = int(os.environ.get("PUERTO", "8100" if modo == "https" else "8000"))
    opciones = {"host": "0.0.0.0", "port": puerto}
    if modo == "https":
        opciones["ssl_keyfile"] = os.environ.get(
            "SSL_KEY", r"C:\Users\systems-becario\Desktop\certificados\helpdesk.key"
        )
        opciones["ssl_certfile"] = os.environ.get(
            "SSL_CERT", r"C:\Users\systems-becario\Desktop\certificados\helpdesk.crt"
        )
    uvicorn.run("config.asgi:application", **opciones)