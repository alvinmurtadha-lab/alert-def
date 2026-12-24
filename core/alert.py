"""Ambil GFW Integrated Deforestation Alerts untuk satu AOI dan rentang tanggal, tanpa ArcGIS.

Alur: grid tile yang beririsan dengan AOI -> unduh tile (paralel) -> tiap tile diproses di proses terpisah:
raster dibaca per potongan, potongan tanpa alert pada rentang tanggal langsung dilewati, piksel terpilih di dalam AOI
diubah menjadi polygon -> polygon yang terpotong batas potongan/tile digabung -> ditulis ke gdb / shp / gpkg.
"""
import json
import math
import os
import shutil
import ssl
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

UA = "AlertGFW/1.1"


class Batal(Exception):
    pass


# ------------------------------------------------------------ jaringan
def _buka(url, timeout=60):
    r = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(r, timeout=timeout, context=ssl.create_default_context())


def ambil_json(url, timeout=60):
    with _buka(url, timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def info_dataset(url):
    """Versi terbaru dan sitasi dataset dari GFW Data API (bila bisa dihubungi)."""
    hasil = {"judul": "Integrated deforestation alerts", "subjudul": "", "versi": "", "sitasi": "", "sumber": url}
    try:
        d = ambil_json(url, 30).get("data", {})
        m = d.get("metadata", {}) or {}
        v = d.get("versions") or []
        hasil.update(judul=m.get("title") or hasil["judul"], subjudul=m.get("subtitle") or "",
                     versi=(v[-1] if v else ""), sitasi=(m.get("citation") or "").strip())
    except (OSError, ValueError) as e:
        hasil["galat"] = str(getattr(e, "reason", e))[:160]
    return hasil


# ------------------------------------------------------------ AOI
def daftar_negara(folder_data):
    import pyogrio
    df = pyogrio.read_dataframe(Path(folder_data) / "negara_naturalearth.gpkg", read_geometry=False)
    sendiri = {f.stem.lower(): f for f in (Path(folder_data) / "negara").glob("*") if f.suffix.lower() in (".shp", ".gpkg", ".geojson")}
    out = [dict(nama=r.nama, kode=r.kode, sumber="file sendiri" if r.nama.lower() in sendiri else "Natural Earth 1:10m")
           for r in df.sort_values("nama").itertuples()]
    return out


def aoi_negara(folder_data, nama):
    """Batas negara: file sendiri di data\\negara\\<Nama>.shp bila ada (mis. batas BIG), selain itu Natural Earth 1:10m."""
    import geopandas as gpd
    sendiri = [f for f in (Path(folder_data) / "negara").glob("*")
               if f.stem.lower() == nama.lower() and f.suffix.lower() in (".shp", ".gpkg", ".geojson")]
    if sendiri:
        g = gpd.read_file(sendiri[0])
        sumber = f"file sendiri: data\\negara\\{sendiri[0].name}"
    else:
        g = gpd.read_file(Path(folder_data) / "negara_naturalearth.gpkg", where=f"nama = '{nama.replace(chr(39), chr(39) * 2)}'")
        sumber = "Natural Earth 1:10m (naturalearthdata.com)"
    if g.empty:
        raise ValueError(f"Negara {nama} tidak ditemukan.")
    return _satukan(g), sumber


def aoi_unggah(data, nama_file):
    """AOI dari file unggahan: ZIP shapefile, GeoJSON, GeoPackage, atau KML."""
    import geopandas as gpd
    tmp = Path(tempfile.mkdtemp(prefix="aoi_"))
    try:
        f = tmp / Path(nama_file).name
        f.write_bytes(data)
        if f.suffix.lower() == ".zip":
            with zipfile.ZipFile(f) as z:
                for n in z.namelist():
                    if not n.endswith("/") and Path(n).suffix.lower() in (".shp", ".shx", ".dbf", ".prj", ".cpg", ".geojson", ".gpkg", ".kml"):
                        (tmp / Path(n).name).write_bytes(z.read(n))
            cocok = [p for p in tmp.iterdir() if p.suffix.lower() in (".shp", ".geojson", ".gpkg", ".kml")]
            if not cocok:
                raise ValueError("ZIP tidak berisi shapefile (.shp), GeoJSON, GeoPackage, atau KML.")
            f = cocok[0]
        elif f.suffix.lower() not in (".geojson", ".json", ".gpkg", ".kml"):
            raise ValueError("Format AOI tidak dikenal. Pakai ZIP shapefile, GeoJSON, GeoPackage, atau KML.")
        try:
            g = gpd.read_file(f)
        except Exception as e:      # noqa: BLE001 - pesan pembaca file beragam
            raise ValueError(f"File AOI tidak bisa dibaca ({str(e)[:150]}).") from None
        if g.empty:
            raise ValueError("File AOI kosong.")
        if g.crs is None:
            g = g.set_crs(4326 if g.total_bounds[2] <= 360 else 3857)
        return _satukan(g)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _satukan(g):
    g = g.to_crs(4326)
    g = g[g.geometry.notna() & g.geom_type.isin(["Polygon", "MultiPolygon"])]
    if g.empty:
        raise ValueError("AOI tidak berisi polygon.")
    geom = g.geometry.make_valid().union_all()
    return geom


# ------------------------------------------------------------ grid
def cari_tile(grid_url, aoi):
    """Tile GFW yang beririsan dengan AOI -> {tile_id: (url_unduh, geometri)}."""
    from shapely.geometry import shape
    from shapely.prepared import prep
    x0, y0, x1, y1 = aoi.bounds
    q = dict(where="1=1", geometry=f"{x0},{y0},{x1},{y1}", geometryType="esriGeometryEnvelope", inSR="4326",
             spatialRel="esriSpatialRelIntersects", outFields="tile_id,download", returnGeometry="true", outSR="4326", f="geojson")
    d = ambil_json(grid_url.rstrip("/") + "/query?" + urllib.parse.urlencode(q), 60)
    if "error" in d:
        raise RuntimeError(f"Layanan grid GFW menolak permintaan: {d['error'].get('message', d['error'])}")
    p = prep(aoi)
    tiles = {}
    for f in d.get("features", []):
        g = shape(f["geometry"])
        if p.intersects(g):
            pr = {k.lower(): v for k, v in f["properties"].items()}
            tiles[pr["tile_id"]] = (pr["download"], g)
    return dict(sorted(tiles.items()))


# ------------------------------------------------------------ unduh
def unduh(tile_id, url, folder, api_key, umur_jam, timeout, laporan, batal):
    import re
    if api_key:
        url = re.sub(r"x-api-key=[^&]+", f"x-api-key={api_key}", url) if "x-api-key=" in url else url + ("&" if "?" in url else "?") + f"x-api-key={api_key}"
    f = Path(folder) / f"{tile_id}_raw.tif"
    if f.exists() and f.stat().st_size > 0 and umur_jam > 0 and time.time() - f.stat().st_mtime < umur_jam * 3600:
        laporan(tile_id, "unduh", 1, f"sudah ada (umur {(time.time() - f.stat().st_mtime) / 3600:.1f} jam), dipakai ulang")
        return f
    tmp = f.with_suffix(".part")
    for coba in range(1, 4):
        try:
            with _buka(url, timeout) as r:
                total = int(r.headers.get("Content-Length") or 0)
                n, berikut = 0, 0
                with open(tmp, "wb") as out:
                    while True:
                        if batal.is_set():
                            raise Batal()
                        b = r.read(1 << 20)
                        if not b:
                            break
                        out.write(b)
                        n += len(b)
                        if n >= berikut:
                            laporan(tile_id, "unduh", n / total if total else 0, f"{n / 1048576:,.0f}" + (f" / {total / 1048576:,.0f}" if total else "") + " MB")
                            berikut = n + 20 * 1048576
            if total and n < total:
                raise OSError(f"unduhan terputus ({n} dari {total} byte)")
            with open(tmp, "rb") as cek:
                kepala = cek.read(4)
            if kepala not in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
                raise RuntimeError(f"tile {tile_id}: isi unduhan bukan GeoTIFF; kemungkinan API key tidak berlaku (isi KunciAPI.txt)")
            tmp.replace(f)
            laporan(tile_id, "unduh", 1, f"selesai ({n / 1048576:,.0f} MB)")
            return f
        except Batal:
            tmp.unlink(missing_ok=True)
            raise
        except RuntimeError:
            tmp.unlink(missing_ok=True)
            raise
        except OSError as e:
            tmp.unlink(missing_ok=True)
            laporan(tile_id, "unduh", 0, f"gagal percobaan {coba}: {getattr(e, 'reason', e)}")
            if coba == 3:
                raise RuntimeError(f"unduhan tile {tile_id} gagal 3 kali ({getattr(e, 'reason', e)})") from None
            time.sleep(5 * coba)


# ------------------------------------------------------------ proses satu tile (di proses terpisah)
def proses_tile(path, aoi_wkb, d0, d1, kode, potong):
    """-> dict(fitur=[(wkb, nilai, di_tepi)], piksel={nilai: jumlah}, ukuran_piksel). Dijalankan di proses lain."""
    import rasterio
    from rasterio.features import geometry_mask, shapes
    from rasterio.windows import Window, from_bounds
    from shapely import wkb as swkb
    from shapely.geometry import box, shape
    from shapely.prepared import prep

    aoi = swkb.loads(aoi_wkb)
    fitur, piksel = [], {}
    with rasterio.open(path) as ds:
        if ds.crs and not ds.crs.is_geographic:
            from shapely.ops import transform as tf
            from pyproj import Transformer
            aoi = tf(Transformer.from_crs(4326, ds.crs, always_xy=True).transform, aoi)
        b = ds.bounds
        x0, y0, x1, y1 = aoi.bounds
        if x1 <= b.left or x0 >= b.right or y1 <= b.bottom or y0 >= b.top:
            return dict(fitur=[], piksel={}, ukuran=abs(ds.res[0]))
        w = from_bounds(max(x0, b.left), max(y0, b.bottom), min(x1, b.right), min(y1, b.top), ds.transform)
        c0_, r0_ = math.floor(w.col_off), math.floor(w.row_off)
        w = Window(c0_, r0_, math.ceil(w.col_off + w.width) - c0_, math.ceil(w.row_off + w.height) - r0_).intersection(Window(0, 0, ds.width, ds.height))
        pa = prep(aoi)
        kode_set = np.array(sorted(kode), dtype="int64")
        for r0 in range(int(w.row_off), int(w.row_off + w.height), potong):
            for c0 in range(int(w.col_off), int(w.col_off + w.width), potong):
                ww = Window(c0, r0, min(potong, w.col_off + w.width - c0), min(potong, w.row_off + w.height - r0))
                t = ds.window_transform(ww)
                kotak = box(*rasterio.windows.bounds(ww, ds.transform))
                if not pa.intersects(kotak):
                    continue
                v = ds.read(1, window=ww)
                if not v.any():
                    continue
                v64 = v.astype("int64")
                hari = v64 % 10000
                pilih = (hari >= d0) & (hari <= d1) & np.isin(v64 // 10000, kode_set)
                if not pilih.any():
                    continue
                if not pa.contains(kotak):
                    # pusat piksel harus di dalam AOI (sama dengan ExtractByMask)
                    bagian = aoi.intersection(kotak)
                    if bagian.is_empty:
                        continue
                    pilih &= geometry_mask([bagian], out_shape=v.shape, transform=t, invert=True)
                    if not pilih.any():
                        continue
                u, n = np.unique(v[pilih], return_counts=True)
                for a, c in zip(u.tolist(), n.tolist()):
                    piksel[a] = piksel.get(a, 0) + c
                kx0, ky0, kx1, ky1 = kotak.bounds
                eps = abs(t.a) * 0.01
                for g, nilai in shapes(v.astype("int32") if v.dtype not in (np.uint8, np.int16, np.uint16, np.int32) else v,
                                       mask=pilih, transform=t, connectivity=4):
                    s = shape(g)
                    bx0, by0, bx1, by1 = s.bounds
                    tepi = bx0 - kx0 < eps or kx1 - bx1 < eps or by0 - ky0 < eps or ky1 - by1 < eps
                    fitur.append((s.wkb, int(nilai), tepi))
        return dict(fitur=fitur, piksel=piksel, ukuran=abs(ds.res[0]))


# ------------------------------------------------------------ tugas lengkap
class Tugas:
    def __init__(self, P, root, api_key, aoi, aoi_nama, aoi_sumber, awal, akhir, conf):
        self.P, self.root, self.api_key = P, Path(root), api_key
        self.aoi, self.aoi_nama, self.aoi_sumber = aoi, aoi_nama, aoi_sumber
        self.awal, self.akhir, self.conf = awal, akhir, conf
        self.batal = threading.Event()
        self.kunci = threading.Lock()
        self.status = dict(tahap="mulai", pesan="Memulai…", tile={}, log=[], selesai=False, galat="", hasil=None, mulai=time.time())

    def log(self, pesan):
        with self.kunci:
            self.status["log"].append(f"{datetime.now():%H:%M:%S}  {pesan}")
            self.status["pesan"] = pesan
        print(pesan, flush=True)

    def laporan(self, tile_id, tahap, frac, ket):
        with self.kunci:
            self.status["tile"].setdefault(tile_id, {}).update(tahap=tahap, frac=round(frac, 3), ket=ket)

    def jalan(self):
        try:
            self._jalan()
        except Batal:
            self.status["galat"] = "Dibatalkan."
            self.log("Dibatalkan oleh pengguna.")
        except Exception as e:      # noqa: BLE001 - semua kesalahan ditampilkan ke pengguna
            import traceback
            traceback.print_exc()
            self.status["galat"] = str(e)
            self.log("GAGAL: " + str(e))
        finally:
            self.status["selesai"] = True

    def _jalan(self):
        P = self.P
        kode = {k: n for k, n in __import__("core.pengaturan", fromlist=["x"]).kode_conf(P).items() if n in self.conf}
        if not kode:
            raise ValueError("Pilih minimal satu confidence.")
        dasar = date.fromisoformat(P["DATA ALERT"]["dasar"])
        a, z = date.fromisoformat(self.awal), date.fromisoformat(self.akhir)
        if z < a:
            raise ValueError("Tanggal akhir lebih awal dari tanggal mulai.")
        d0, d1 = (a - dasar).days, (z - dasar).days

        self.status["tahap"] = "info"
        self.log("Membaca info dataset GFW…")
        info = info_dataset(P["LAYANAN"]["dataset"])
        self.status["info"] = info

        self.status["tahap"] = "grid"
        self.log(f"Mencari tile GFW yang beririsan dengan AOI {self.aoi_nama}…")
        tiles = cari_tile(P["LAYANAN"]["grid"], self.aoi)
        if not tiles:
            raise RuntimeError("AOI tidak beririsan dengan tile GFW mana pun (di luar cakupan data alert).")
        self.log(f"{len(tiles)} tile: {', '.join(tiles)}")
        for t in tiles:
            self.laporan(t, "antre", 0, "menunggu")

        folder_tile = self.root / P["FOLDER"]["tile"]
        folder_tile.mkdir(parents=True, exist_ok=True)
        u = P["UNDUH"]
        nproses = u["proses"] or max(1, min(len(tiles), (os.cpu_count() or 2) - 1, 4))
        hasil_tile, piksel = [], {}
        self.status["tahap"] = "proses"
        with ThreadPoolExecutor(max(1, u["paralel"])) as ex_u, ProcessPoolExecutor(nproses) as ex_p:
            f_unduh = {ex_u.submit(unduh, t, url, folder_tile, self.api_key, u["umur"], u["timeout"], self.laporan, self.batal): t
                       for t, (url, _) in tiles.items()}
            f_proses = {}
            try:
                self._kumpul(f_unduh, f_proses, tiles, ex_p, d0, d1, kode, u, hasil_tile, piksel)
            except BaseException:
                # hentikan unduhan lain supaya tidak menunggu tile GB yang tidak dipakai
                self.batal.set()
                for f in list(f_unduh) + list(f_proses):
                    f.cancel()
                raise
        ukuran = self._ukuran
        self.status["tahap"] = "simpan"
        self.log(f"Menggabungkan {len(hasil_tile):,} polygon dan menulis hasil…")
        self.ukuran = ukuran or 0.0001
        self.status["hasil"] = self._tulis(hasil_tile, piksel, info, dasar, kode, tiles)
        self.log(f"Selesai dalam {(time.time() - self.status['mulai']) / 60:.1f} menit.")

    def _kumpul(self, f_unduh, f_proses, tiles, ex_p, d0, d1, kode, u, hasil_tile, piksel):
        """Tile yang selesai diunduh langsung diproses; hasil proses langsung diambil dan tile mentahnya dihapus,
        sehingga ruang disk hanya terpakai untuk beberapa tile sekaligus."""
        from concurrent.futures import FIRST_COMPLETED, wait
        self._ukuran = None
        menunggu = set(f_unduh)
        while menunggu:
            selesai, menunggu = wait(menunggu, timeout=1, return_when=FIRST_COMPLETED)
            if self.batal.is_set():
                raise Batal()
            for f in selesai:
                if f in f_unduh:
                    t = f_unduh[f]
                    path = f.result()
                    bagian = self.aoi.intersection(tiles[t][1].buffer(1e-6))
                    self.laporan(t, "proses", 0, "memproses…")
                    fp = ex_p.submit(proses_tile, str(path), bagian.wkb, d0, d1, list(kode), u["potong"])
                    f_proses[fp] = (t, path)
                    menunggu.add(fp)
                    continue
                t, path = f_proses[f]
                r = f.result()
                hasil_tile += r["fitur"]
                self._ukuran = self._ukuran or r["ukuran"]
                for k, n in r["piksel"].items():
                    piksel[k] = piksel.get(k, 0) + n
                self.laporan(t, "selesai", 1, f"{len(r['fitur']):,} polygon")
                self.log(f"Tile {t}: {len(r['fitur']):,} polygon alert")
                if not u["simpan"]:
                    Path(path).unlink(missing_ok=True)

    def _tulis(self, fitur, piksel, info, dasar, kode, tiles):
        import geopandas as gpd
        import pandas as pd
        from shapely import wkb as swkb
        K = self.P["KELUARAN"]
        nama = (K["nama"].replace("{aoi}", self.aoi_nama).replace("{awal}", self.awal.replace("-", ""))
                .replace("{akhir}", self.akhir.replace("-", "")))
        nama = "".join(c if c.isalnum() or c in "-_" else "_" for c in nama)
        folder = self.root / self.P["FOLDER"]["hasil"] / nama
        folder.mkdir(parents=True, exist_ok=True)
        ringkas = self._ringkas(piksel, dasar, kode)
        if fitur:
            g = gpd.GeoDataFrame({"gridcode": [f[1] for f in fitur], "_tepi": [f[2] for f in fitur]},
                                 geometry=[swkb.loads(f[0]) for f in fitur], crs=4326)
            # polygon yang menyentuh batas potongan/tile digabung dengan tetangganya yang bernilai sama
            tepi = g[g._tepi]
            if len(tepi):
                gab = tepi.dissolve(by="gridcode").explode(index_parts=False).reset_index()[["gridcode", "geometry"]]
                g = pd.concat([g[~g._tepi][["gridcode", "geometry"]], gab], ignore_index=True)
            else:
                g = g[["gridcode", "geometry"]]
            g = gpd.GeoDataFrame(g, geometry="geometry", crs=4326)
            g["gridcode"] = g["gridcode"].astype("int32")
            g[K["k_tanggal"]] = pd.to_datetime([dasar + timedelta(days=int(v) % 10000) for v in g.gridcode])
            g[K["k_conf"]] = [kode.get(int(v) // 10000, "unknown") for v in g.gridcode]
            if K["k_luas"]:
                g[K["k_luas"]] = (g.to_crs(6933).area / 10000).round(4)
            g = g.sort_values([K["k_tanggal"], "gridcode"]).reset_index(drop=True)
        else:
            g = None
        berkas = []
        for fmt in [x.lower() for x in K["format"]]:
            if g is None:
                break
            if fmt == "gdb":
                f = folder / f"{nama}.gdb"
                shutil.rmtree(f, ignore_errors=True)
                g.to_file(f, layer=K["fc"], driver="OpenFileGDB")
                berkas.append(f)
            elif fmt == "gpkg":
                f = folder / f"{nama}.gpkg"
                f.unlink(missing_ok=True)
                g.to_file(f, layer=K["fc"], driver="GPKG")
                berkas.append(f)
            elif fmt == "shp":
                f = folder / f"{nama}.shp"
                g2 = g.copy()
                g2[K["k_tanggal"]] = g2[K["k_tanggal"]].dt.date
                g2.to_file(f, driver="ESRI Shapefile", encoding="utf-8")
                z = folder / f"{nama}_shp.zip"
                with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zz:
                    for p in folder.glob(f"{nama}.*"):
                        if p.suffix.lower() in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
                            zz.write(p, p.name)
                berkas += [f, z]
        hari_ini = date.today().strftime("%d %B %Y")
        sitasi = (info.get("sitasi") or "UMD/GLAD and WUR, accessed through Global Forest Watch on [date]").replace("[date]", hari_ini)
        hasil = dict(folder=str(folder), berkas=[str(b) for b in berkas], jumlah=0 if g is None else len(g),
                     luas=None if g is None or not K["k_luas"] else round(float(g[K["k_luas"]].sum()), 2),
                     ringkas=ringkas, aoi=self.aoi_nama, aoi_sumber=self.aoi_sumber, awal=self.awal, akhir=self.akhir,
                     conf=list(kode.values()), tiles=list(tiles), info=info, sitasi=sitasi,
                     tanggal_ditemukan=[ringkas["awal"], ringkas["akhir"]] if ringkas["awal"] else None,
                     dibuat=datetime.now().strftime("%d %b %Y %H:%M"))
        self._keterangan(folder / f"{nama}_keterangan.txt", hasil)
        hasil["berkas"].append(str(folder / f"{nama}_keterangan.txt"))
        return hasil

    def _ringkas(self, piksel, dasar, kode):
        """Jumlah piksel dan luas per confidence dan per bulan (dari hitungan piksel, sebelum diubah ke polygon)."""
        lat = math.radians((self.aoi.bounds[1] + self.aoi.bounds[3]) / 2)
        # luas satu piksel tile GFW (ukuran piksel dari tile, derajat) di lintang tengah AOI; hanya untuk ringkasan
        u = getattr(self, "ukuran", 0.0001)
        ha = (u * 111320) * (u * 111320 * math.cos(lat)) / 10000
        per_conf = {n: dict(piksel=0, ha=0.0) for n in kode.values()}
        per_bulan, per_hari, tgl = {}, {}, []
        for v, n in piksel.items():
            c = kode.get(v // 10000)
            if c is None:
                continue
            d = dasar + timedelta(days=v % 10000)
            tgl.append(d)
            per_conf[c]["piksel"] += n
            per_conf[c]["ha"] += n * ha
            b = per_bulan.setdefault(d.strftime("%Y-%m"), {n: 0.0 for n in kode.values()})
            b[c] += n * ha
            hh = per_hari.setdefault(d.isoformat(), {n: 0.0 for n in kode.values()})
            hh[c] += n * ha
        for c in per_conf.values():
            c["ha"] = round(c["ha"], 2)
        return dict(conf=per_conf, hari=dict(sorted((k, {c: round(x, 3) for c, x in v.items()}) for k, v in per_hari.items())), bulan=dict(sorted((k, {c: round(x, 2) for c, x in v.items()}) for k, v in per_bulan.items())),
                    awal=min(tgl).isoformat() if tgl else "", akhir=max(tgl).isoformat() if tgl else "")

    def _keterangan(self, f, h):
        i = h["info"]
        b = ["KETERANGAN DATA ALERT DEFORESTASI", "",
             f"Sumber data      : {i.get('judul', '')}" + (f" ({i['subjudul']})" if i.get("subjudul") else ""),
             "Penyedia         : Global Forest Watch (GLAD-L, GLAD-S2, RADD; UMD/GLAD dan WUR)",
             f"Versi dataset    : {i.get('versi') or '-'}", f"Info dataset     : {i.get('sumber', '')}",
             f"Grid tile        : {self.P['LAYANAN']['grid']}", f"Tile dipakai     : {', '.join(h['tiles'])}",
             f"Sitasi           : {h['sitasi']}", "",
             f"AOI              : {h['aoi']} ({h['aoi_sumber']})",
             f"Periode diminta  : {h['awal']} s/d {h['akhir']}",
             f"Alert ditemukan  : {h['tanggal_ditemukan'][0]} s/d {h['tanggal_ditemukan'][1]}" if h["tanggal_ditemukan"] else "Alert ditemukan  : tidak ada",
             f"Confidence       : {', '.join(h['conf'])}", f"Jumlah polygon   : {h['jumlah']:,}",
             f"Dibuat           : {h['dibuat']}", f"Diolah dengan    : Alert Deforestasi GFW, oleh {self.P['TAMPILAN']['pembuat']}",
             "", "Ringkasan per confidence (dari jumlah piksel):"]
        for c, v in h["ringkas"]["conf"].items():
            b.append(f"  {c:<8} {v['piksel']:>12,} piksel   ~{v['ha']:>12,.2f} ha")
        b += ["", "Berkas:"] + [f"  {Path(x).name}" for x in h["berkas"]]
        f.write_text("\n".join(b) + "\n", encoding="utf-8-sig", newline="\r\n")
