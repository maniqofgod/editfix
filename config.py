# config.py
import os
import sys # Tambahkan import sys
from dotenv import load_dotenv

# Muat environment variables dari .env (jika ada) di awal
load_dotenv()
basedir = os.path.abspath(os.path.dirname(__file__))

class Config:
    """Konfigurasi dasar yang berlaku untuk semua lingkungan."""
    
    # Kunci Rahasia - WAJIB DIUBAH DI PRODUKSI
    # Jalankan `python -c 'import secrets; print(secrets.token_hex(24))'` untuk generate kunci baru
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev_secret_key_needs_to_be_changed_immediately_!@#$')

    # Pengaturan Database
    # Default ke SQLite di instance folder jika DATABASE_URL tidak diset.
    # Untuk produksi, direkomendasikan menggunakan PostgreSQL atau MySQL.
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        'sqlite:///' + os.path.join(basedir, 'instance', 'app.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Pengaturan Aplikasi Umum
    APP_NAME = os.environ.get('APP_NAME', 'AutoEditor AI')
    APP_VERSION = "2.2.0" # Versi setelah perbaikan

    # Pengaturan Upload & Celery
    MAX_UPLOAD_MB = int(os.environ.get('MAX_UPLOAD_MB', 500))
    # MAX_CONTENT_LENGTH akan dihitung di __init__.py dari MAX_UPLOAD_MB
    
    # Path ke executable FFmpeg. Diasumsikan berada di root folder proyek.
    FFMPEG_PATH = os.path.join(basedir, 'ffmpeg.exe')
    
    # URL untuk broker pesan (Redis/RabbitMQ) dan backend hasil Celery
    # Format baru Celery (lowercase)
    broker_url = os.environ.get('CELERY_BROKER_URL', 'redis://localhost:6379/0')
    result_backend = os.environ.get('CELERY_RESULT_BACKEND', 'redis://localhost:6379/0')
    # ...

    # Ekstensi File yang Diizinkan (menggunakan set untuk pencarian cepat)
    ALLOWED_VIDEO_EXTENSIONS = {'mp4', 'mov', 'webm', 'mkv', 'avi', 'flv'}
    ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}
    ALLOWED_AUDIO_EXTENSIONS = {'mp3', 'wav', 'aac', 'ogg', 'm4a'}
    # Font sistem yang mungkin tersedia di worker (untuk fallback)
    AVAILABLE_SYSTEM_FONTS = ['Arial', 'Verdana', 'Times New Roman', 'Impact', 'Georgia', 'Courier New']


    # Nama Folder Relatif (path absolut akan dibuat di __init__.py)
    # Ini adalah nama dasar folder yang akan dibuat di dalam `instance_path` atau `static_folder`
    UPLOAD_FOLDER_NAME = 'uploads'
    PROCESSED_FOLDER_NAME = 'processed'
    SHARED_MEDIA_FOLDER_NAME = 'shared_media' # Akan ada di dalam 'static'
    TEMP_UPLOADS_REQUEST_FOLDER_NAME = 'temp_uploads_request'
    LOGS_FOLDER_NAME = 'logs'

    # Pengaturan Default untuk Fitur & Tampilan
    DEFAULT_USER_CONCURRENCY_LIMIT = int(os.environ.get('DEFAULT_USER_CONCURRENCY_LIMIT', 2))
    ADMIN_DEFAULT_CONCURRENCY_LIMIT = int(os.environ.get('ADMIN_DEFAULT_CONCURRENCY_LIMIT', 5))
    HISTORY_ITEMS_PER_PAGE = int(os.environ.get('HISTORY_ITEMS_PER_PAGE', 10))
    ADMIN_ITEMS_PER_PAGE = int(os.environ.get('ADMIN_ITEMS_PER_PAGE', 20))
    ADMIN_JOB_LOOKBACK_HOURS = int(os.environ.get('ADMIN_JOB_LOOKBACK_HOURS', 48))
    # Path ke executable Python yang akan digunakan untuk subprocess
    PYTHON_EXECUTABLE = os.environ.get('PYTHON_EXECUTABLE', r'e:\editfix\venv\Scripts\python.exe')
    # Bahasa default untuk pemanasan model TTS saat worker Celery dimulai
    DEFAULT_TTS_WARMUP_LANG = os.environ.get('DEFAULT_TTS_WARMUP_LANG', 'id')
    # Direktori cache untuk model TTS dari HuggingFace
    TTS_MODEL_CACHE_DIR = os.environ.get('TTS_MODEL_CACHE_DIR', os.path.join(basedir, 'instance', 'model_cache'))

# Pengaturan YouTube API
YOUTUBE_CLIENT_SECRETS_FILE = os.environ.get('YOUTUBE_CLIENT_SECRETS_FILE', os.path.join(basedir, 'client_secrets.json'))
YOUTUBE_API_KEY = os.environ.get('YOUTUBE_API_KEY', '')



class DevelopmentConfig(Config):
    """Konfigurasi untuk lingkungan development."""
    DEBUG = True
    TEMPLATES_AUTO_RELOAD = True
    # Untuk development, lebih baik nonaktifkan caching template Jinja2
    # Bisa menggunakan database terpisah untuk dev jika perlu, contoh:
    # SQLALCHEMY_DATABASE_URI = 'sqlite:///' + os.path.join(basedir, 'instance', 'dev.db')


class ProductionConfig(Config):
    """Konfigurasi untuk lingkungan produksi."""
    DEBUG = False
    # Di produksi, Anda MESTI menggunakan database yang lebih kuat seperti PostgreSQL atau MySQL
    # Contoh: SQLALCHEMY_DATABASE_URI = os.environ.get('PROD_DATABASE_URL')
    # Pastikan juga SECRET_KEY di-set di environment variable.


# Dictionary untuk memilih konfigurasi berdasarkan nama
config_by_name = dict(
    dev=DevelopmentConfig,
    development=DevelopmentConfig,
    prod=ProductionConfig,
    production=ProductionConfig,
    default=DevelopmentConfig
)
