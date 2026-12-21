"""Motor compartido de los ETL de indicadores del Censo 2022 por radio censal.

Los cinco loaders de indicadores (hogares, personas, transporte,
estratificacion, entorno urbano) hacen exactamente lo mismo salvo por el
shapefile de entrada, la tabla destino y el mapeo de campos. Toda la mecanica
comun vive aca, y cada loader queda reducido a esas tres cosas.

Decisiones de diseno, y por que:

1. **Filtro a los departamentos del area antes de tocar la base.** Los datos
   de INDEC son NACIONALES (~66.000 radios). `fuente.leer()` devuelve solo las
   filas de `area.actual().departamentos`: con el parquet nacional ni siquiera
   lee el resto del archivo.

2. **Se lee sin geometria.** Estos datasets solo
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

import area
from database.connection.database import get_session
from database.models.geo import GeoEntity, GeoEntityType
from etl.commons import create_trace_entry, safe_float
from etl.indec import fuente
from etl.indec.fuente import normalizar_redcode

# Ano de los cinco datasets de indicadores. Fijo: son todos del Censo 2022.
ANIO_CENSO = 2022

# Commit periodico para acotar el tamano de la transaccion y del WAL, igual que
# en el resto de los ETL del proyecto.
COMMIT_BATCH_SIZE = 2000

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


def leer_indicadores(dataset: str):
    """Lee un dataset de indicadores acotado a los departamentos del area.

    Devuelve un DataFrame sin geometria con una columna extra `_redcode` ya
    normalizada. Puede quedar vacio: transporte, por ejemplo, no cubre todo el
    pais, y una zona sin datos no es un error.
    """
    departamentos = area.actual().departamentos
    print(f"  Leyendo {fuente.origen(dataset).name}...")
    df = fuente.leer(dataset, departamentos, geometria=False, radios=area.actual().radios or None)
    df = df.assign(_redcode=fuente.redcodes(df)) if len(df) else df.assign(_redcode=[])
    print(f"    {len(df):,} filas de {area.actual().nombre}.")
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
    dataset: str,
    modelo,
    mapear_fila,
    source_system: str,
    created_by: str,
    etiqueta: str,
):
    """Carga un shapefile de indicadores del Censo 2022 en su tabla de `demo`.

    Args:
        dataset: clave de etl.indec.fuente.DATASETS (ej. "hogares").
        modelo: clase del modelo destino (database.models.demo).
        mapear_fila: callable(fila) -> dict con los campos propios del dataset.
            No incluye radio_geo_entity_id / year / trace_id: los pone esta
            funcion.
        source_system: valor para sys.trace.source_system.
        created_by: script que origina el dato, para sys.trace.
        etiqueta: nombre legible del dataset, para el resumen final.
    """
    df = leer_indicadores(dataset)
    if df.empty:
        print(f"  {etiqueta}: el INDEC no publica este dataset para {area.actual().nombre}. "
              f"Se omite.")
        return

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
                f"{etiqueta}: ninguna de las {len(df)} filas del area matcheo "
                f"un radio censal de la base. Revisar que load_censo2022_radios.py "
                f"haya corrido y que los REDCODE tengan el mismo formato."
            )

        print(
            f"  {etiqueta}: {insertados} insertados, {actualizados} actualizados, "
            f"{sin_radio} sin radio en la base (de {len(df)} filas del area)."
        )

    except Exception as e:
        session.rollback()
        print(f"ERROR: {e}")
        raise
    finally:
        session.close()
