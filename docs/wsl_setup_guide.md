# Panduan Menjalankan Aplikasi di Windows menggunakan WSL

Panduan ini menjelaskan cara menjalankan aplikasi ini di lingkungan pengembangan pada Windows menggunakan Windows Subsystem for Linux (WSL). Ini adalah cara yang sangat direkomendasikan untuk developer di Windows karena menggabungkan kemudahan Windows dengan kekuatan lingkungan Linux.

## 1. Prasyarat

-   Windows 10 atau 11.
-   **WSL 2 terinstal**. Jika belum, buka PowerShell sebagai Administrator dan jalankan `wsl --install`. Ini akan menginstal WSL dan Ubuntu secara default.
-   **Windows Terminal** sangat direkomendasikan untuk pengalaman terbaik. Anda bisa menginstalnya dari Microsoft Store.

---

## 2. Pengaturan Awal Lingkungan WSL

Buka Windows Terminal dengan profil Ubuntu Anda. Jalankan perintah berikut untuk memastikan semuanya ter-update dan menginstal perangkat lunak yang dibutuhkan.

```bash
# 1. Perbarui daftar paket dan upgrade sistem Ubuntu Anda
sudo apt update && sudo apt upgrade -y

# 2. Instal perangkat lunak yang dibutuhkan
sudo apt install -y python3-pip python3-venv git redis-server ffmpeg
```

---

## 3. Pengaturan Proyek

**PENTING**: Untuk performa terbaik, Anda harus menyimpan file proyek Anda di dalam sistem file Linux (`/home/username/`), bukan di drive Windows Anda (`/mnt/c/Users/...`).

```bash
# 1. Masuk ke direktori home Anda di WSL
cd ~

# 2. Clone repositori proyek Anda
# Ganti URL dengan URL repositori Anda
git clone https://github.com/user/your-repo.git
cd your-repo

# 3. Buat dan aktifkan virtual environment
python3 -m venv venv
source venv/bin/activate

# 4. Instal semua dependensi Python
pip install -r requirements.txt
```

---

## 4. Konfigurasi dan Database

1.  **Buat file `.env`**:
    ```bash
    cp .env.example .env
    ```
2.  **Edit file `.env`**:
    ```bash
    nano .env
    ```
    Pastikan konfigurasi berikut sudah benar untuk lingkungan pengembangan:
    -   `FLASK_CONFIG=development`
    -   `SECRET_KEY`: Isi dengan string acak (`python3 -c 'import secrets; print(secrets.token_hex(24))'`)
    -   `CELERY_BROKER_URL=redis://localhost:6379/0`
    -   `CELERY_RESULT_BACKEND=redis://localhost:6379/1`

3.  **Jalankan Migrasi Database**:
    ```bash
    # Pastikan venv aktif
    flask db upgrade
    ```

---

## 5. Menjalankan Aplikasi

Anda perlu menjalankan 3 komponen secara terpisah, masing-masing di tab Windows Terminal yang berbeda.

### Terminal 1: Jalankan Redis

Redis adalah message broker yang digunakan oleh Celery.

```bash
# Start Redis server
sudo service redis-server start
```
Anda bisa memeriksa statusnya dengan `sudo service redis-server status`.

### Terminal 2: Jalankan Celery Worker

Buka tab Ubuntu baru di Windows Terminal (`Ctrl+Shift+T` atau klik tanda `+`).

```bash
# Masuk ke direktori proyek Anda
cd your-repo

# Aktifkan virtual environment
source venv/bin/activate

# Jalankan Celery worker
celery -A run_celery_workers.celery_app worker --loglevel=info
```
Worker ini akan menunggu dan memproses tugas video yang masuk.

### Terminal 3: Jalankan Aplikasi Flask

Buka tab Ubuntu baru lagi.

```bash
# Masuk ke direktori proyek Anda
cd your-repo

# Aktifkan virtual environment
source venv/bin/activate

# Jalankan server pengembangan Flask
flask run --port=5001
```

---

## 6. Mengakses Aplikasi

Sekarang, buka browser di **Windows** (Chrome, Edge, Firefox, dll.) dan kunjungi:

**`http://localhost:5001`**

Anda seharusnya bisa melihat halaman login aplikasi. WSL 2 secara otomatis meneruskan port dari Linux ke Windows.

---

## 7. Mengelola File

Untuk menambahkan file video atau melihat hasil proses, Anda bisa mengakses sistem file WSL langsung dari Windows File Explorer.

1.  Buka File Explorer.
2.  Di address bar, ketik `\\wsl$` dan tekan Enter.
3.  Anda akan melihat folder untuk distribusi Linux Anda (misalnya, `Ubuntu`).
4.  Navigasi ke `home` -> `nama_user_anda` -> `your-repo` untuk menemukan file proyek.

---

## 8. (Opsional) Menjalankan Aplikasi di Background dengan `tmux`

Jika Anda ingin aplikasi tetap berjalan setelah Anda menutup Windows Terminal, Anda tidak perlu setup `systemd` yang kompleks seperti di server produksi. Anda bisa menggunakan terminal multiplexer seperti `tmux`.

`tmux` akan membuat sesi terminal yang terus berjalan di background.

### a. Instal tmux

```bash
sudo apt install tmux -y
```

### b. Gunakan tmux

1.  **Mulai Sesi Baru**: Buka terminal WSL dan ketik:
    ```bash
    tmux new -s videoapp
    ```
    Nama `videoapp` adalah nama sesi Anda, bisa diganti. Anda sekarang berada di dalam sesi tmux.

2.  **Jalankan Redis**:
    ```bash
    sudo service redis-server start
    ```

3.  **Buat Panel Baru untuk Celery**: Tekan `Ctrl+b` lalu `%`. Ini akan membagi layar terminal secara vertikal. Di panel baru ini, jalankan worker:
    ```bash
    # Masuk ke direktori proyek dan aktifkan venv
    cd your-repo
    source venv/bin/activate
    
    # Jalankan worker
    celery -A run_celery_workers.celery_app worker --loglevel=info
    ```

4.  **Buat Panel Baru untuk Flask**: Tekan `Ctrl+b` lalu `"` (tanda kutip dua). Ini akan membagi layar secara horizontal. Pindah ke panel baru ini dengan `Ctrl+b` lalu `↓` (panah bawah). Jalankan server Flask:
    ```bash
    # Masuk ke direktori proyek dan aktifkan venv
    cd your-repo
    source venv/bin/activate

    # Jalankan server Flask
    flask run --port=5001
    ```
    Anda sekarang memiliki 3 panel yang berjalan di satu jendela.

5.  **Detach (Keluar dari Sesi)**: Untuk membiarkan semuanya berjalan di background dan kembali ke terminal biasa, tekan `Ctrl+b` lalu `d`.

Aplikasi Anda sekarang berjalan di background. Anda bisa menutup Windows Terminal.

### c. Kembali ke Sesi

Untuk kembali melihat log atau mematikan aplikasi, buka terminal WSL baru dan ketik:

```bash
tmux attach -t videoapp
```

### d. Mematikan Sesi

Masuk ke dalam sesi, lalu di setiap panel, hentikan proses dengan `Ctrl+C`. Setelah semua proses berhenti, ketik `exit` di setiap panel untuk menutupnya. Sesi tmux akan berakhir secara otomatis saat panel terakhir ditutup.
