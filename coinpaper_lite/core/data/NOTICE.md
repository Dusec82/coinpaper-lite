# Landscape data and astronomy

[GeoNames](https://www.geonames.org/) provides the geographical data under
[Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/).
The SQLite database is a modified extract of the December 14, 2026 download
of [cities15000.zip](https://download.geonames.org/export/dump/cities15000.zip)
and [admin1CodesASCII.txt](https://download.geonames.org/export/dump/admin1CodesASCII.txt).
The build joins administrative names, keeps geographic identifiers, coordinates,
population and time zones, and indexes normalized names, ASCII spellings and
Cyrillic aliases.

Climate classes are adapted from Beck et al. (2023), [High-resolution (1 km)
Köppen-Geiger maps for 1901–2099 based on constrained CMIP6 projections](https://doi.org/10.1038/s41597-023-02549-6),
Scientific Data 10, 724. [Dataset](https://doi.org/10.6084/m9.figshare.21789074),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The build samples the
[1991–2020 Web Mercator raster](https://koppenmap.com/data/cogs/1991-2020.tif)
from the [Köppen-Geiger visualizer](https://github.com/dropbop/koppen), derived
from the 0.1° grid. It copies one class per city, searching nearby land cells
for coastal locations. If no class is found, the renderer uses latitude alone.
The seasonal curves are illustrative.

To rebuild with local copies, install Pillow in the build environment and run
from the project root. Pillow and the raster are only needed to rebuild the index.
The raster SHA-256 is `2ca4998bd1acc647eafe9d9838017453a295e6cc4a6e83dfeec1aecde722abdb`.

```sh
python3 tools/build_cities.py cities15000.zip admin1CodesASCII.txt 1991-2020.tif
```

[SunCalc 2.1.4](https://github.com/mourner/suncalc) by Volodymyr Agafonkin
is bundled as SunCalc.mjs (original index.js). Its [BSD license](SunCalc-LICENSE.txt)
applies to that file.
