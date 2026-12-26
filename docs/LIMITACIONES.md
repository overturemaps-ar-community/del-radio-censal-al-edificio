# Límites del método y de los datos

Este proyecto **estima** cuánta gente vive en cada edificio y en cada celda H3
de General Pueyrredón. No es un dato oficial ni un conteo: reparte la población
que el Censo 2022 publica por radio censal entre los edificios de ese radio,
con un modelo simple y con datos que tienen sus propios errores.

La resolución útil del resultado es la **celda H3** (unos 9.475 m², una o dos
manzanas), no el edificio. No usar estas cifras para decisiones sobre personas,
viviendas o predios individuales.

Las cifras de este documento salen de la base del build vigente
([`METRICAS.md`](METRICAS.md) y consultas puntuales del 15 de diciembre de 2026).

## 1. El supuesto central del modelo

Dentro de cada radio censal, la población se reparte en proporción a
`área del footprint × pisos estimados` de cada edificio apto
(`config.PESO_REDISTRIBUCION = "area_x_pisos"`). Eso supone que:

- **Todos los metros cuadrados residenciales de un radio tienen la misma
  densidad.** Un departamento de lujo y una pensión del mismo radio reciben la
  misma gente por m².
- **Toda vivienda está ocupada.** El censo cuenta residentes habituales; las
  viviendas vacías y las segundas residencias reciben población igual. En Mar
  del Plata, con mucha vivienda de veraneo en la costa, esto sobreestima la
  población permanente de los edificios turísticos y subestima la de los
  barrios con menos vivienda desocupada.
- **Un edificio es enteramente residencial o enteramente no residencial.** Los
  usos mixtos (local abajo, vivienda arriba) se resuelven con reglas por
  altura (sección 4), no con superficies reales por uso.

La población del radio se conserva exactamente: los 660.569 habitantes
censados quedan repartidos en 427.603 edificios. Lo que el modelo no puede
saber es si el reparto **dentro** del radio es el correcto.

## 2. Fechas distintas en cada fuente

| Fuente | Momento que describe |
|---|---|
| Censo 2022 (INDEC) | Población de mayo de 2022 |
| Overture Maps, release `2026-12-16.0` | Edificios y lugares a fines de 2026 |
| GlobalBuildingAtlas | Alturas y edificios con datos hasta 2019 ([Popular Science](https://www.popsci.com/science/map-every-building-in-world/)) |

La población de 2022 se reparte sobre edificios de 2026: un edificio
construido después del censo recibe población que en 2022 vivía en otro lado
del mismo radio. Y las alturas de GBA no ven los edificios que crecieron
después de 2019.

## 3. Edificios y alturas

- **Cobertura de Overture.** Overture tiene 424.199 edificios en el bbox del
  partido. Se agregaron 50.322 que GBA ve y Overture no (conflation con
  umbral de solapamiento `config.GBA_COBERTURA_THRESHOLD = 0.60`). Un edificio
  que falta en las dos fuentes no recibe población, y la de su radio se
  reparte entre los demás.
- **Error de altura de GBA.** Los autores informan un RMSE de entre 1,5 y
  8,9 m según el continente
  ([preprint ESSD](https://essd.copernicus.org/preprints/essd-2025-327/essd-2025-327.pdf)).
  Con 3 m por piso (`config.GBA_METERS_PER_FLOOR`), un error de 6 m son dos
  pisos de diferencia, y el peso del edificio cambia en la misma proporción.
- **Edificios sin altura.** 10.186 edificios de Overture no tienen un edificio
  de GBA que los cubra y se tratan como de **1 piso**. Si alguno es alto, queda
  subestimado.
- **Pisos desde altura.** Los pisos se estiman como altura / 3 m, con un
  mínimo de 2,5 m (`config.GBA_HEIGHT_MIN_M`). No distingue entrepisos altos,
  techos a dos aguas ni plantas técnicas.

El 21,9 % de la población estimada vive en edificios de 3 pisos o más (23.386
edificios aptos): es la parte del resultado más sensible al error de altura.

## 4. Qué edificios cuentan como residenciales

Un edificio es apto si su área está entre 12 y 500 m² (o es más grande pero
tiene 3 pisos o más) y no tiene cerca, a 8 m o menos, un lugar de Overture que
indique uso no residencial. Las reglas y su auditoría están en
[`METODOLOGIA.md`](METODOLOGIA.md), sección 3, con sus cifras en [`METRICAS.md`](METRICAS.md). Sus límites:

- **Los lugares de Overture son incompletos.** Un comercio, escuela o
  depósito sin lugar cargado cuenta como vivienda; un lugar mal ubicado puede
  excluir una vivienda vecina.
- **La distancia de 8 m es una aproximación.** En manzanas densas un lugar
  puede quedar a menos de 8 m de varios edificios.
- **Las reglas por altura dependen de GBA** (sección 3): 1.117 galpones se
  recuperaron por tener 3 pisos o más (1.008 terminan aptos), 350 edificios
  con comercio en planta baja se conservan por tener más de 2 pisos y 4.411
  edificios de 1 piso con comercio se excluyen.
- **El área mínima descarta 17.075 polígonos de menos de 12 m²**: casi todos
  son fragmentos o construcciones accesorias, pero alguna vivienda muy chica
  puede quedar afuera.

## 5. Bordes y conservación de la población

- **Fuera del partido.** Overture y GBA se descargan con un rectángulo más
  grande que el partido: 19.484 edificios quedan fuera de la grilla, y 17.044
  edificios aptos no caen en ningún radio del partido, así que no reciben
  población. Es lo esperado.
- **Celdas de borde.** 1.137 celdas H3 quedan cortadas por el límite del
  partido, incluida la costa. Su población es la de la parte que cae adentro, así que
  aparentan menos densidad que sus vecinas.
- **Población fuera de la grilla.** La grilla solo incluye celdas con el
  centro dentro del partido, así que unos 150 edificios del borde quedan sin
  celda y su población no entra en ninguna. La grilla por edificios
  conserva 660.324,94 de 660.569 habitantes (99,96 %); la grilla censal,
  659.076,03 (99,77 %).
- **Áreas pedidas por bbox.** Con `process_area.py`, la grilla cubre todas
  las celdas que tocan los radios elegidos (no solo las de centro adentro), así
  que la grilla por edificios conserva el 100 %. La grilla censal puede dar
  algo más del 100 %: reparte con el área real de la celda H3 sobre el área
  del radio medida en UTM, y UTM achica las áreas más cuanto más lejos está la
  zona del meridiano central de su huso (100,01 % en el centro de Mar del
  Plata, a 0,5°; 100,13 % en Córdoba Capital, a 1,2°). Un radio con población y sin
  edificios aptos (zona rural sin mapear) no se reparte por edificios: queda
  en `overture.radios_sin_edificios` y `verify.py` lo informa como aviso.

## 6. Variables del censo por celda

`feat.h3_census` estima 98 variables del censo por celda repartiendo cada
variable del radio con el mismo peso que la población.

- **Composición homogénea.** Se supone que dentro de un radio todos los
  edificios tienen la misma composición: la misma proporción de mayores de 65,
  de hogares con NBI, de viviendas con cloaca. Ver
  [`METODOLOGIA.md`](METODOLOGIA.md), sección 6. Un radio con una torre y un
  asentamiento reparte los mismos porcentajes en los dos.
- **Cobertura parcial.** Tres datasets de INDEC usan una delimitación de
  radios más subdividida y no tienen dato para todos los radios del partido:
  uso de transporte (766 de 1.084 radios, 70,7 %), estratificación
  socioeconómica y entorno urbano (823 de 1.084, 75,9 %). Las celdas de esos
  radios reportan su cobertura en `cobertura_transporte`,
  `cobertura_estratificacion` y `cobertura_entorno`.
  En el país, esos datasets traen 6.244 (transporte) y unos 9.850
  (estratificación y entorno) códigos de radio que no están en el censo 2022,
  y quedan sin cargar; afuera de los grandes aglomerados, transporte casi no
  tiene datos. Ver [`DATOS.md`](DATOS.md).
- **Conservación por variable.** Cada variable conserva entre el 99,27 % y el
  99,99 % de su total del partido (la que menos, `t_bus_est`), por los mismos
  bordes de la sección 5.
- **Números chicos.** La celda mediana tiene 8,7 habitantes estimados. Un
  porcentaje calculado sobre tan poca gente (por ejemplo en
  `feat.v_h3_census_derivado`) es inestable: conviene leerlo en celdas con
  población alta o agregado a resolución 9 u 8.

## 7. La unidad espacial cambia el resultado

Agregar por radio, por celda H3 de resolución 10 o por resolución 9 produce
mapas distintos con los mismos datos (problema de la unidad espacial
modificable). Además, H3 no es equiárea: en el partido, las celdas de
resolución 10 van de 9.380 a 9.562 m². Las comparaciones entre celdas se hacen
con densidad (habitantes por km², usando `h3.cell.area_m2`), no con conteos.

## 8. Reproducibilidad y versiones

- Overture conserva cada release en su bucket público unos 60 días. El
  `2026-07-22.0` de la v1.0 se conserva en el Release v1.0 del repo; el
  vigente (`2026-12-16.0`) también hay que guardarlo antes de que expire.
  Pasar a otro release cambia edificios y lugares, y por lo tanto todas las
  cifras.
- Desde el release `2026-09-23.0`, los lugares se clasifican con
  `taxonomy.primary` en lugar de `categories.primary`. Las categorías nuevas
  que traiga un release y no estén en `dim.poi_category` cuentan como
  "otros", no excluyen edificios, y `make verify` las lista para
  clasificarlas.
- Cambiar un umbral de `config.py` también cambia las cifras: después de
  re-correr el pipeline, `make metricas` regenera `docs/METRICAS.md` y su diff
  muestra el efecto.

## 9. Licencias

Las capas derivadas heredan ODbL 1.0 (por los edificios de Overture) y
CC BY-NC 4.0 (por GBA): **uso no comercial**. Detalle en [`DATA_LICENSE.md`](../DATA_LICENSE.md).
