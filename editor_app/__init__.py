# editor_app/__init__.py
import os
import sys # Tambahkan import sys
import logging
from logging.handlers import RotatingFileHandler
import json
import datetime

from flask import Flask, jsonify, request
from dotenv import load_dotenv
from flask_wtf.csrf import CSRFProtect

from config import config_by_name
from .extensions import db, migrate, login_manager

def load_configurations_from_db(app_instance):
    """
    Memuat konfigurasi dari tabel AppConfiguration dan menimpanya ke app.config.
    """
    with app_instance.app_context():
        from .models import AppConfiguration
        try:
            # Cek apakah tabel sudah ada sebelum mencoba query
            if db.engine.dialect.has_table(db.engine.connect(), AppConfiguration.__tablename__):
                db_configs = AppConfiguration.query.all()
                updated_keys = []
                for config_item in db_configs:
                    config_key_upper = config_item.key.upper()
                    if config_item.value is not None:
                        actual_value = config_item.get_actual_value()
                        app_instance.config[config_key_upper] = actual_value
                        updated_keys.append(config_key_upper)
                
                if updated_keys:
                    app_instance.logger.info(f"AppConfiguration: Overridden/set app.config from DB for keys: {', '.join(updated_keys)}")
        except Exception as e:
            app_instance.logger.error(f"AppConfiguration: CRITICAL error loading configs from database: {e}", exc_info=True)


def create_app(config_name: str = 'default') -> Flask:
    """
    Application Factory untuk membuat instance aplikasi Flask.
    """
    load_dotenv() 
    
    app = Flask(__name__, instance_relative_config=True)

    # 1. Muat Konfigurasi dari file config.py
    selected_config_object = config_by_name.get(config_name, config_by_name['default'])
    app.config.from_object(selected_config_object)

    # Setup Logging
    log_dir = os.path.join(app.instance_path, app.config.get('LOGS_FOLDER_NAME', 'logs'))
    os.makedirs(log_dir, exist_ok=True)
    if not app.debug and not app.testing:
        log_file = os.path.join(log_dir, 'app.log')
        file_handler = RotatingFileHandler(log_file, maxBytes=102400, backupCount=10)
        file_handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]'))
        file_handler.setLevel(logging.INFO)
        app.logger.addHandler(file_handler)
        app.logger.setLevel(logging.INFO)
        app.logger.info('Aplikasi AutoEditor AI startup')
    
    # Pembuatan Path Absolut untuk Folder
    static_folder_root = os.path.join(app.root_path, 'static')
    project_root = os.path.dirname(app.root_path)  # Mendapatkan root project directory
    app.config['UPLOAD_FOLDER'] = os.path.join(app.instance_path, app.config['UPLOAD_FOLDER_NAME'])
    app.config['PROCESSED_FOLDER'] = os.path.join(app.instance_path, app.config['PROCESSED_FOLDER_NAME'])
    app.config['TEMP_UPLOADS_REQUEST_FOLDER'] = os.path.join(app.instance_path, app.config['TEMP_UPLOADS_REQUEST_FOLDER_NAME'])
    app.config['SHARED_MEDIA_FOLDER'] = os.path.join(project_root, 'instance', app.config['SHARED_MEDIA_FOLDER_NAME'])
    for key in ['UPLOAD_FOLDER', 'PROCESSED_FOLDER', 'TEMP_UPLOADS_REQUEST_FOLDER', 'SHARED_MEDIA_FOLDER']:
        if key in app.config and app.config[key]: os.makedirs(app.config[key], exist_ok=True)
    if 'SHARED_MEDIA_FOLDER' in app.config and app.config['SHARED_MEDIA_FOLDER']:
        os.makedirs(os.path.join(app.config['SHARED_MEDIA_FOLDER'], 'audio'), exist_ok=True)
        os.makedirs(os.path.join(app.config['SHARED_MEDIA_FOLDER'], 'overlay_image'), exist_ok=True)
        os.makedirs(os.path.join(app.config['SHARED_MEDIA_FOLDER'], 'merge_video'), exist_ok=True)
    app.config['MAX_CONTENT_LENGTH'] = app.config.get('MAX_UPLOAD_MB', 500) * 1024 * 1024

    # Inisialisasi Ekstensi dengan Aplikasi
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    
    CSRFProtect(app)

    # Configure CSRF to exempt API endpoints
    app.config['WTF_CSRF_CHECK_DEFAULT'] = True
    # Exempt specific merge video endpoints from CSRF
    app.config['WTF_CSRF_EXEMPT_ROUTES'] = [
        '/api/merge-videos',
        '/api/merge-videos/upload'
    ]
    
    login_manager.login_view = 'auth.login'
    login_manager.login_message = "Anda harus login untuk mengakses halaman ini."
    login_manager.login_message_category = "info"

    # Muat Konfigurasi dari Database
    with app.app_context():
        load_configurations_from_db(app)

    # Impor dan Daftarkan Blueprints, Models, etc.
    with app.app_context():
        from . import models
        # Impor dan update konfigurasi Celery
        from .celery_app import celery_app
        celery_app.conf.update(app.config)
        
        try:
            from .routes.auth import auth_bp
            from .routes.main_views import main_views_bp
            from .routes.processing import processing_bp
            from .routes.admin import admin_bp
            from .routes.public_api import public_api_bp

            app.register_blueprint(auth_bp, url_prefix='/auth')
            app.register_blueprint(main_views_bp, url_prefix='/')
            app.register_blueprint(processing_bp, url_prefix='/processing')
            app.register_blueprint(public_api_bp, url_prefix='/api/v1')
            # Exclude public API routes from CSRF protection
            csrf = app.extensions.get('csrf', None)
            if csrf:
                csrf.exempt(public_api_bp)
                # Exempt merge video upload endpoint from CSRF
                csrf.exempt(main_views_bp)
            app.register_blueprint(admin_bp, url_prefix='/admin')
        except ImportError as e:
            app.logger.critical(f"CRITICAL ERROR: Gagal mengimpor komponen aplikasi: {e}", exc_info=True)
            app.logger.critical("Ini kemungkinan besar disebabkan oleh masalah lingkungan Python atau dependensi yang tidak terinstal dengan benar.")
            app.logger.critical("Pastikan Anda telah menjalankan 'pip install -r requirements.txt' di lingkungan virtual (venv) yang benar dan Celery worker (jika berjalan) telah di-restart.")
            # Hentikan aplikasi jika komponen inti gagal dimuat
            raise RuntimeError(f"Gagal mengimpor komponen aplikasi: {e}") from e


        @login_manager.user_loader
        def load_user(user_id):
            return models.User.query.get(int(user_id))

        from . import tts_services
        tts_services.initialize_tts_model()

    # Daftarkan Template Filters & Context Processors
    @app.template_filter('fromjson')
    def fromjson_filter(value):
        if not isinstance(value, str): return value if isinstance(value, (dict, list)) else {}
        try: return json.loads(value)
        except (json.JSONDecodeError, TypeError): return {'error': 'Invalid JSON', 'raw': value[:150]}

    @app.context_processor
    def inject_global_vars():
        return {'app_version': app.config.get('APP_VERSION'), 'app_name': app.config.get('APP_NAME'), 'now': datetime.datetime.utcnow()}

    # Daftarkan Error Handlers
    @app.errorhandler(404)
    def not_found_error(error):
        if request.accept_mimetypes.accept_json and not request.accept_mimetypes.accept_html:
            return jsonify(error="Resource Not Found"), 404
        return "404 Not Found", 404

    @app.errorhandler(500)
    def internal_error(error):
        if hasattr(db, 'session'): db.session.rollback()
        app.logger.error(f"Internal Server Error: {error}", exc_info=True)
        if request.accept_mimetypes.accept_json and not request.accept_mimetypes.accept_html:
            return jsonify(error="Internal Server Error"), 500
        return "500 Internal Server Error", 500
        
    return app
