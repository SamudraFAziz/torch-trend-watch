# Aturan Laporan Torch Trend Watch

Cara bot memilih produk untuk setiap bagian laporan Telegram dan PDF.
Sumber aturan: `skill/marketplace-trend-watch/scripts/trends.py` (perhitungan),
`data/watchlist.json` (kata kunci, platform, rentang harga) dan
`skill/marketplace-trend-watch/SKILL.md` (cara AI menulis laporan).
Kalau salah satu file itu diubah, perbarui juga dokumen ini.

## Dasar: data yang dikumpulkan setiap hari

- **12 kata kunci kategori**: tas selempang, tas ransel, waist bag, tas travel, tote bag,
  travel pouch, tas umroh, packing cube, tas lipat, tas laptop, sling bag pria, tas haji.
  Masing-masing dicari di **Shopee, TikTok Shop, dan Tokopedia** (36 pencarian). Tokopedia
  ikut mulai 31 Des 2026. Produk yang juga ditemukan di TikTok hari itu hanya tampil sekali,
  dengan angka TikTok; penjualan keduanya tidak dijumlahkan. Lazada dihentikan
  28 Des 2026 karena hanya 1–3 produknya per hari yang lolos aturan laporan.
- **6 kata kunci merek**: tas torch, tas eiger, tas arei, tas bodypack, tas exsport, tas bagsmart.
  Masing-masing dicari di **Shopee dan TikTok** (12 pencarian).
- **9 kata kunci kategori lain**: kaos polos, dompet, sarung tangan riding, sarung tangan sport,
  sandal pria, sarung pria, perlengkapan umroh, jam tangan, gantungan kunci multifungsi. Masing-masing dicari di **Shopee dan
  TikTok** (18 pencarian), paling akhir, jadi pantauan tas tidak terganggu.
- Total **66 pencarian per hari**. Setiap pencarian mengambil 20 produk teratas (urutan
  terlaris; di Tokopedia urutan "Paling Sesuai") dan memakai sekitar 1 unit Datapinter. Kuotanya 100 unit per hari, dan bot
  dibatasi maksimal 70 pencarian, ditambah maksimal 12 untuk link Tokopedia
  dan maksimal 15 untuk mengulang pencarian yang gagal atau kosong (sekali, di akhir).
- Semua produk yang ditemukan disimpan sebagai **snapshot** hari itu. Angka utama yang
  dipakai adalah **"terjual 30 hari"**, yaitu perkiraan dari marketplace.
- **Rentang harga utama: Rp50.000 – Rp1.500.000.** Ini segmen pesaing langsung Torch.
- **Tiga kelas harga** di dalam rentang itu: **<100rb**, **100–200rb**, **200rb–1,5jt**.
  Setiap produk di bagian utama dan di Kenaikan terbesar (mingguan) diberi label kelasnya
  setelah harga, misalnya "Shopee · Rp92.500 · <100rb". Label ini hanya keterangan:
  daftar produknya tetap satu, tidak dipecah per kelas.

## 🔑 Ringkasan hari ini

Ditulis oleh AI. Isinya 2–3 pola yang layak ditindaklanjuti, misalnya beberapa produk
sejenis naik bersamaan, produk yang sama laris di beberapa platform, atau tema
Haji/Umroh. Boleh mengambil dari semua bagian, termasuk produk di luar rentang harga.

## 🚀 Naik Cepat

Produk yang penjualannya **sedang berakselerasi**. Semua syarat ini harus terpenuhi:

1. Produknya sudah pernah tercatat sebelumnya, dan muncul di data hari ini.
2. Angka terjual 30 hari **naik di dua snapshot terakhir berturut-turut**, jadi minimal
   ada 3 snapshot.
3. Dibandingkan snapshot tertua dalam 7 hari terakhir (yang jaraknya minimal 2 hari),
   kenaikannya **minimal +30 terjual**.
4. Kecepatan jual sekarang **minimal 1,5x** dari kecepatan sebelumnya.
   Contoh: dulu 900 terjual/30 hari = 30/hari, lalu dalam 5 hari naik 100 terjual =
   +20/hari. Kecepatan sekarang 50/hari, yaitu 1,7x, jadi lolos.
5. Harganya di dalam rentang Rp50rb–1,5jt.

Diurutkan dari rasio kenaikan tertinggi. Di Telegram ditampilkan **maksimal 5**.

Kalau ada hari yang datanya tidak terkumpul (misalnya PC kantor mati), syarat
"naik dua kali berturut-turut" jadi lebih sulit terpenuhi selama beberapa hari.

## 🆕 Baru di Hasil Pencarian

Produk yang **pertama kali muncul** di hasil pencarian. Syaratnya:

1. Belum pernah tercatat di snapshot mana pun sebelumnya.
2. Kata kunci dan platform tempat produk itu ditemukan **sudah dipantau sebelum hari
   ini**. Jadi kalau ada kata kunci baru ditambahkan, semua hasilnya tidak tiba-tiba
   dianggap "baru".
3. **Minimal 300 terjual** dalam 30 hari terakhir.
4. Harga di dalam rentang.
5. Riwayat datanya minimal 2 hari.

Diurutkan dari penjualan 30 hari tertinggi. Ditampilkan **maksimal 3**.

## 🌱 Baru & Laris

Produk yang **masih baru tapi sudah laku**:

1. **Minimal 300 terjual** dalam 30 hari terakhir, **dan** salah satu dari:
   - dirilis **paling lama 180 hari** (sekitar 6 bulan) lalu, atau
   - **minimal 20% dari total penjualan sepanjang masa** terjadi dalam 30 hari terakhir
     (lonjakan baru).
2. Harga di dalam rentang.

Ditampilkan **maksimal 3**. Bagian ini bisa terisi sejak hari pertama, karena tidak
butuh riwayat. Karena hasil pencarian diurutkan dari yang terlaris dan didominasi
produk lama yang sudah mapan, bagian ini sering kosong.

## 📡 Sinyal Tren (di luar Rp50rb–1,5jt)

Produk yang **lolos aturan salah satu dari tiga bagian di atas, tapi harganya di luar
rentang**. Contohnya souvenir Rp1.000 atau pouch Rp500. Script mengambil 2 teratas dari
tiap bagian, dan Telegram menampilkan **maksimal 4**.

Gunanya sebagai **petunjuk jenis produk yang sedang naik**, bukan patokan harga.

## 🏷️ Pantauan Merek

Untuk tiap merek (Torch, Eiger, Arei, Bodypack, Exsport, Bagsmart), **semua harga** dihitung,
tanpa filter rentang:

1. Hanya produk yang **judulnya menyebut nama merek**. Marketplace sering menampilkan
   merek lain di hasil pencarian "tas torch".
2. **Produk palsu atau merek lain dibuang**:
   - judulnya mengandung kata *kw, bukan ori, non ori, replika, replica, mirip,
     grade ori, ori grade, super copy*, atau
   - harganya di bawah **20% dari median harga merek itu**, atau di bawah **Rp30.000**.
3. Diurutkan dari terjual 30 hari, lalu Telegram menampilkan **1 produk terlaris per
   merek**.
4. Tanda **📈 rasio** muncul kalau produk itu memenuhi aturan Naik Cepat.
5. Kalau tidak ada produk yang lolos, ditulis "(tidak ada hasil)".

Kalau banyak produk "Torch" yang dibuang karena dianggap palsu, AI menyebutkannya di
Ringkasan, karena itu berarti ada yang menjual tas lain dengan nama Torch.

## 🧺 Kategori Lain

Produk di luar tas, permintaan tim 28 Des 2026. Bagiannya terpisah supaya penjualan kaos
atau sandal yang jauh lebih besar tidak menggeser produk tas.

1. Harga **mulai Rp5.000**, tanpa batas atas. Yang lebih murah biasanya kemasan atau harga varian.
2. Di PDF, **setiap kategori punya bagian sendiri**: 🚀 Naik Cepat, 🆕 Baru di Hasil Pencarian,
   🌱 Baru & Laris (aturannya sama dengan tas), dan 🏆 Terlaris (penjualan 30 hari tertinggi dari
   sisanya). Maksimal **3 produk per bagian**, dan satu produk hanya muncul sekali.
   Arti tiap bagian ditulis di PDF (`SECTION_MEANING` di `weekly_pdf.py`): ubah juga di sana kalau aturannya berubah.
   Kartunya sama dengan kartu tas, tanpa baris 💡 dan 🎯 (keduanya ditulis AI, hanya untuk tas).
3. Telegram menampilkan **satu produk per kategori**, semua kategori setiap hari. Yang dipilih
   adalah produk teratas dari bagian pertama yang ada isinya, dengan tanda bagiannya di depan
   (🚀 → 🆕 → 🌱 → 🏆). Produk yang jelas salah kategori dilewati.
   "(belum dicari hari ini)" berarti pencariannya gagal atau belum jalan, bukan produknya tidak laku.
4. **Sarung tangan hanya riding dan sport** (permintaan tim 30 Des 2026). Sarung tangan kerja, dapur,
   dan medis dibuang, kecuali judulnya juga menyebut riding atau olahraga. **Jenis terlaris** (gym,
   sepeda, lari, dan lain-lain) dihitung dari kata yang pertama disebut di judul, jadi ini perkiraan.
5. Produk yang juga ditemukan lewat kata kunci tas tetap ikut bagian tas.

## Aturan umum

- **Satu produk hanya muncul sekali**, dengan urutan prioritas Naik Cepat → Baru di
  Hasil Pencarian → Baru & Laris → Sinyal Tren. Pantauan Merek pengecualian dan boleh
  mengulang.
- Kalau sebuah bagian kosong, ditulis "(belum ada hari ini)".
- **Footer:** jumlah produk · unit Datapinter terpakai hari ini · error (atau
  "tanpa error"). Laporan ulang di hari yang sama tetap menyebut pencarian yang gagal pagi itu.
- Kalau ada peringatan login Datapinter, peringatan itu ditaruh paling atas, tepat di
  bawah judul.

## 📅 Ringkasan Mingguan (setiap Senin)

Data hari ini dibandingkan dengan **snapshot tertua dalam 7 hari terakhir** yang memuat
produk yang sama:

- **Kategori:** total terjual 30 hari per kata kunci, dihitung **hanya dari produk yang
  muncul di kedua tanggal**. Dengan begitu persentasenya mencerminkan perubahan penjualan
  sungguhan, bukan perubahan daftar hasil pencarian. Ditambah median harga dan rentang
  harga tengah (50% produk di tengah, hanya yang ada di rentang Rp50rb–1,5jt).
  Kategori dihitung "naik" kalau naik minimal 0,5%.
- **Merek:** sama, tapi hanya produk bermerek asli (aturan dari Pantauan Merek).
- **Kategori lain:** cara hitung sama, di daftar terpisah, dan tidak ikut Kenaikan terbesar.
- **Kenaikan terbesar:** produk di dalam rentang harga dengan **+30 terjual/30 hari
  atau lebih**. Telegram menampilkan 3 teratas, PDF menampilkan 10 teratas.

## PDF

- **Senin:** PDF mingguan lengkap. Isinya laporan chat hari itu, lalu kartu angka,
  grafik penjualan per kategori, tabel kategori, kenaikan terbesar, pantauan merek, dan
  temuan serta tindak lanjut dari AI.
- **Hari lain:** PDF harian berisi laporan chat hari itu dalam format rapi (kartu
  produk, link bisa diklik).

## Catatan

Semua angka "terjual 30 hari" berasal dari perkiraan marketplace. Gunakan sebagai
sinyal, bukan angka pasti.
