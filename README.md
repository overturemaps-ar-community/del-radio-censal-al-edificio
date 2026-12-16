# Del radio censal al edificio

Población de Mar del Plata (partido de General Pueyrredón) estimada **por edificio**
y por **celda H3**. El Censo 2022 publica la población por radio censal; acá se
reparte entre los edificios reales de cada radio, con footprints de
**Overture Maps**, alturas de **GlobalBuildingAtlas** y los radios del **INDEC**.

**[Ver el mapa interactivo →](https://overturemaps-ar-community.github.io/del-radio-censal-al-edificio/)**

| Lo que publica el censo: un color por radio | El mismo dato repartido por edificios, en celdas H3 |
|---|---|
| ![Densidad por radio censal](docs/img/visor_radios.jpg) | ![Densidad por celda H3, reparto por edificios](docs/img/visor_celdas.jpg) |

![Edificios en 3D coloreados por habitantes estimados](docs/img/visor_3d.jpg)

Presentado en el [**Overture Maps Argentina Community Meetup
2026**](https://overturemaps-ar-community.github.io/meetup-2026/) (Tandil, 11 de
septiembre de 2026). El proyecto forma parte de las
[iniciativas de la comunidad](https://overturemaps-ar-community.github.io/portal/).

## Resultados

| | |
|---|---:|
| Habitantes del Censo 2022 repartidos | 660.569 |
| Edificios residenciales con población | 427.603 |
| Celdas H3 de resolución 10 con población | 25.083 |
| Variables del censo estimadas por celda | 98 |

Es una estimación modelada, no un dato oficial: la resolución útil es la celda,
no el edificio.

## Documentación

- [**Metodología**](docs/METODOLOGIA.md): cómo se reparte la población, paso a paso.
- [**Límites**](docs/LIMITACIONES.md): qué no puede decir el resultado.
- [**Datos**](docs/DATOS.md): qué tabla tiene qué y consultas de ejemplo.
- [**Métricas**](docs/METRICAS.md): todas las cifras del build, generadas desde la base.
- [**Desarrollo**](docs/DESARROLLO.md): estructura, pipeline, comandos y cómo actualizar el visor.
- [**Licencias de los datos**](DATA_LICENSE.md): licencia y atribución de cada fuente.

## Cómo reproducirlo

Requisitos: Docker, Python 3.12+, `make`, `curl` y `unzip`.

```bash
cp .env.example .env              # elegir POSTGRES_PASSWORD
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
make build                        # ~15 minutos: base, datos, pipeline y verificación
```

Los datos de entrada se bajan solos del [Release
v1.0](https://github.com/overturemaps-ar-community/del-radio-censal-al-edificio/releases/tag/v1.0).
Con la base cargada:

- **QGIS:** abrir `qgis/proyecto.qgz` (pide la contraseña de `.env`).
- **Visor local:** `brew install tippecanoe`, después `make web` y `make web-serve` (http://localhost:8000).

## Autoría y comunidad

**Autor principal y responsable técnico:** Joaquín Di Lorenzo.

Desarrollado como parte de las iniciativas de Overture Maps Argentina Community
y presentado en el Meetup 2026 de la comunidad en Tandil. El proyecto se
mantiene dentro de la organización respetando la autoría individual y el
reconocimiento de cada contribución.

Overture Maps Foundation y los proveedores originales se reconocen como fuentes
de datos; no son autores ni patrocinadores de este proyecto.

## Licencia

Código: MIT ([`LICENSE`](LICENSE)). Datos: ODbL 1.0 y **CC BY-NC 4.0, uso no
comercial**, por usar alturas de GlobalBuildingAtlas ([`DATA_LICENSE.md`](DATA_LICENSE.md)).
Para citarlo: [`CITATION.cff`](CITATION.cff).

© OpenStreetMap contributors, Overture Maps Foundation · GlobalBuildingAtlas
(Zhu et al., 2025) · Fuente: INDEC, Censo 2022.
