"""Batas provinsi dan kabupaten/kota (Indonesia, Malaysia) dari geoBoundaries (gbOpen).

Diunduh saat dibutuhkan dari API geoBoundaries lalu disimpan di folder data/adm. ADM1 = provinsi/negeri,
ADM2 = kabupaten-kota/daerah. Induk (provinsi) tiap kabupaten ditentukan dari letaknya di dalam ADM1.
"""
import difflib
import json
import re
import urllib.request
from pathlib import Path

API = "https://www.geoboundaries.org/api/current/gbOpen/{iso}/{lvl}/"
ISO = {"indonesia": "IDN", "malaysia": "MYS"}
UA = "AlertGFW/1.0"


def _ambil(url, timeout=300):
    r = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(r, timeout=timeout) as f:
        return f.read()


def _unduh(iso, lvl, folder, log=print):
    folder.mkdir(parents=True, exist_ok=True)
    f, meta = folder / f"gb_{iso}_{lvl}.geojson", folder / f"gb_{iso}_{lvl}.json"
    if not f.exists() or not meta.exists():
        log(f"Mengunduh batas {lvl} {iso} dari geoBoundaries…")
        try:
            m = json.loads(_ambil(API.format(iso=iso, lvl=lvl), 60))
            data = _ambil(m["gjDownloadURL"])
        except (OSError, ValueError, KeyError) as e:
            raise RuntimeError(f"Batas {lvl} {iso} tidak bisa diunduh dari geoBoundaries ({getattr(e, 'reason', e)}).") from None
        f.write_bytes(data)
        meta.write_text(json.dumps({k: m.get(k, "") for k in ("boundarySource", "boundaryLicense", "boundaryYearRepresented")}), encoding="utf-8")
    return f, json.loads(meta.read_text(encoding="utf-8"))


def _norm(s):
    s = re.sub(r"[^a-z0-9 ]+", " ", str(s).lower())
    return re.sub(r"\s+", " ", s).strip()


_AWALAN = r"^(provinsi|propinsi|prov|negeri|kabupaten|kab|kota administrasi|kota adm|kota|daerah|district)\s+"


def _inti(s):
    return re.sub(_AWALAN, "", _norm(s))


def _cocok(teks, nama, jenis):
    """Cari satu nama (teks pengguna) di daftar nama. -> indeks, atau ValueError dengan saran."""
    t, ti = _norm(teks), _inti(teks)
    persis = [i for i, n in enumerate(nama) if _norm(n) == t]
    if len(persis) == 1:
        return persis[0]
    inti = [i for i, n in enumerate(nama) if _inti(n) == ti]
    if len(inti) > 1 and t.startswith("kota "):
        inti = [i for i in inti if _norm(nama[i]).startswith("kota")] or inti
    elif len(inti) > 1 and re.match(r"^(kabupaten|kab) ", t):
        inti = [i for i in inti if not _norm(nama[i]).startswith("kota")] or inti
    if len(inti) == 1:
        return inti[0]
    if len(inti) > 1:
        raise ValueError(f"{jenis} '{teks}' lebih dari satu: {', '.join(nama[i] for i in inti)}. Tulis lebih lengkap "
                         "(mis. dengan 'Kota' atau 'Kabupaten') atau isi juga provinsinya.")
    saran = difflib.get_close_matches(ti, [_inti(n) for n in nama], n=6, cutoff=0.6)
    saran = [n for n in nama if _inti(n) in saran][:6]
    raise ValueError(f"{jenis} '{teks}' tidak ditemukan." + (f" Mungkin maksudnya: {', '.join(saran)}." if saran else ""))


def _daftar(teks):
    return [x.strip() for x in re.split(r"[,;\n]", teks or "") if x.strip()]


def aoi(negara, provinsi, kabupaten, folder, log=print):
    """-> (geometri lon/lat, nama AOI, keterangan sumber). provinsi/kabupaten boleh beberapa, dipisah koma."""
    import geopandas as gpd
    iso = ISO.get(_norm(negara))
    if not iso:
        raise ValueError("Pilihan provinsi/kabupaten hanya tersedia untuk Indonesia dan Malaysia.")
    f1, m1 = _unduh(iso, "ADM1", Path(folder), log)
    g1 = gpd.read_file(f1).to_crs(4326)
    nama1 = g1["shapeName"].astype(str).tolist()
    prov = [_cocok(p, nama1, "Provinsi") for p in _daftar(provinsi)]
    kab = _daftar(kabupaten)
    if not kab:
        if not prov:
            raise ValueError("Isi provinsi atau kabupaten.")
        pilih = g1.iloc[prov]
        nama = ", ".join(pilih.shapeName)
        m = m1
    else:
        f2, m = _unduh(iso, "ADM2", Path(folder), log)
        g2 = gpd.read_file(f2).to_crs(4326)
        # provinsi induk tiap kabupaten dari letak titik di dalamnya
        titik = gpd.GeoDataFrame(geometry=g2.geometry.representative_point(), crs=4326)
        induk = gpd.sjoin(titik, g1[["shapeName", "geometry"]].rename(columns={"shapeName": "_prov"}), how="left", predicate="within")
        g2["_prov"] = induk.groupby(level=0)["_prov"].first()
        if prov:
            g2 = g2[g2["_prov"].isin([nama1[i] for i in prov])].reset_index(drop=True)
            if g2.empty:
                raise ValueError("Tidak ada kabupaten/kota di provinsi itu.")
        nama2 = g2["shapeName"].astype(str).tolist()
        pilih = g2.iloc[[_cocok(k, nama2, "Kabupaten/kota") for k in kab]]
        nama = ", ".join(pilih.shapeName)
    sumber = (f"geoBoundaries gbOpen ({m.get('boundarySource', '')}, {m.get('boundaryYearRepresented', '')}); "
              f"lisensi {m.get('boundaryLicense', '')}")
    geom = pilih.geometry.make_valid().union_all()
    return geom, f"{negara} - {nama}" if len(nama) < 80 else f"{negara} - {len(pilih)} wilayah", sumber
