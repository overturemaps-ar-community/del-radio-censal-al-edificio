"""Arma database/seeds/data/poi_category.json con la taxonomia nueva de Overture.

Desde el esquema v2 (release 2026-09-23.0), Overture Places ya no trae
`categories.primary`: la clasificacion pasa a ser `taxonomy.primary`. El
catalogo dim.poi_category estaba armado sobre las categorias viejas, asi que
se reconstruye sobre la taxonomia nueva.

Overture no publica una tabla de equivalencias entre ambas. Se usa una
empirica: el release 2026-07-22.0 (el de la v1.0) traia LAS DOS columnas para
cada lugar de Mar del Plata, asi que se sabe, lugar por lugar, que categoria
vieja corresponde a cada taxonomia. Esa tabla esta en
data/equivalencias_taxonomy_julio2026.json (una fila por par taxonomia ->
categoria vieja, con la clasificacion que tenia la vieja en el catalogo y la
cantidad de lugares).

Las taxonomias que aparecen recien en el release vigente no tienen
equivalencia empirica: se clasifican a mano en NUEVAS.

Regla: cada taxonomia hereda grupo, subgrupo y uso_dasimetrico de la
categoria vieja con mas lugares. 684 de las 688 taxonomias tienen una sola
clasificacion posible; las 4 restantes (ambiguas) quedan marcadas en `notas`
y se pueden forzar en DECISIONES.

Uso (no hace falta la base):
    python database/seeds/construir_poi_category.py
"""

import json
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).parent / "data"
EQUIVALENCIAS = DATA / "equivalencias_taxonomy_julio2026.json"
SALIDA = DATA / "poi_category.json"

# Taxonomias que juntan categorias viejas con clasificaciones distintas. La
# regla de mayoria ya da estos valores; se escriben explicitos para que la
# decision quede a la vista y se pueda cambiar.
#   grocery_store: junta supermarket (127, excluia edificios bajos) con
#     grocery_store (430, almacen de barrio, no excluia). Se elige NO excluir:
#     un almacen suele estar en planta baja de una vivienda, y los
#     supermercados de 1 piso igual quedan excluidos por la regla de comercio
#     generico (etl/gba/03_refinar_apto_por_pisos.sql).
#   religious_organization: 90 de 105 eran religious_organization (excluye).
#   shopping: 343 de 352 eran shopping (comercio de planta baja).
#   animal_or_pet_service: 63 de 64 eran pet_services (grupo salud).
DECISIONES = {
    "grocery_store": {"grupo": "retail", "subgrupo": "alimentos", "uso_dasimetrico": None},
    "religious_organization": {"grupo": "institucional", "subgrupo": "religioso", "uso_dasimetrico": "institucional_duro"},
    "shopping": {"grupo": "retail", "subgrupo": "general", "uso_dasimetrico": "comercio_completo"},
    "animal_or_pet_service": {"grupo": "salud", "subgrupo": "veterinaria", "uso_dasimetrico": None},
}


# Taxonomias que aparecen en el release vigente (2026-12-16.0) y no estaban en
# los datos de julio, asi que no tienen equivalencia empirica: clasificadas a
# mano, con el mismo criterio que su categoria vieja mas parecida (indicada en
# el comentario). Solo tres excluyen edificios: establecimientos de salud y
# militares completos, igual que hospital / medical_center.
# Valor: (grupo, subgrupo, uso_dasimetrico, cantidad de lugares en Mar del Plata).
NUEVAS = {
    "animal_rescue_service": ("salud", "veterinaria", None, 2),
    "automobile_registration_service": ("automotor", None, None, 1),
    "beauty_product_supplier": ("belleza_bienestar", None, None, 2),
    "bus_tour": ("recreacion_cultura", None, None, 1),               # tours
    "business_consulting": ("servicios_profesionales", None, None, 1),
    "cafeteria": ("gastronomia", "cafeteria", None, 39),             # cafe
    "commercial_vehicle_dealer": ("automotor", None, None, 1),       # automotive_dealer
    "community_museum": ("recreacion_cultura", None, None, 1),
    "condominium": ("otros", "misc", None, 2),                       # vivienda: no excluye
    "counseling": ("salud", "consultorio", None, 35),                # counseling_and_mental_health
    "cycle_studio": ("deporte", None, None, 1),
    "dialysis_clinic": ("salud", "institucional", "institucional_duro", 1),   # medical_center
    "dj_service": ("servicios_profesionales", None, None, 1),
    "empanada_restaurant": ("gastronomia", "restaurante", None, 4),
    "employment_agency": ("servicios_profesionales", None, None, 2),
    "event_technology_service": ("servicios_profesionales", None, None, 1),
    "event_venue": ("recreacion_cultura", None, None, 3),
    "fairgrounds": ("recreacion_cultura", None, None, 1),
    "frozen_yogurt_shop": ("gastronomia", "heladeria_postres", None, 1),
    "fueling_station": ("automotor", None, None, 4),                 # gas_station: no excluye
    "gelato_shop": ("gastronomia", "heladeria_postres", None, 1),
    "hair_replacement": ("belleza_bienestar", None, None, 2),
    "hiking_trail": ("recreacion_cultura", None, None, 1),
    "hospice": ("salud", "institucional", "institucional_duro", 1),  # hospital
    "housing_or_property_service": ("servicios_profesionales", None, None, 1),
    "iron_fabricator": ("construccion_hogar", None, None, 1),        # metal_fabricator
    "kitchen_supply_store": ("construccion_hogar", None, None, 1),
    "laboratory": ("salud", "consultorio", None, 2),                 # laboratory_testing
    "laundry_service": ("construccion_hogar", None, None, 1),
    "luggage_storage": ("servicios_profesionales", None, None, 1),
    "marina": ("recreacion_cultura", None, None, 1),
    "market": ("retail", "alimentos", None, 1),
    "media_service": ("servicios_profesionales", None, None, 2),
    "medical_law": ("servicios_profesionales", None, None, 1),
    "memorial_site": ("recreacion_cultura", None, None, 2),          # landmark_and_historical_building
    "military_base": ("institucional", "seguridad", "institucional_duro", 1),
    "motel": ("alojamiento", None, None, 1),                         # hotel: no excluye
    "nightlife_venue": ("gastronomia", "bar", None, 3),
    "opera_and_ballet": ("recreacion_cultura", None, None, 1),
    "packing_supply_store": ("servicios_profesionales", None, None, 1),
    "passport_and_visa_service": ("servicios_profesionales", None, None, 1),
    "personal_assistant": ("servicios_profesionales", None, None, 1),
    "place_of_worship": ("institucional", "religioso", None, 1),     # catholic_church: no excluye
    "service_apartment": ("alojamiento", None, None, 18),            # vivienda de temporada
    "social_club": ("institucional", "comunidad", None, 1),
    "south_american_restaurant": ("gastronomia", "restaurante", None, 3),
    "specialty_foods_store": ("retail", "alimentos", None, 5),
    "sport_league": ("deporte", None, None, 112),                    # sports_club_and_league
    "squash_court": ("deporte", None, None, 1),
    "taco_restaurant": ("gastronomia", "restaurante", None, 1),
    "theatrical_production": ("recreacion_cultura", None, None, 1),
    "tire_shop": ("automotor", None, None, 1),
    "urology": ("salud", "consultorio", None, 2),
    "vegan_restaurant": ("gastronomia", "restaurante", None, 1),
    "visitor_center": ("recreacion_cultura", None, None, 3),
    "watch_store": ("retail", "no_alimentos", None, 1),
    "welder": ("construccion_hogar", None, None, 1),
    "wildlife_sanctuary": ("recreacion_cultura", None, None, 1),
}

CLAVE = ("grupo", "subgrupo", "uso_dasimetrico")


def construir(equivalencias: list) -> list:
    por_taxonomia = defaultdict(list)
    for fila in equivalencias:
        por_taxonomia[fila["taxonomy_primary"]].append(fila)

    salida = []
    for taxonomia in sorted(por_taxonomia, key=lambda t: t.encode()):
        filas = sorted(por_taxonomia[taxonomia], key=lambda f: (-f["pois"], f["categories_primary"]))
        clasificaciones = {tuple(f[k] for k in CLAVE) for f in filas}
        elegida = dict(zip(CLAVE, (filas[0][k] for k in CLAVE)))
        if taxonomia in DECISIONES:
            elegida = DECISIONES[taxonomia]

        origen = ", ".join(f"{f['categories_primary']} ({f['pois']})" for f in filas)
        if len(clasificaciones) > 1:
            notas = f"AMBIGUA: junta categorias viejas con clasificacion distinta: {origen}. Ver DECISIONES en construir_poi_category.py."
        elif len(filas) > 1 or filas[0]["categories_primary"] != taxonomia:
            notas = f"Equivale a: {origen}."
        else:
            notas = None

        salida.append({
            "category_primary": taxonomia,
            "grupo": elegida["grupo"],
            "subgrupo": elegida["subgrupo"],
            "uso_dasimetrico": elegida["uso_dasimetrico"],
            "descripcion": taxonomia.replace("_", " "),
            "notas": notas,
            "poi_count_referencia": sum(f["pois"] for f in filas),
        })
    for taxonomia, (grupo, subgrupo, uso, pois) in NUEVAS.items():
        if taxonomia in por_taxonomia:
            raise ValueError(f"{taxonomia} esta en NUEVAS y tambien en las equivalencias de julio")
        salida.append({
            "category_primary": taxonomia,
            "grupo": grupo,
            "subgrupo": subgrupo,
            "uso_dasimetrico": uso,
            "descripcion": taxonomia.replace("_", " "),
            "notas": "Nueva en el release 2026-12-16.0, sin equivalencia en julio: clasificada a mano (NUEVAS en construir_poi_category.py).",
            "poi_count_referencia": pois,
        })
    salida.sort(key=lambda f: f["category_primary"].encode())
    return salida


def main():
    equivalencias = json.loads(EQUIVALENCIAS.read_text(encoding="utf-8"))
    filas = construir(equivalencias)
    lineas = [json.dumps(f, ensure_ascii=False) for f in filas]
    SALIDA.write_text("[\n" + ",\n".join(lineas) + "\n]\n", encoding="utf-8")
    ambiguas = sum(1 for f in filas if f["notas"] and f["notas"].startswith("AMBIGUA"))
    print(f"{SALIDA.name}: {len(filas)} taxonomias ({ambiguas} ambiguas).")


if __name__ == "__main__":
    main()
