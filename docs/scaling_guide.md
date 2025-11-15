# Panduan Scaling: Menjalankan Aplikasi di Banyak VPS

Ya, sangat mungkin untuk menjalankan aplikasi ini di 5 VPS untuk mendistribusikan beban kerja pemrosesan video. Arsitektur yang digunakan (Flask + Celery) memang dirancang untuk bisa di-scale seperti ini.

Konsep utamanya adalah memisahkan antara *web server* (yang melayani antarmuka pengguna) dan *worker server* (yang melakukan pekerjaan berat memproses video).

## Arsitektur yang Direkomendasikan

Anda akan memiliki 1 "Master" VPS dan 4 "Worker" VPS.

-   **1 x Master VPS**:
    -   Menjalankan aplikasi web Flask (via Gunicorn).
    -   Menjalankan Nginx sebagai reverse proxy.
    -   Menjalankan database (SQLite atau PostgreSQL).
    -   Menjalankan **Redis Server** sebagai pusat antrian tugas (message broker).
-   **4 x Worker VPS**:
    -   Hanya menjalankan **Celery Worker**.
    -   Tidak perlu menjalankan Flask atau Nginx.
    -   Semua worker ini akan terhubung ke Redis Server di Master VPS.

Beban kerja pemrosesan video akan **secara otomatis didistribusikan** oleh Celery ke worker mana pun yang sedang tidak sibuk di antara 4 VPS tersebut.

---

## Tantangan Utama: Shared Storage (Penyimpanan Bersama)

Tantangan terbesar dalam setup ini adalah memastikan semua VPS (Master dan Worker) memiliki akses ke direktori file yang sama. Saat Anda mengunggah video ke Master VPS, worker di VPS lain harus bisa membaca file tersebut untuk diproses.

Solusi paling umum untuk ini adalah **NFS (Network File System)**.

### Konsep NFS:
1.  **NFS Server (di Master VPS)**: Anda akan "membagikan" (share) direktori tempat file-file video disimpan (misalnya, `.../flask-video-editor/instance/uploads/` dan `.../flask-video-editor/instance/processed/`).
2.  **NFS Client (di 4 Worker VPS)**: Anda akan "me-mount" (memasang) direktori yang dibagikan dari Master VPS ke path yang sama persis di setiap Worker VPS.

Hasilnya, ketika Worker 1 membaca file di `/home/user/your-repo/instance/uploads/video.mp4`, ia sebenarnya sedang membaca file yang ada di Master VPS.

---

## Langkah-langkah Implementasi (Garis Besar)

Ini adalah panduan tingkat tinggi. Setiap langkah memerlukan konfigurasi detail.

### 1. Di Master VPS

1.  **Ikuti Panduan Deployment**: Lakukan semua langkah di `deployment_guide.md` untuk menjalankan Nginx, Gunicorn, Redis, dan aplikasi Flask.
2.  **Konfigurasi Redis untuk Akses Jarak Jauh**:
    -   Edit file `/etc/redis/redis.conf`.
    -   Ubah `bind 127.0.0.1` menjadi `bind 0.0.0.0`.
    -   Atur password dengan `requirepass your_strong_password`.
    -   Restart Redis: `sudo systemctl restart redis-server`.
    -   **PENTING**: Konfigurasi firewall (misalnya `ufw`) untuk hanya mengizinkan koneksi ke port Redis (6379) dari IP address Worker VPS Anda.
        ```bash
        sudo ufw allow from <worker1_ip> to any port 6379
        sudo ufw allow from <worker2_ip> to any port 6379
        # ...dan seterusnya
        ```
3.  **Setup NFS Server**:
    -   Instal server NFS: `sudo apt install nfs-kernel-server`.
    -   Buat entri di `/etc/exports` untuk membagikan direktori `instance` Anda. Contoh:
        ```
        /home/your_user/your_repo/instance    <worker1_ip>(rw,sync,no_subtree_check) <worker2_ip>(rw,sync,no_subtree_check) ...
        ```
    -   Restart server NFS: `sudo systemctl restart nfs-kernel-server`.

### 2. Di setiap Worker VPS (4 VPS lainnya)

1.  **Setup Awal**: Lakukan langkah 2, 3, dan 4 dari `deployment_guide.md` (instalasi software, clone repo, setup venv). Anda **tidak perlu** menginstal Nginx.
2.  **Konfigurasi Aplikasi (`.env`)**:
    -   Buat file `.env` sama seperti di master.
    -   **PENTING**: Ubah URL Celery untuk menunjuk ke Master VPS.
        ```
        CELERY_BROKER_URL=redis://:your_strong_password@<master_vps_ip>:6379/0
        CELERY_RESULT_BACKEND=redis://:your_strong_password@<master_vps_ip>:6379/1
        ```
3.  **Setup NFS Client**:
    -   Instal client NFS: `sudo apt install nfs-common`.
    -   Buat direktori mount yang **path-nya sama persis** dengan di master: `mkdir -p /home/your_user/your_repo/instance`.
    -   Mount direktori dari master: `sudo mount <master_vps_ip>:/home/your_user/your_repo/instance /home/your_user/your_repo/instance`.
    -   Untuk membuatnya permanen, tambahkan entri ke `/etc/fstab`.
4.  **Jalankan Celery Worker**:
    -   Gunakan `systemd` seperti di `deployment_guide.md` untuk menjalankan **hanya** `celery_worker.service`. Anda tidak perlu `yourapp.service` (Gunicorn).

---

## Kesimpulan

Dengan arsitektur ini, aplikasi web Anda berjalan di satu server, tetapi pekerjaan berat pemrosesan video didistribusikan ke 4 server lainnya, memungkinkan Anda memproses hingga 4 video (atau lebih, tergantung konkurensi) secara paralel.
