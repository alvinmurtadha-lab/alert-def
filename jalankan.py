"""Jalankan pengambilan GFW Integrated Deforestation Alerts dari baris perintah (dipakai GitHub Actions).

Contoh: python jalankan.py --negara Indonesia --awal 2026-11-01 --akhir 2026-11-30 --conf "low, high, highest"
"""
import argparse
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from core import alert, pengaturan  # noqa: E402

BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def tgl(s):
    y, m, d = s.split("-")
    return f"{int(d)} {BULAN[int(m) - 1]} {y}"


def angka(x, d=0):
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def ringkasan_md(h):
    """Ringkasan hasil untuk halaman run GitHub Actions."""
    i, conf = h["info"], h["ringkas"]["conf"]
    b = [f"## Alert deforestasi — {h['aoi']}", "",
         f"**Periode diminta:** {tgl(h['awal'])} – {tgl(h['akhir'])}  ",
         ("**Alert ditemukan:** " + (f"{tgl(h['tanggal_ditemukan'][0])} – {tgl(h['tanggal_ditemukan'][1])}" if h["tanggal_ditemukan"] else "tidak ada alert")) + "  ",
         f"**Jumlah polygon:** {angka(h['jumlah'])}" + (f" · **Luas:** {angka(h['luas'], 2)} ha" if h["luas"] is not None else ""), "",
         "### Confidence", "", "| Confidence | Piksel | Luas (ha, perkiraan) |", "|---|---:|---:|"]
    b += [f"| {c} | {angka(v['piksel'])} | {angka(v['ha'], 2)} |" for c, v in conf.items()]
    if h["ringkas"]["bulan"]:
        kol = list(conf)
        b += ["", "### Per bulan (ha)", "", "| Bulan | " + " | ".join(kol) + " | Total |", "|---|" + "---:|" * (len(kol) + 1)]
        for bl, v in h["ringkas"]["bulan"].items():
            b.append(f"| {BULAN[int(bl[5:]) - 1]} {bl[:4]} | " + " | ".join(angka(v[c], 1) for c in kol) + f" | **{angka(sum(v.values()), 1)}** |")
    b += ["", "### Sumber data", "",
          f"- **Dataset:** {i.get('judul', '')}" + (f" ({i['subjudul']})" if i.get("subjudul") else ""),
          "- **Penyedia:** Global Forest Watch — GLAD-L, GLAD-S2 (UMD/GLAD), RADD (WUR)",
          f"- **Versi dataset:** {i.get('versi') or '-'}",
          f"- **Tile GFW:** {', '.join(h['tiles'])}",
          f"- **Batas area:** {h['aoi_sumber']}",
          f"- **Sitasi:** {h['sitasi']}", "",
          "Hasil (gdb, shp, keterangan) ada di bagian **Artifacts** di bawah halaman ini."]
    return "\n".join(b)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--negara", default="")
    a.add_argument("--aoi", default="", help="nama file di folder aoi/ (opsional, menggantikan --negara)")
    a.add_argument("--awal", required=True)
    a.add_argument("--akhir", required=True)
    a.add_argument("--conf", default="low, high, highest")
    o = a.parse_args()

    P, _, pesan = pengaturan.muat(ROOT)
    for m in pesan:
        print("Catatan:", m)
    data = ROOT / P["FOLDER"]["data"]
    if o.aoi.strip():
        f = ROOT / "aoi" / o.aoi.strip()
        if not f.exists():
            sys.exit(f"File AOI '{o.aoi}' tidak ada di folder aoi/.")
        aoi, nama, sumber = alert.aoi_unggah(f.read_bytes(), f.name), f.stem, f"AOI khusus: aoi/{f.name}"
    else:
        if not o.negara.strip():
            sys.exit("Pilih negara.")
        nama = o.negara.strip()
        aoi, sumber = alert.aoi_negara(data, nama)
    conf = [c.strip() for c in o.conf.split(",") if c.strip()]
    print(f"AOI: {nama} ({sumber})\nPeriode: {o.awal} s/d {o.akhir}\nConfidence: {', '.join(conf)}", flush=True)

    t = alert.Tugas(P, ROOT, pengaturan.baca_kunci(ROOT), aoi, nama, sumber, o.awal, o.akhir, conf)
    t.jalan()
    if t.status["galat"]:
        sys.exit("GAGAL: " + t.status["galat"])
    h = t.status["hasil"]
    folder = Path(h["folder"])
    # satu ZIP berisi gdb, shp, dan keterangan supaya mudah diunduh dari Artifacts
    z = ROOT / "keluaran" / f"{folder.name}.zip"
    z.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zz:
        for p in folder.rglob("*"):
            if p.is_file() and not p.name.endswith("_shp.zip"):
                zz.write(p, p.relative_to(folder.parent))
    md = ringkasan_md(h)
    print(md)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(md + "\n")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"nama={folder.name}\n")


if __name__ == "__main__":
    main()
