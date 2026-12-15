"""Conexion a la base de datos local de este proyecto. Lee las credenciales del .env de la raiz."""

import os
import time
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

ENV_PATH = Path(__file__).parent.parent.parent / ".env"
load_dotenv(dotenv_path=ENV_PATH)

# En la PRIMERA inicializacion de un volumen de Postgres vacio (ej. despues de
# `docker compose down -v`), el entrypoint oficial de la imagen hace initdb,
# levanta un servidor TEMPORAL para correr los scripts de setup, lo apaga, y
# recien ahi arranca el definitivo. `pg_isready` (el healthcheck de
# docker-compose.yml y el wait loop de scripts/build_all.sh) puede devolver
# éxito contra ese servidor temporal un instante antes de que se caiga, asi
# que el primer script que conecta de verdad (siempre database/init_db.py)
# puede toparse con "server closed the connection unexpectedly" aunque
# docker ya haya reportado el contenedor como sano.
#
# Se reintenta la conexion real con backoff en vez de confiar en que el
# healthcheck externo cubra esta ventana. Esto protege a CUALQUIER script que
# use get_engine()/get_session() como primer punto de contacto con la base,
# no solo a build_all.sh -- que es lo que hace falta para que el build sea
# reproducible de punta a punta sin pasos manuales.
CONEXION_REINTENTOS = 15
CONEXION_ESPERA_S = 2.0

# Se verifica una sola vez por proceso: get_session()/get_engine() se llaman
# muchas veces a lo largo de un mismo script (cada uno crea su propio Engine),
# y no tiene sentido repetir el retry-loop en cada llamada si la primera ya
# confirmo que el servidor esta arriba.
_conexion_verificada = False


def get_database_url() -> str:
    user = os.getenv("POSTGRES_USER", "postgres")
    password = os.getenv("POSTGRES_PASSWORD")
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5435")
    db = os.getenv("POSTGRES_DB", "overture_mdp")

    if not password:
        raise ValueError(
            f"Falta POSTGRES_PASSWORD. Copiar .env.example a .env y completarlo.\n"
            f"Buscado en: {ENV_PATH}"
        )

    return f"postgresql://{user}:{password}@{host}:{port}/{db}"


def _esperar_conexion(engine) -> None:
    """Reintenta una conexion real hasta que el servidor definitivo responda.

    Ver comentario de cabecera del modulo: la primera conexion de un volumen
    recien inicializado puede caer contra el servidor temporal de Postgres.
    No falla de una: reintenta con backoff antes de dar el error real.
    """
    global _conexion_verificada
    if _conexion_verificada:
        return

    ultimo_error = None
    for intento in range(1, CONEXION_REINTENTOS + 1):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            _conexion_verificada = True
            return
        except OperationalError as e:
            ultimo_error = e
            if intento < CONEXION_REINTENTOS:
                time.sleep(CONEXION_ESPERA_S)

    raise ConnectionError(
        f"No se pudo conectar a Postgres despues de {CONEXION_REINTENTOS} intentos "
        f"({CONEXION_REINTENTOS * CONEXION_ESPERA_S:.0f}s). Verificar que "
        f"'docker compose up -d' haya corrido y que .env tenga las credenciales "
        f"correctas.\nUltimo error: {ultimo_error}"
    ) from ultimo_error


def get_engine():
    echo = os.getenv("SQL_ECHO", "false").strip().lower() == "true"
    engine = create_engine(get_database_url(), echo=echo, pool_pre_ping=True)
    _esperar_conexion(engine)
    return engine


def get_session():
    return sessionmaker(bind=get_engine())()
