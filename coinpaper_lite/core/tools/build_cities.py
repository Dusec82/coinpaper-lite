"""Build the offline city index from GeoNames and the 1991–2020 climate raster."""
import io
import math
from PIL import Image
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from cities import normalize


CODES = ("- Af Am Aw BWh BWk BSh BSk Csa Csb Csc Cwa Cwb Cwc Cfa Cfb Cfc "
         "Dsa Dsb Dsc Dsd Dwa Dwb Dwc Dwd Dfa Dfb Dfc Dfd ET EF").split()


def climate(grid, lat, lon):
    # The source raster covers the Web Mercator world. Coastal pixels can be sea.
    size = grid.width
    x = (lon + 180) * size / 360
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) * size / 2
    for radius in (0, 1, 3, 6):
        candidates = []
        for i in range(int(x)-radius, int(x)+radius+1):
            for j in range(max(0, int(y)-radius), min(size, int(y)+radius+1)):
                value = grid.getpixel((i % size, j))
                if 0 < value < len(CODES):
                    candidates.append(((i+.5-x)**2 + (j+.5-y)**2, value))
        if candidates:
            return CODES[min(candidates)[1]]
    return None


def build(archive, divisions, raster, output):
    # Publish only a complete index and keep SQLite header counters reproducible.
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        target = Path(temp) / 'cities.db'
        write_index(archive, divisions, raster, target)
        target.replace(output)


def write_index(archive, divisions, raster, output):
    with Image.open(raster) as source:
        assert source.size == (4096, 4096)
        grid = source.copy()
    regions = dict(line.split('\t')[:2] for line in Path(divisions).read_text().splitlines())
    with closing(sqlite3.connect(output)) as db, zipfile.ZipFile(archive) as source:
        db.executescript("""
            CREATE TABLE cities(id INTEGER PRIMARY KEY, name TEXT, country TEXT,
                region TEXT, lat REAL, lon REAL, timezone TEXT, population INTEGER, climate TEXT);
            CREATE TABLE names(key TEXT, city INTEGER, PRIMARY KEY(key, city)) WITHOUT ROWID;
        """)
        with io.TextIOWrapper(source.open('cities15000.txt'), encoding='utf8') as rows:
            for row in rows:
                fields = row.rstrip('\n').split('\t')
                gid, name, ascii_name, aliases, lat, lon = fields[:6]
                country = fields[8]
                region = regions.get(country + '.' + fields[10], '')
                db.execute('INSERT INTO cities VALUES(?,?,?,?,?,?,?,?,?)',
                           (gid, name, country, region, lat, lon, fields[17], fields[14],
                            climate(grid, float(lat), float(lon))))
                keys = {normalize(name), normalize(ascii_name)}
                keys.update(normalize(a) for a in aliases.split(',')
                            if any('\u0400' <= ch <= '\u04ff' for ch in a))
                db.executemany('INSERT INTO names VALUES(?,?)',
                               ((key, gid) for key in sorted(keys) if key))
        db.commit()
        db.execute('VACUUM')


if __name__ == '__main__':
    build(sys.argv[1], sys.argv[2], sys.argv[3], ROOT / 'data/cities.db')
