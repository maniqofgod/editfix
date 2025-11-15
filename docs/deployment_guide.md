# Panduan Deployment Aplikasi ke VPS (Ubuntu 22.04)

Panduan ini akan memandu Anda melalui proses deployment aplikasi Flask ini ke sebuah Virtual Private Server (VPS) yang menjalankan Ubuntu 22.04. Kami akan menggunakan Nginx sebagai reverse proxy, Gunicorn sebagai application server, Redis sebagai message broker untuk Celery, dan `systemd` untuk mengelola proses.

## 1. Prasyarat

- Sebuah VPS dengan Ubuntu 22.04.
- Akses root atau user dengan hak `sudo`.
- Sebuah nama domain yang sudah diarahkan ke IP VPS Anda (direkomendasikan).
- Klien SSH seperti PuTTY (Windows) atau terminal (macOS/Linux) untuk terhubung ke VPS.

---

## 2. Pengaturan Awal Server

Hubungkan ke VPS Anda melalui SSH, lalu jalankan perintah berikut untuk memperbarui sistem dan menginstal perangkat lunak yang dibutuhkan.

```bash
# Perbarui daftar paket dan upgrade sistem
sudo apt update && sudo apt upgrade -y

# Instal perangkat lunak yang dibutuhkan
sudo apt install -y python3-pip python3-venv git nginx redis-server ffmpeg
```

---

## 3. Dapatkan Kode Aplikasi

Clone repositori proyek Anda dari GitHub (atau sumber lain) ke direktori home pengguna Anda.

```bash
# Ganti URL dengan URL repositori Anda
git clone https://github.com/user/your-repo.git
cd your-repo
```

---

## 4. Pengaturan Lingkungan Python

Buat virtual environment untuk mengisolasi dependensi proyek.

```bash
# Buat virtual environment
python3 -m venv venv

# Aktifkan virtual environment
source venv/bin/activate

# Instal dependensi dari requirements.txt
pip install -r requirements.txt
```

---

## 5. Konfigurasi Aplikasi

Buat file `.env` untuk menyimpan konfigurasi sensitif.

```bash
# Salin dari contoh
cp .env.example .env
```

Sekarang, edit file `.env` menggunakan editor teks seperti `nano`.

```bash
nano .env
```

Pastikan Anda mengatur variabel-variabel berikut:

-   `FLASK_CONFIG=production`
-   `SECRET_KEY`: Ganti dengan string acak yang panjang dan aman. Anda bisa membuatnya dengan `python3 -c 'import secrets; print(secrets.token_hex(24))'`.
-   `CELERY_BROKER_URL=redis://localhost:6379/0`
-   `CELERY_RESULT_BACKEND=redis://localhost:6379/1`

Simpan dan tutup file (di `nano`, tekan `Ctrl+X`, lalu `Y`, lalu `Enter`).

---

## 6. Pengaturan Database

Jalankan migrasi database untuk membuat tabel yang diperlukan.

```bash
# Pastikan virtual environment Anda aktif
source venv/bin/activate

# Jalankan upgrade database
flask db upgrade
```

---

## 7. Pengaturan `systemd` untuk Mengelola Proses

Kita akan membuat dua file service untuk `systemd`: satu untuk Gunicorn (server aplikasi Flask) dan satu untuk Celery worker.

### a. Service Gunicorn

Buat file service untuk Gunicorn:

```bash
sudo nano /etc/systemd/system/yourapp.service
```

Salin dan tempel konfigurasi berikut. **Pastikan untuk mengganti `your_user` dan `your_repo`** dengan nama pengguna dan nama direktori proyek Anda.

```ini
[Unit]
Description=Gunicorn instance to serve the Flask video editor
After=network.target

[Service]
User=your_user
Group=www-data
WorkingDirectory=/home/your_user/your_repo
Environment="PATH=/home/your_user/your_repo/venv/bin"
ExecStart=/home/your_user/your_repo/venv/bin/gunicorn --workers 3 --bind unix:yourapp.sock -m 007 wsgi:app

[Install]
WantedBy=multi-user.target
```

### b. Service Celery Worker

Buat file service untuk Celery:

```bash
sudo nano /etc/systemd/system/celery_worker.service
```

Salin dan tempel konfigurasi berikut, lagi-lagi **ganti `your_user` dan `your_repo`**:

```ini
[Unit]
Description=Celery Worker for the Flask video editor
After=network.target redis-server.service

[Service]
User=your_user
Group=your_user
WorkingDirectory=/home/your_user/your_repo
Environment="PATH=/home/your_user/your_repo/venv/bin"
ExecStart=/home/your_user/your_repo/venv/bin/celery -A run_celery_workers.celery_app worker --loglevel=info --concurrency=1

[Install]
WantedBy=multi-user.target
```
**Catatan**: `--concurrency=1` berarti worker hanya akan memproses satu video pada satu waktu. Anda bisa menaikkan angka ini jika VPS Anda memiliki CPU core yang cukup.

### c. Aktifkan dan Jalankan Services

```bash
# Muat ulang systemd untuk mengenali file baru
sudo systemctl daemon-reload

# Jalankan dan aktifkan Gunicorn
sudo systemctl start yourapp
sudo systemctl enable yourapp

# Jalankan dan aktifkan Celery worker
sudo systemctl start celery_worker
sudo systemctl enable celery_worker
```

Anda bisa memeriksa statusnya dengan:
`sudo systemctl status yourapp`
`sudo systemctl status celery_worker`

### d. (Opsional) Menjalankan Beberapa Worker di Satu Mesin

Jika VPS Anda memiliki banyak core CPU (misalnya 4, 8, atau lebih), Anda bisa menjalankan beberapa proses worker Celery untuk meningkatkan throughput.

Alih-alih mengubah file `celery_worker.service`, cara yang lebih mudah adalah dengan membuat beberapa service yang identik dengan nama berbeda. Namun, untuk pengembangan atau pengujian cepat, Anda bisa menjalankannya langsung dari terminal.

**Contoh: Menjalankan 2 worker, masing-masing dengan 2 proses (total 4 proses paralel):**

```bash
# Pastikan venv aktif
source venv/bin/activate

# Jalankan beberapa worker dengan nama unik
celery -A run_celery_workers.celery_app worker --loglevel=info --concurrency=2 -n worker1@%h &
celery -A run_celery_workers.celery_app worker --loglevel=info --concurrency=2 -n worker2@%h &
```
-   `--concurrency=2`: Setiap worker akan menjalankan 2 proses video secara bersamaan.
-   `-n worker1@%h`: Memberi nama unik pada setiap worker. Ini wajib jika menjalankan lebih dari satu di mesin yang sama.
-   `&`: Menjalankan perintah di background.

**Penting**: Jumlah total konkurensi (jumlah worker * concurrency per worker) sebaiknya tidak melebihi jumlah core CPU Anda untuk performa optimal.

---

## 8. Pengaturan Nginx sebagai Reverse Proxy

Nginx akan menerima trafik dari luar dan meneruskannya ke Gunicorn.

Buat file konfigurasi Nginx baru:

```bash
sudo nano /etc/nginx/sites-available/yourapp
```

Salin dan tempel konfigurasi berikut. **Ganti `your_domain.com` dengan nama domain Anda** dan **`your_user`/`your_repo`**.

```nginx
server {
    listen 80;
    server_name your_domain.com;

    location / {
        include proxy_params;
        proxy_pass http://unix:/home/your_user/your_repo/yourapp.sock;
    }
}
```

Aktifkan konfigurasi ini dengan membuat symbolic link:

```bash
sudo ln -s /etc/nginx/sites-available/yourapp /etc/nginx/sites-enabled
```

Periksa apakah konfigurasi Nginx valid dan restart:

```bash
sudo nginx -t
sudo systemctl restart nginx
```

### (Opsional tapi Sangat Direkomendasikan) Setup SSL dengan Certbot

```bash
# Instal Certbot
sudo apt install certbot python3-certbot-nginx -y

# Dapatkan sertifikat SSL dan biarkan Certbot mengkonfigurasi Nginx
sudo certbot --nginx -d your_domain.com
```

---

## 9. Langkah Terakhir

### a. Buat Admin User Pertama

Karena aplikasi sudah berjalan, Anda tidak bisa lagi membuat user dari command line biasa. Anda perlu masuk ke shell Flask untuk membuat pengguna pertama.

```bash
# Masuk ke direktori proyek dan aktifkan venv
cd /home/your_user/your_repo
source venv/bin/activate

# Masuk ke shell Flask
flask shell
```

Di dalam shell Python, jalankan perintah berikut:

```python
from editor_app.models import db, User
# Ganti 'admin' dan 'password_aman' dengan username dan password yang Anda inginkan
u = User(username='admin', is_admin=True)
u.set_password('password_aman')
db.session.add(u)
db.session.commit()
exit()
```

Sekarang Anda bisa login ke aplikasi melalui domain Anda dengan akun admin yang baru dibuat.

### b. Selesai!

Aplikasi Anda sekarang seharusnya sudah berjalan di VPS Anda. Anda bisa mengaksesnya melalui `http://your_domain.com` atau `https://your_domain.com` jika Anda menginstal SSL.
