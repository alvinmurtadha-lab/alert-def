"""Pengaturan.txt dan KunciAPI.txt di folder aplikasi. Dibuat otomatis bila belum ada."""
import configparser
import re
from pathlib import Path

FILE, FILE_KUNCI = "Pengaturan.txt", "KunciAPI.txt"


class PengaturanSalah(ValueError):
    pass


# (bagian, keterangan, [(tulisan, kunci, bawaan, jenis, keterangan)])
SPEK = [
    ("FOLDER", "Letak folder, relatif terhadap folder aplikasi.", [
        ("Data", "data", "data", "teks", "batas negara; file batas sendiri diletakkan di data\\negara"),
        ("Hasil", "hasil", "hasil", "teks", ""),
        ("Tile mentah", "tile", "tile_mentah", "teks", "tempat tile GFW yang diunduh"),
    ]),
    ("UNDUH", "Pengunduhan dan pemrosesan tile.", [
        ("Unduhan paralel", "paralel", 2, "bulat", "turunkan ke 1 bila server menolak"),
        ("Proses paralel", "proses", 0, "bulat", "jumlah tile yang diproses bersamaan; 0 = otomatis sesuai jumlah inti CPU"),
        ("Simpan tile mentah", "simpan", "tidak", "yatidak", "ya = tile tidak dihapus setelah diproses"),
        ("Pakai ulang tile mentah lebih muda dari (jam)", "umur", 12, "angka", "data GFW diperbarui harian; 0 = selalu unduh baru"),
        ("Batas waktu koneksi (detik)", "timeout", 600, "angka", ""),
        ("Ukuran potongan baca (piksel)", "potong", 4096, "bulat", "lebih kecil = hemat memori, sedikit lebih lambat"),
    ]),
    ("LAYANAN", "Alamat layanan GFW. Ubah hanya bila alamatnya berubah.", [
        ("Grid tile", "grid", "https://services2.arcgis.com/g8WusZB13b9OegfU/arcgis/rest/services/Integrated_deforestation_alerts/FeatureServer/0", "teks", ""),
        ("Info dataset", "dataset", "https://data-api.globalforestwatch.org/dataset/gfw_integrated_alerts", "teks", "untuk versi dan sitasi data"),
    ]),
    ("DATA ALERT", "Arti nilai piksel tile GFW Integrated Alerts: kode confidence x 10000 + jumlah hari sejak tanggal dasar.", [
        ("Tanggal dasar", "dasar", "2014-12-31", "teks", ""),
        ("Kode confidence", "kode", "2 = low, 3 = high, 4 = highest", "teks", ""),
        ("Confidence bawaan", "conf_bawaan", "low, high, highest", "daftar", "yang tercentang saat aplikasi dibuka"),
    ]),
    ("KELUARAN", "File hasil.", [
        ("Format", "format", "gdb, shp", "daftar", "gdb = File Geodatabase (ArcGIS), shp = shapefile (juga dibuat ZIP untuk MonitoringApp), gpkg = GeoPackage"),
        ("Nama file", "nama", "Alert_{aoi}_{awal}_{akhir}", "teks", "{aoi}, {awal}, {akhir} diganti otomatis"),
        ("Nama feature class", "fc", "Integrated_Alerts_Polygon", "teks", "untuk gdb dan gpkg"),
        ("Kolom tanggal", "k_tanggal", "alert_date", "teks", ""),
        ("Kolom confidence", "k_conf", "confidence", "teks", ""),
        ("Kolom luas (ha)", "k_luas", "luas_ha", "teks", "kosongkan bila tidak perlu"),
    ]),
    ("TAMPILAN", "Teks, warna, dan huruf aplikasi. Untuk mengubah lebih jauh, edit langsung file di folder tampilan (index.html, style.css, app.js).", [
        ("Pakai folder tampilan", "folder_tampilan", "ya", "yatidak", "ya = halaman dibaca dari folder tampilan di samping exe sehingga bisa diedit bebas"),
        ("Judul", "judul1", "Alert", "teks", "nama aplikasi di panel kiri (baris tebal)"),
        ("Subjudul", "judul2", "Deforestasi", "teks", "baris kecil di bawah judul"),
        ("Judul halaman", "judul_halaman", "Alert deforestasi", "teks", "judul besar sebelum proses dijalankan"),
        ("Pembuat", "pembuat", "Alvin Fauzan Murtadha", "teks", "nama di kaki halaman dan di file keterangan"),
        ("Teks kaki", "kaki", "© {tahun} {pembuat} · Data: Global Forest Watch (UMD/GLAD, WUR)", "teks", "{tahun} dan {pembuat} diganti otomatis"),
        ("Warna latar", "latar", "#1b1c1f", "warna", ""),
        ("Warna kepala", "kepala", "#232428", "warna", "bilah judul atas dan kaki"),
        ("Warna kartu", "kartu", "#24252a", "warna", ""),
        ("Warna kartu sorot", "kartu2", "#2c2d33", "warna", "kartu saat disorot dan kolom isian"),
        ("Warna garis", "garis", "#35373e", "warna", ""),
        ("Warna teks", "teks", "#e9eaed", "warna", ""),
        ("Warna teks samar", "samar", "#9aa0a9", "warna", ""),
        ("Warna aksen", "aksen", "#e8173d", "warna", "tombol utama, penanda aktif"),
        ("Warna aksen sorot", "aksen2", "#ff3558", "warna", ""),
        ("Warna hijau", "hijau", "#3fb950", "warna", "kartu ringkasan"),
        ("Warna oranye", "oranye", "#f0a020", "warna", "kartu ringkasan"),
        ("Warna low", "w_low", "#f5d76e", "warna", "confidence low di kartu dan grafik"),
        ("Warna high", "w_high", "#f39c12", "warna", ""),
        ("Warna highest", "w_highest", "#e8173d", "warna", ""),
        ("Warna total", "w_total", "#e9eaed", "warna", "garis total di grafik"),
        ("Jenis huruf", "huruf", "Inter, Segoe UI, Arial", "teks", ""),
        ("Ukuran huruf (px)", "ukuran", 14, "angka", ""),
        ("Lengkung sudut (px)", "sudut", 14, "angka", ""),
    ]),
]
_RE_CSS = re.compile(r"(?im)^[ \t]*\[CSS TAMBAHAN\][ \t]*\r?\n(.*?)(?=^[ \t]*\[[A-Za-z ]+\][ \t]*$|\Z)", re.S)


def _nilai(v):
    return f"{v:g}".replace(".", ",") if isinstance(v, (int, float)) else str(v)


def _ubah(bag, t, v, jenis):
    def salah(alasan):
        return PengaturanSalah(f"{FILE}, bagian [{bag}], baris '{t}': '{v}' {alasan}.")
    v = v.strip()
    if jenis == "angka":
        try:
            return float(v.replace(",", "."))
        except ValueError:
            raise salah("bukan angka") from None
    if jenis == "bulat":
        try:
            return int(v)
        except ValueError:
            raise salah("bukan bilangan bulat") from None
    if jenis == "warna":
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            raise salah("bukan kode warna, contoh #2a5d37")
        return v.lower()
    if jenis == "yatidak":
        if v.lower() not in ("ya", "tidak"):
            raise salah("harus ya atau tidak")
        return v.lower() == "ya"
    if jenis == "daftar":
        return [x.strip() for x in v.split(",") if x.strip()]
    return v


def bawaan():
    return {b: {k: _ubah(b, t, _nilai(v), j) for t, k, v, j, _ in isi} for b, _, isi in SPEK}


def teks_bawaan(nilai=None):
    nilai = nilai or {}
    b = ["# ================= PENGATURAN ALERT DEFORESTASI GFW =================",
         "# Ubah hanya tulisan di sebelah kanan tanda =, simpan, lalu tutup dan buka lagi aplikasinya.",
         "# Baris yang diawali # adalah keterangan. Bila ada isian yang salah, jendela hitam menyebut barisnya.",
         "# Bila bingung, hapus file ini: file baru dengan nilai bawaan dibuat otomatis.",
         f"# API key GFW (bila link unduhan perlu key baru) ada di {FILE_KUNCI}."]
    for bag, ket, isi in SPEK:
        b += ["", f"[{bag}]", f"# {ket}"]
        for t, k, v, j, kt in isi:
            if kt:
                b.append(f"# {t}: {kt}")
            b.append(f"{t} = {nilai.get(bag, {}).get(t.lower(), _nilai(v))}")
    b += ["", "[CSS TAMBAHAN]", "# CSS bebas untuk tampilan (pengguna mahir). Baris diawali '# ' adalah keterangan.",
          "# .kartu h3 { color: #2a5d37; }", ""]
    return "\n".join(b)


def baca_kunci(root):
    import os
    if os.environ.get("GFW_API_KEY"):          # GitHub Actions: dari Secret GFW_API_KEY
        return os.environ["GFW_API_KEY"].strip()
    f = Path(root) / FILE_KUNCI
    if not f.exists():
        f.write_text("# API key GFW. Kosongkan bila link unduhan dari grid GFW sudah berisi key yang berlaku.\n"
                     "# Isi bila unduhan ditolak (key kedaluwarsa). Key gratis dari akun GFW: https://www.globalforestwatch.org/my-gfw/\n"
                     "# JANGAN bagikan file ini.\nAPI KEY GFW = \n", encoding="utf-8-sig", newline="\r\n")
        return ""
    for b in f.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        if "=" in b and not b.lstrip().startswith("#"):
            return b.split("=", 1)[1].strip()
    return ""


def kode_conf(P):
    """'2 = low, 3 = high, 4 = highest' -> {2: 'low', ...}"""
    hasil = {}
    for bag in P["DATA ALERT"]["kode"].split(","):
        if "=" not in bag:
            raise PengaturanSalah(f"{FILE}, bagian [DATA ALERT], baris 'Kode confidence': tulis seperti 2 = low, 3 = high, 4 = highest.")
        k, n = bag.split("=", 1)
        try:
            hasil[int(k)] = n.strip()
        except ValueError:
            raise PengaturanSalah(f"{FILE}, bagian [DATA ALERT], baris 'Kode confidence': '{k.strip()}' bukan angka.") from None
    return hasil


def muat(root):
    root = Path(root)
    f = root / FILE
    pesan = []
    if not f.exists():
        f.write_text(teks_bawaan(), encoding="utf-8-sig", newline="\r\n")
        pesan.append(f"{FILE} dibuat dengan nilai bawaan.")
    P = bawaan()
    teks = f.read_text(encoding="utf-8-sig", errors="replace")
    lama11 = {"Judul tebal = ALERT": "Judul = Alert", "Judul tipis = DEFORESTASI": "Subjudul = Deforestasi",
              "Judul halaman = Deforestation Alert — GFW Integrated Alerts": "Judul halaman = Alert deforestasi",
              "Jenis huruf = Roboto, Segoe UI, Arial": "Jenis huruf = Inter, Segoe UI, Arial", "Lengkung sudut (px) = 8": "Lengkung sudut (px) = 14",
              "# Judul tebal: bagian judul yang tebal di kiri atas": "# Judul: nama aplikasi di panel kiri (baris tebal)",
              "# Judul tipis: lanjutan judul dengan huruf tipis": "# Subjudul: baris kecil di bawah judul",
              "# Judul halaman: judul besar di atas ringkasan": "# Judul halaman: judul besar sebelum proses dijalankan"}
    if any(k in teks for k in lama11):
        for k, v in lama11.items():
            teks = teks.replace(k, v)
        teks = re.sub(r"(?m)^Judul tebal = ", "Judul = ", teks)
        teks = re.sub(r"(?m)^Judul tipis = ", "Subjudul = ", teks)
        f.write_text(teks, encoding="utf-8-sig", newline="\r\n")
        pesan.append(f"{FILE}: isian [TAMPILAN] disesuaikan dengan desain versi 1.2.")
    if "Pakai folder tampilan" not in teks:
        # Pengaturan.txt versi 1.0: isian di luar [TAMPILAN] dipertahankan, [TAMPILAN] diganti desain baru
        lama = configparser.ConfigParser(delimiters=("=",), allow_no_value=True, interpolation=None, strict=False)
        lama.optionxform = str
        try:
            lama.read_string(_RE_CSS.sub("", teks))
            nilai = {b.upper(): {k.lower(): v for k, v in lama.items(b) if v is not None} for b in lama.sections() if b.upper() != "TAMPILAN"}
        except configparser.Error:
            nilai = {}
        (root / "Pengaturan_lama_1.0.txt").write_text(teks, encoding="utf-8-sig", newline="\r\n")
        teks = teks_bawaan(nilai)
        f.write_text(teks, encoding="utf-8-sig", newline="\r\n")
        pesan.append(f"{FILE} diperbarui ke versi 1.1 (bagian [TAMPILAN] baru; salinan lama: Pengaturan_lama_1.0.txt).")
    css, m = "", _RE_CSS.search(teks)
    if m:
        css = "\n".join(b for b in m.group(1).splitlines() if not re.match(r"\s*#(\s|$)", b)).strip()
        teks = teks[:m.start()] + teks[m.end():]
    cp = configparser.ConfigParser(delimiters=("=",), allow_no_value=True, interpolation=None, strict=False)
    cp.optionxform = str
    try:
        cp.read_string(teks)
    except configparser.Error as e:
        raise PengaturanSalah(f"{FILE} tidak bisa dibaca: {str(e).splitlines()[0]}") from None
    spek = {b: isi for b, _, isi in SPEK}
    for bag in cp.sections():
        B = bag.upper()
        if B not in spek:
            raise PengaturanSalah(f"{FILE}: bagian [{bag}] tidak dikenal. Periksa ejaannya.")
        kenal = {t.lower(): (k, j) for t, k, _, j, _ in spek[B]}
        for t, v in cp.items(bag):
            if t.lower() not in kenal or v is None:
                raise PengaturanSalah(f"{FILE}, bagian [{bag}]: baris '{t}' tidak dikenal atau tanpa tanda =.")
            k, j = kenal[t.lower()]
            P[B][k] = _ubah(B, t, v, j)
    kode_conf(P)
    salah_fmt = [x for x in P["KELUARAN"]["format"] if x.lower() not in ("gdb", "shp", "gpkg")]
    if salah_fmt or not P["KELUARAN"]["format"]:
        raise PengaturanSalah(f"{FILE}, bagian [KELUARAN], baris 'Format': pilih dari gdb, shp, gpkg.")
    return P, css, pesan
