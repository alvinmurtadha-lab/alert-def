# Alert Deforestasi GFW

Mengambil **GFW Integrated Deforestation Alerts** (GLAD-L, GLAD-S2, RADD) untuk satu negara dan periode,
lalu menghasilkan File Geodatabase, shapefile, dan keterangan sumber data. Semua proses berjalan di GitHub,
tanpa ArcGIS dan tanpa memasang apa pun di laptop.

Dibuat oleh Alvin Fauzan Murtadha.

## Cara pakai

1. Buka tab **Actions** di repo ini.
2. Di kiri, pilih **Ambil Alert Deforestasi GFW**.
3. Klik tombol **Run workflow** di kanan, lalu isi:
   - **Negara**
   - **Tanggal mulai** dan **Tanggal akhir**, format `YYYY-MM-DD` (contoh `2026-11-01` dan `2026-11-30`)
   - **Confidence**
   - Kolom terakhir dibiarkan kosong.
4. Klik **Run workflow** (hijau). Proses muncul di daftar; tunggu sampai bertanda centang hijau.
   Seluruh Indonesia bisa memakan waktu cukup lama karena tile GFW berukuran besar.
5. Klik nama proses itu. Ringkasan hasil tampil di halaman: sumber data, periode, jumlah polygon, luas per confidence, dan per bulan.
6. Di bagian **Artifacts** paling bawah, klik nama hasil untuk mengunduh ZIP. Isinya:
   - `.gdb` File Geodatabase (feature class `Integrated_Alerts_Polygon`)
   - `.shp` shapefile
   - `_keterangan.txt` sumber data, periode, confidence, sitasi

Hasil tersimpan 30 hari di GitHub. Simpan ZIP-nya bila masih diperlukan.

Bila proses gagal (tanda silang merah), klik prosesnya lalu buka langkah yang merah untuk melihat pesannya.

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
