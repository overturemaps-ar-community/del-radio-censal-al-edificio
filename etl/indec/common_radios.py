"""Motor compartido de los ETL de indicadores del Censo 2022 por radio censal.

Los cinco loaders de indicadores (hogares, personas, transporte,
estratificacion, entorno urbano) hacen exactamente lo mismo salvo por el
shapefile de entrada, la tabla destino y el mapeo de campos. Toda la mecanica
comun vive aca, y cada loader queda reducido a esas tres cosas.

Decisiones de diseno, y por que:

1. **Filtro al departamento antes de tocar la base.** Los shapefiles de
   indicadores de INDEC son NACIONALES (~52.000 radios de todo el pais).
   Este proyecto solo carga General Pueyrredon (`area.actual().departamento_codigo`),
   asi que filtrar primero por el prefijo del REDCODE evita recorrer ~51.000
   filas para tirarlas, y evita imprimir un "radio no encontrado" por cada una.

   El REDCODE de INDEC es `PPDDDFFRR`: 2 digitos de provincia + 3 de
   departamento + 2 de fraccion + 2 de radio. Sus primeros 5 caracteres son
   exactamente `area.actual().departamento_codigo` ("06357").

2. **Se lee sin geometria** (`ignore_geometry=True`). Estos shapefiles solo
   aportan atributos: la geometria del radio ya la cargo
   `load_censo2022_radios.py` en `geo.geo_entity.geom`, y ninguno de los
   loaders de indicadores la usa. Saltear el parseo de geometria acelera
   bastante la lectura (el shapefile de personas pesa ~73 MB).

3. **Upsert en vez de skip.** Si ya existe la fila (radio, ano) se
   actualizan sus valores. Sobre una base vacia el resultado es identico al de skip; sobre una
   base ya cargada, ademas permite re-correr el ETL para refrescar datos sin
   tener que borrar nada a mano.

Ademas: vinculo REDCODE -> geo_entity, trazabilidad en sys.trace, commits por
lotes e idempotencia.
"""

import geopandas as gpd

import area
import config
from database.connection.database import get_session
from database.models.geo import GeoEntity, GeoEntityType
from etl.commons import create_trace_entry, safe_float

# Ano de los cinco datasets de indicadores. Fijo: son todos del Censo 2022.
ANIO_CENSO = 2022

# Longitud del REDCODE de INDEC (PPDDDFFRR). Se usa para rellenar con ceros a
# la izquierda los codigos que algun driver haya leido como numero y les haya
# comido el "0" inicial de la provincia (Buenos Aires es "06").
REDCODE_LEN = 9

# Commit periodico para acotar el tamano de la transaccion y del WAL, igual que
# en el resto de los ETL del proyecto.
COMMIT_BATCH_SIZE = 2000

# Nombres posibles de la columna de REDCODE. EntornoUrbano_2022 trae el campo
# duplicado por un join previo de INDEC y en algunas filas el bueno es el
# segundo.
CAMPOS_REDCODE = ("REDCODE", "REDCODE_1")


def entero(valor):
    """Convierte a int redondeando; devuelve None si el valor es invalido o NaN.

    Variante de etl.commons.safe_int pensada para estos shapefiles: los DBF de
    INDEC guardan los conteos como double, asi que un 32 puede llegar como
    31.999999999999996. `safe_int` trunca (-> 31); esta redondea (-> 32). Se
    aplica a los cinco datasets de indicadores por consistencia.
    """
    try:
        if valor is None or valor == "":
            return None
        if isinstance(valor, float):
            if valor != valor:  # NaN
                return None
            return int(round(valor))
        return int(valor)
    except (ValueError, TypeError):
        return None


def decimal(valor):
    """Convierte a float; devuelve None si el valor es invalido o NaN.

    Alias de etl.commons.safe_float, re-exportado aca para que los loaders de
    indicadores importen sus dos conversores del mismo modulo.
    """
    return safe_float(valor)


def normalizar_redcode(valor) -> str:
    """Normaliza un REDCODE a string de 9 digitos con ceros a la izquierda.

    Se aplica de los dos lados del vinculo (shapefile y `geo.geo_entity.code`)
    para que el match no dependa de como cada driver haya tipado la columna:
    contempla que el REDCODE llegue como texto, como entero, o como float (en
    cuyo caso str() le agregaria un ".0" que hay que sacar antes de comparar).
    """
    if valor is None:
        return ""
    if isinstance(valor, float):
        if valor != valor:  # NaN
            return ""
        valor = int(valor)
    texto = str(valor).strip()
    if not texto or texto.lower() == "nan":
        return ""
    if texto.endswith(".0"):
        texto = texto[:-2]
    return texto.zfill(REDCODE_LEN)


def leer_indicadores_del_departamento(ruta_relativa: str):
    """Lee un shapefile de indicadores de INDEC y lo acota al departamento configurado.

    Devuelve un DataFrame (sin geometria) con una columna extra `_redcode` ya
    normalizada. Lanza si el archivo no esta o si el filtro no deja ninguna
    fila (eso significaria que el shapefile no tiene el formato esperado, y es
    mejor fallar fuerte que cargar una tabla vacia en silencio).
    """
    shapefile = config.indec_path(ruta_relativa)
    if not shapefile.exists():
        raise FileNotFoundError(
            f"No se encuentra {shapefile}\n"
            f"Correr primero: bash scripts/descargar_datos.sh"
        )

    print(f"  Leyendo {shapefile.name}...")
    try:
        df = gpd.read_file(shapefile, ignore_geometry=True)
    except TypeError:
        # Driver viejo que no acepta ignore_geometry: se lee completo y se
        # descarta la geometria a mano.
        df = gpd.read_file(shapefile).drop(columns=["geometry"], errors="ignore")

    columnas_redcode = [c for c in CAMPOS_REDCODE if c in df.columns]
    if not columnas_redcode:
        raise ValueError(
            f"{shapefile.name} no tiene ninguna columna de REDCODE "
            f"{CAMPOS_REDCODE}. Columnas disponibles: {list(df.columns)}"
        )

    codigos = df[columnas_redcode[0]].map(normalizar_redcode)
    for columna in columnas_redcode[1:]:
        alternativos = df[columna].map(normalizar_redcode)
        codigos = codigos.where(codigos != "", alternativos)

    df = df.assign(_redcode=codigos)
    total_nacional = len(df)

    df = df[df["_redcode"].str.startswith(area.actual().departamento_codigo)]
    if df.empty:
        raise ValueError(
            f"{shapefile.name}: ninguna fila con REDCODE que empiece en "
            f"{area.actual().departamento_codigo} ({area.actual().departamento_nombre}) sobre "
            f"{total_nacional} filas. Revisar area.actual().departamento_codigo o el "
            f"formato del REDCODE en el shapefile."
        )

    print(f"    {total_nacional:,} filas en el shapefile -> "
          f"{len(df):,} de {area.actual().departamento_nombre}.")
    return df


def mapa_radio_id_por_codigo(session) -> dict:
    """Devuelve {redcode normalizado: geo_entity.id} de todos los radios censales cargados."""
    type_radio = session.query(GeoEntityType).filter_by(name="RADIO_CENSAL").one()
    filas = (
        session.query(GeoEntity.code, GeoEntity.id)
        .filter_by(type_id=type_radio.id)
        .all()
    )
    if not filas:
        raise ValueError(
            "No hay radios censales en la base. Correr primero: "
            "python etl/indec/load_censo2022_radios.py"
        )
    return {normalizar_redcode(code): entity_id for code, entity_id in filas if code}


def cargar_indicadores_por_radio(
    *,
    shapefile_relativo: str,
    modelo,
    mapear_fila,
    source_system: str,
    created_by: str,
    etiqueta: str,
):
    """Carga un shapefile de indicadores del Censo 2022 en su tabla de `demo`.

    Args:
        shapefile_relativo: ruta dentro de data/raw_indec/ (ej.
            "IndicadoresHogares_2022/IndicadoresHogares_2022.shp").
        modelo: clase del modelo destino (database.models.demo).
        mapear_fila: callable(fila) -> dict con los campos propios del dataset.
            No incluye radio_geo_entity_id / year / trace_id: los pone esta
            funcion.
        source_system: valor para sys.trace.source_system.
        created_by: script que origina el dato, para sys.trace.
        etiqueta: nombre legible del dataset, para el resumen final.
    """
    df = leer_indicadores_del_departamento(shapefile_relativo)

    session = get_session()
    try:
        radio_id_por_codigo = mapa_radio_id_por_codigo(session)

        trace = create_trace_entry(session, source_system=source_system, created_by=created_by)
        # Se guarda el id en una variable: despues del primer commit por lote,
        # el objeto trace queda expirado y leer trace.id dispararia un SELECT
        # por fila.
        trace_id = trace.id

        existentes = {
            (registro.radio_geo_entity_id, registro.year): registro
            for registro in session.query(modelo).filter_by(year=ANIO_CENSO).all()
        }

        insertados = actualizados = sin_radio = 0

        for n, (_, fila) in enumerate(df.iterrows(), start=1):
            radio_id = radio_id_por_codigo.get(fila["_redcode"])
            if radio_id is None:
                sin_radio += 1
                continue

            payload = {
                "radio_geo_entity_id": radio_id,
                "year": ANIO_CENSO,
                "trace_id": trace_id,
            }
            payload.update(mapear_fila(fila))

            existente = existentes.get((radio_id, ANIO_CENSO))
            if existente is not None:
                for campo, valor in payload.items():
                    if campo not in ("radio_geo_entity_id", "year"):
                        setattr(existente, campo, valor)
                actualizados += 1
            else:
                registro = modelo(**payload)
                session.add(registro)
                existentes[(radio_id, ANIO_CENSO)] = registro
                insertados += 1

            if n % COMMIT_BATCH_SIZE == 0:
                session.commit()

        session.commit()

        if insertados + actualizados == 0:
            raise ValueError(
                f"{etiqueta}: ninguna de las {len(df)} filas del departamento matcheo "
                f"un radio censal de la base. Revisar que load_censo2022_radios.py "
                f"haya corrido y que los REDCODE tengan el mismo formato."
            )

        print(
            f"  {etiqueta}: {insertados} insertados, {actualizados} actualizados, "
            f"{sin_radio} sin radio en la base (de {len(df)} filas del departamento)."
        )

    except Exception as e:
        session.rollback()
        print(f"ERROR: {e}")
        raise
    finally:
        session.close()
