# run.py (Flask app runner)
import os
import sys
import argparse

# Tambahkan path ke root proyek agar 'config' bisa diimpor
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '.')))

try:
    from editor_app import create_app
    from editor_app.extensions import db # Untuk akses db.create_all
    from editor_app.models import User # Untuk setup admin
    from editor_app.routes.admin import populate_initial_config_db # Impor fungsi populate
except ImportError as e:
    print(f"CRITICAL ERROR: Gagal mengimpor komponen aplikasi: {e}", file=sys.stderr)
    sys.exit(1)

config_name = os.getenv('FLASK_CONFIG', 'default')
app = create_app(config_name) # create_app sekarang juga memuat config dari DB

def setup_initial_database_and_admin(app_instance):
    """Fungsi helper untuk setup database dan admin awal."""
    with app_instance.app_context():
        app_instance.logger.info("Membuat tabel database (jika belum ada)...")
        try:
            # db.create_all() akan membuat tabel berdasarkan model yang diimpor
            # Ini harus dijalankan sebelum mencoba mengisi AppConfiguration
            db.create_all()
            app_instance.logger.info("Pengecekan/pembuatan tabel database berhasil.")

            # Setelah tabel dibuat, populate AppConfiguration jika kosong
            # Fungsi populate_initial_config_db sudah dipanggil saat /admin/config diakses,
            # tapi kita bisa panggil di sini untuk memastikan ada saat startup jika diperlukan.
            # Namun, populate_initial_config_db juga butuh app_context yang sudah ada di sini.
            # Kita bisa memanggilnya di sini atau mengandalkan pemanggilan pertama di route admin.
            # Untuk memastikan nilai awal ada sebelum app.config di-override lebih lanjut oleh load_configurations_from_db,
            # lebih baik populate di sini.
            populate_initial_config_db() # Ini akan mengisi jika tabel AppConfiguration kosong

            # Muat ulang konfigurasi dari DB ke app.config SETELAH tabel mungkin dibuat dan dipopulate
            # Fungsi ini sudah dipanggil di akhir create_app, tapi bisa dipanggil lagi jika ada perubahan DB di sini.
            from editor_app import load_configurations_from_db # Impor fungsi dari __init__.py
            load_configurations_from_db(app_instance)
            app_instance.logger.info("Konfigurasi dari database berhasil dimuat ulang ke app.config setelah setup DB.")

        except Exception as e: # Tangkap exception yang lebih umum
            app_instance.logger.critical(f"KRITIS: Error saat setup database/konfigurasi awal: {e}", exc_info=True)
            # sys.exit("Tidak dapat melakukan setup database. Aplikasi berhenti.") # Jangan exit jika hanya config gagal

        # Setup admin default (menggunakan nilai dari app.config yang mungkin sudah di-override dari DB)
        admin_user_username = app_instance.config.get('ADMIN_DEFAULT_USERNAME', 'admin')
        admin_user_password = app_instance.config.get('ADMIN_DEFAULT_PASSWORD', 'admin123')
        if not User.query.filter_by(username=admin_user_username).first():
            app_instance.logger.info(f"Membuat pengguna admin default: '{admin_user_username}'...")
            admin_concurrency = app_instance.config.get('ADMIN_DEFAULT_CONCURRENCY_LIMIT', 
                                 app_instance.config.get('DEFAULT_USER_CONCURRENCY_LIMIT', 5)) # Ambil dari config
            admin = User(
                username=admin_user_username, 
                is_admin=True, 
                is_active=True,
                concurrency_limit=admin_concurrency
            )
            admin.set_password(admin_user_password)
            db.session.add(admin)
            db.session.commit()
            app_instance.logger.info("Pengguna admin default berhasil dibuat.")
        else:
            app_instance.logger.info(f"Pengguna admin default '{admin_user_username}' sudah ada.")

if __name__ == '__main__':
    # Parse command line arguments
    parser = argparse.ArgumentParser(description='Run Flask Video Editor application')
    parser.add_argument('--port', type=int, help='Port to run the application on')
    parser.add_argument('--host', type=str, help='Host to run the application on')
    parser.add_argument('--debug', action='store_true', help='Run in debug mode')
    args = parser.parse_args()
    
    # Jalankan setup database dan admin awal
    setup_initial_database_and_admin(app)
    
    # Priority: Command line args > Environment variables > Config file > Default values
    host = args.host or os.environ.get('FLASK_RUN_HOST', app.config.get('FLASK_RUN_HOST', '127.0.0.1'))
    port = args.port or int(os.environ.get('FLASK_RUN_PORT', app.config.get('FLASK_RUN_PORT', 5001)))
    debug_mode = args.debug or app.config.get('DEBUG', False)
    
    app.logger.info(f"Server Flask akan dimulai di http://{host}:{port}/ (Debug: {debug_mode})")
    app.run(host=host, port=port, debug=debug_mode)