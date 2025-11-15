# Konfigurasi Celery untuk Multi-User (Resource-Friendly)

Dokumen ini menjelaskan cara mengonfigurasi Celery untuk menangani pekerjaan dari banyak pengguna secara bersamaan, tanpa saling menunggu, dengan penggunaan sumber daya yang efisien.

## Fitur Utama

1. **Antrian Prioritas Pengguna**: Pekerjaan dirutekan ke antrian berbeda berdasarkan prioritas pengguna
2. **Konkurensi Paralel**: Beberapa worker berjalan secara paralel untuk memproses pekerjaan dari antrian berbeda
3. **Isolasi Pekerjaan**: Pekerjaan dari satu pengguna tidak akan memblokir pekerjaan pengguna lain

## Struktur Antrian

Sistem menggunakan beberapa antrian untuk memisahkan pekerjaan berdasarkan prioritas:

- `cpu_intensive`: Untuk pekerjaan yang membutuhkan banyak CPU
- `user_priority_high`: Untuk pengguna dengan prioritas tinggi
- `user_priority_normal`: Untuk pengguna dengan prioritas normal (default)
- `user_priority_low`: Untuk pengguna dengan prioritas rendah
- `default`: Untuk pekerjaan umum lainnya

## Cara Menjalankan Worker

Untuk menjalankan worker Celery dengan konfigurasi multi-user yang hemat sumber daya, gunakan script `run_celery_workers.py`:

```bash
python run_celery_workers.py
```

Opsi yang tersedia:

- `--concurrency`: Jumlah proses worker per worker (default: 2 atau jumlah core CPU, mana yang lebih kecil)
- `--loglevel`: Level logging (default: INFO)
- `--worker-count`: Jumlah instance worker yang akan dijalankan (default: 2)

Contoh:

```bash
# Jalankan dengan 2 proses per worker
python run_celery_workers.py --concurrency 2

# Jalankan dengan level logging DEBUG
python run_celery_workers.py --loglevel DEBUG

# Jalankan hanya 2 worker
python run_celery_workers.py --worker-count 2
```

## Mengatur Prioritas Pengguna

Setiap pengguna memiliki level prioritas yang dapat diatur melalui panel admin:

1. `high`: Pengguna prioritas tinggi (pekerjaan diproses lebih dulu)
2. `normal`: Pengguna prioritas normal (default)
3. `low`: Pengguna prioritas rendah (pekerjaan diproses setelah yang lain)

Untuk mengubah prioritas pengguna:

1. Login sebagai admin
2. Buka halaman manajemen pengguna
3. Edit pengguna dan pilih level prioritas yang diinginkan
4. Simpan perubahan

## Cara Kerja

1. Ketika pengguna mengirimkan pekerjaan, sistem memeriksa level prioritas pengguna
2. Pekerjaan dikirim ke antrian yang sesuai berdasarkan prioritas
3. Worker yang berdedikasi untuk antrian tersebut akan memproses pekerjaan
4. Pekerjaan dari pengguna berbeda dapat berjalan secara paralel di worker berbeda

## Pemantauan

Untuk memantau status pekerjaan dan antrian:

```bash
# Melihat status antrian
celery -A editor_app.celery_app inspect active_queues

# Melihat pekerjaan yang sedang berjalan
celery -A editor_app.celery_app inspect active

# Melihat statistik worker
celery -A editor_app.celery_app inspect stats
```

## Pengaturan Lanjutan

Untuk penyesuaian lebih lanjut, Anda dapat mengedit file-file berikut:

- `editor_app/celery_app.py`: Konfigurasi utama Celery
- `editor_app/task_router.py`: Logika routing tugas
- `run_celery_workers.py`: Konfigurasi worker

### Optimasi untuk Sistem dengan Sumber Daya Terbatas

Konfigurasi saat ini telah dioptimalkan untuk sistem dengan sumber daya terbatas:

1. Hanya menggunakan 2 worker instance (bukan 4)
2. Membatasi konkurensi menjadi 2 proses per worker
3. Membatasi rate limit menjadi 4 tugas per menit (bukan 10)
4. Menggabungkan beberapa antrian ke worker yang sama untuk mengurangi overhead

Jika sistem Anda mengalami lag atau error, Anda dapat mengurangi lebih lanjut:

```bash
# Jalankan dengan konkurensi minimal
python run_celery_workers.py --concurrency 1 --worker-count 1
```

## Troubleshooting

Jika pekerjaan tidak diproses dengan benar:

1. Pastikan semua worker berjalan (`ps aux | grep celery`)
2. Periksa log untuk error
3. Pastikan Redis broker berjalan (`redis-cli ping`)
4. Periksa apakah pekerjaan masuk ke antrian yang benar (`celery -A editor_app.celery_app inspect active_queues`)