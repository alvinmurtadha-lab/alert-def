# Alert Deforestasi GFW

Mengambil **GFW Integrated Deforestation Alerts** (GLAD-L, GLAD-S2, RADD) untuk satu negara, provinsi, atau kabupaten/kota dan periode,
lalu menghasilkan File Geodatabase, shapefile, dan keterangan sumber data. Semua proses berjalan di GitHub,
tanpa ArcGIS dan tanpa memasang apa pun di laptop.

Dibuat oleh Alvin Fauzan Murtadha.

## Cara pakai (paling mudah: lewat Issue)

1. Buka tab **Issues**, klik **New issue**, lalu pilih **Ambil Alert Deforestasi**.
2. Isi formulir:
   - **Negara**
   - **Provinsi / Negeri** dan **Kabupaten/Kota / Daerah** (opsional, hanya Indonesia dan Malaysia). Kosongkan
     keduanya untuk seluruh negara. Boleh beberapa nama dipisah koma, misalnya `Ketapang, Kayong Utara`.
     Untuk kota tulis `Kota ...` (mis. `Kota Bandung`; `Bandung` saja berarti Kabupaten Bandung).
     Bila nama salah ketik, balasan menampilkan saran nama yang benar.
   - **Periode**: *Bulan lalu* (paling sering untuk laporan bulanan), *Bulan ini sampai kemarin*, atau *Isi tanggal manual*
   - **Tanggal mulai / akhir**: hanya bila memilih *Isi tanggal manual*, format `YYYY-MM-DD`
   - **Confidence**
3. Klik **Create** (atau **Submit new issue**).
4. Tunggu. Dalam beberapa detik muncul balasan "sedang diproses". Setelah selesai, hasil dibalas di issue yang sama
   dan Anda mendapat **notifikasi email**: ringkasan luas per confidence, per bulan, sumber data, dan tombol
   **Unduh hasil** (ZIP berisi `.gdb`, `.shp`, `_keterangan.txt`). Issue lalu ditutup otomatis.
5. Bila gagal, balasan menjelaskan sebabnya (misalnya format tanggal salah). Buat permintaan baru dengan isian yang benar.

Hasil bisa diunduh selama 30 hari. Semua permintaan sebelumnya bisa dilihat di tab Issues (termasuk yang sudah ditutup).

## Cara lain: tombol Run workflow

Tab **Actions** → **Ambil Alert Deforestasi GFW** → **Run workflow** → isi kolom yang sama (kolom terakhir dibiarkan
kosong) → **Run workflow**. Ringkasan dan file hasil (**Artifacts**) ada di halaman proses setelah bertanda centang hijau.

## Kolom hasil

| Kolom | Isi |
|---|---|
| `gridcode` | kode asli GFW (confidence × 10000 + hari sejak 31 Des 2014) |
| `alert_date` | tanggal alert |
| `confidence` | low / high / highest |
| `luas_ha` | luas polygon (ha) |

## Sumber data

UMD/GLAD and WUR, accessed through Global Forest Watch. Batas negara: Natural Earth 1:10m, kecuali negara yang
batasnya disediakan sendiri di Release `data-batas`.
Batas provinsi dan kabupaten/kota: geoBoundaries gbOpen (Indonesia: BPS/OCHA; lisensi CC BY 3.0 IGO).
