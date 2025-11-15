# editor_app/celery_app.py
import os
from celery import Celery
from kombu import Queue, Exchange

# Menggunakan format pengaturan Celery yang baru
broker_url = os.environ.get('CELERY_BROKER_URL', 'redis://localhost:6379/0')
result_backend = os.environ.get('CELERY_RESULT_BACKEND', 'redis://localhost:6379/0')

# Buat instance Celery dengan konfigurasi minimal
celery_app = Celery('video_editor_project_tasks')

# Konfigurasi dasar
celery_app.conf.broker_url = broker_url
celery_app.conf.result_backend = result_backend
celery_app.conf.imports = ['editor_app.tasks', 'editor_app.scheduled_tasks']

celery_app.conf.update(
    # Ubah serializer ke 'json' untuk mengatasi masalah serialisasi
    task_serializer='json',
    result_serializer='json',
    event_serializer='json',
    accept_content=['application/json', 'application/x-python-serialize'], # Tetap terima pickle untuk kompatibilitas

    enable_utc=True,
    timezone='UTC', 
    
    # Pengaturan Keandalan
    task_track_started=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    
    # Pengaturan Konkurensi - dioptimalkan untuk penggunaan sumber daya yang lebih rendah
    worker_concurrency=2,  # Jumlah worker proses yang lebih rendah untuk menghindari overload
    
    # Pengaturan Antrian (Queue) - Ditingkatkan untuk multi-user
    task_default_queue='default',
    task_queues=(
        Queue('default', Exchange('default'), routing_key='default'),
        Queue('cpu_intensive', Exchange('cpu_intensive'), routing_key='cpu.process'),
        Queue('user_priority_high', Exchange('user_priority'), routing_key='user.high'),
        Queue('user_priority_normal', Exchange('user_priority'), routing_key='user.normal'),
        Queue('user_priority_low', Exchange('user_priority'), routing_key='user.low'),
    ),
    
    # Routing tugas berdasarkan prioritas dan jenis
    task_routes={
        'editor_app.tasks.process_video_task': {
            'queue': 'cpu_intensive',
            'routing_key': 'cpu.process',
        },
    },
    
    # Opsi Transportasi Broker
    broker_transport_options={
        'visibility_timeout': 21600, # 6 jam
        'priority_steps': [0, 3, 6, 9],  # Mendukung prioritas tugas
    },

    # Konfigurasi koneksi broker untuk menghilangkan peringatan deprecation di Celery 6.0+
    broker_connection_retry_on_startup=True,

    # Menyimpan traceback lengkap saat task gagal.
    result_extended=True,
    
    # Batasan Rate - Mencegah overload sistem
    task_annotations={
        'editor_app.tasks.process_video_task': {
            'rate_limit': '4/m'  # Maksimum 4 tugas per menit untuk mengurangi beban
        }
    },

    # Konfigurasi Celery Beat untuk tugas terjadwal
    beat_schedule={
        'cleanup-old-files-every-hour': {
            'task': 'app.tasks.cleanup_old_files',
            'schedule': 3600.0,  # Jalankan setiap jam (3600 detik)
            'options': {'queue': 'default'} # Jalankan di antrian default
        },
    },
)

if __name__ == '__main__':
    celery_app.start()
