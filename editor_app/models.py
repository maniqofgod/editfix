# editor_app/models.py
import json
import os
import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from typing import Optional, Any, List

from .extensions import db


class AppConfiguration(db.Model):
    """Model untuk menyimpan konfigurasi aplikasi yang bisa diubah via panel admin."""
    __tablename__ = 'app_configuration'
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False, index=True)
    value = db.Column(db.Text, nullable=True)
    description = db.Column(db.String(255), nullable=True)
    value_type = db.Column(db.String(20), nullable=False, default='str') # Tipe: str, int, bool, float, json
    category = db.Column(db.String(50), nullable=True, default='General')
    is_secret = db.Column(db.Boolean, default=False)
    requires_restart = db.Column(db.String(50), nullable=True)
    editable_by_admin = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    def get_actual_value(self) -> Any:
        if self.value is None: return None
        try:
            if self.value_type == 'int': return int(self.value)
            elif self.value_type == 'bool': return self.value.lower() in ['true', '1', 'yes', 'on']
            elif self.value_type == 'float': return float(self.value)
            elif self.value_type == 'json': return json.loads(self.value)
            return str(self.value)
        except (ValueError, TypeError, json.JSONDecodeError):
            if self.value_type == 'int': return 0
            if self.value_type == 'float': return 0.0
            if self.value_type == 'bool': return False
            if self.value_type == 'json': return {}
            return self.value

    def set_actual_value(self, new_value: Any):
        if new_value is None: self.value = None
        elif self.value_type == 'bool': self.value = 'true' if new_value else 'false'
        elif self.value_type == 'json': self.value = json.dumps(new_value, indent=2)
        else: self.value = str(new_value)

    def __repr__(self):
        val_str = str(self.value) if self.value else 'None'
        return f"<AppConfiguration key='{self.key}' value='{val_str[:30]}...'>"


class ApiKey(db.Model):
    """Model untuk menyimpan kunci API untuk berbagai layanan."""
    __tablename__ = 'api_key'
    id = db.Column(db.Integer, primary_key=True)
    service_name = db.Column(db.String(50), nullable=False, index=True) # e.g., 'GOOGLE_TTS', 'GEMINI'
    key_name = db.Column(db.String(100), nullable=False) # User-defined name, e.g., "Project Alpha Key"
    key_value = db.Column(db.Text, nullable=False) # The actual key or JSON content
    is_active = db.Column(db.Boolean, default=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    last_used = db.Column(db.DateTime, nullable=True)

    def __repr__(self):
        return f"<ApiKey {self.id}: {self.service_name} - {self.key_name} (Active: {self.is_active})>"


class User(UserMixin, db.Model):
    """Model untuk pengguna aplikasi."""
    __tablename__ = 'user'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    concurrency_limit = db.Column(db.Integer, nullable=False, default=1)
    is_active = db.Column(db.Boolean, default=True, nullable=False, index=True)
    priority_level = db.Column(db.String(20), default='normal', nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow, nullable=False)
    last_login_at = db.Column(db.DateTime, nullable=True)

    presets = db.relationship('Preset', back_populates='user', lazy='dynamic', cascade="all, delete-orphan")
    watermark_presets = db.relationship('WatermarkPreset', back_populates='user', lazy='dynamic', cascade="all, delete-orphan")
    jobs = db.relationship('Job', back_populates='user', lazy='dynamic', cascade="all, delete-orphan")
    uploaded_source_media = db.relationship('SourceMedia', back_populates='uploader', lazy='dynamic', cascade="all, delete-orphan")

    def set_password(self, password: str):
        if not password or len(password) < 6: raise ValueError("Password minimal harus 6 karakter.")
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        role = "Admin" if self.is_admin else "User"
        status = "Aktif" if self.is_active else "Nonaktif"
        return f"<User {self.id}: {self.username} ({role}, {status})>"


class Job(db.Model):
    """Model untuk melacak setiap pekerjaan (task) yang dikirim ke Celery."""
    __tablename__ = 'job'
    id = db.Column(db.String(36), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    original_filename = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(50), default='PENDING', nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow, nullable=False)
    started_at = db.Column(db.DateTime, nullable=True)
    finished_at = db.Column(db.DateTime, nullable=True)
    settings_json = db.Column(db.Text, nullable=True)
    result_message = db.Column(db.Text, nullable=True)
    result_file_size = db.Column(db.BigInteger, nullable=True)

    user = db.relationship('User', back_populates='jobs')

    @property
    def result_message_normalized(self):
        return self.result_message

    @result_message_normalized.setter
    def result_message_normalized(self, value):
        if not isinstance(value, str):
            value = json.dumps(value, default=str)
        
        try:
            data = json.loads(value)
            
            # Normalisasi path di level atas
            for key in ['filename', 'output_path']:
                if key in data and isinstance(data[key], str):
                    data[key] = data[key].replace('\\', '/')
            
            # Normalisasi path di dalam daftar klip
            for clip_key in ['clips', 'highlight_clips']:
                if clip_key in data and isinstance(data[clip_key], list):
                    for clip in data[clip_key]:
                        if 'filename' in clip and isinstance(clip['filename'], str):
                            clip['filename'] = clip['filename'].replace('\\', '/')
                        if 'path' in clip and isinstance(clip['path'], str):
                            clip['path'] = clip['path'].replace('\\', '/')
            
            self.result_message = json.dumps(data)
        except (json.JSONDecodeError, TypeError):
            self.result_message = value

    source_media_item_id = db.Column(db.Integer, db.ForeignKey('source_media_item.id', ondelete='SET NULL'), nullable=True, index=True)
    # [PERBAIKAN] Tambahkan 'foreign_keys' untuk memberitahu SQLAlchemy FK mana yang harus digunakan
    source_media = db.relationship('SourceMedia', back_populates='associated_jobs', foreign_keys=[source_media_item_id])

    def get_settings_dict(self) -> dict:
        if not self.settings_json: return {}
        try: return json.loads(self.settings_json)
        except (json.JSONDecodeError, TypeError): return {'error': 'Invalid settings JSON'}

    def get_result_dict(self) -> dict:
        if not self.result_message: return {}
        try: return json.loads(self.result_message)
        except (json.JSONDecodeError, TypeError): return {'message': self.result_message}

    @property
    def duration_seconds(self) -> Optional[float]:
        if self.started_at and self.finished_at:
            return (self.finished_at - self.started_at).total_seconds()
        return None

    def __repr__(self):
        return f"<Job {self.id[:8]} (User: {self.user_id}, Status: {self.status})>"


class Preset(db.Model):
    """Model untuk menyimpan pengaturan form sebagai preset pengguna."""
    __tablename__ = 'preset'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    settings_json = db.Column(db.Text, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)

    user = db.relationship('User', back_populates='presets')
    __table_args__ = (db.UniqueConstraint('user_id', 'name', name='uq_user_preset_name'),)

    def set_settings(self, settings_dict: dict): self.settings_json = json.dumps(settings_dict, sort_keys=True)
    def get_settings(self) -> dict:
        if not self.settings_json: return {}
        try: return json.loads(self.settings_json)
        except (json.JSONDecodeError, TypeError): return {}

    def __repr__(self):
        return f"<Preset {self.id}: '{self.name}' (User: {self.user_id})>"


class WatermarkPreset(db.Model):
    """Model untuk menyimpan pengaturan watermark sebagai preset pengguna."""
    __tablename__ = 'watermark_preset'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    settings_json = db.Column(db.Text, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)

    user = db.relationship('User', back_populates='watermark_presets')
    __table_args__ = (db.UniqueConstraint('user_id', 'name', name='uq_user_watermark_preset_name'),)

    def set_settings(self, settings_dict: dict): self.settings_json = json.dumps(settings_dict, sort_keys=True)
    def get_settings(self) -> dict:
        if not self.settings_json: return {}
        try: return json.loads(self.settings_json)
        except (json.JSONDecodeError, TypeError): return {}

    def __repr__(self):
        return f"<WatermarkPreset {self.id}: '{self.name}' (User: {self.user_id})>"


class ScrubTerm(db.Model):
    """Model untuk menyimpan kata atau frasa yang akan dihapus dari skrip AI."""
    __tablename__ = 'scrub_term'
    id = db.Column(db.Integer, primary_key=True)
    term = db.Column(db.String(255), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)

    def __repr__(self):
        return f"<ScrubTerm {self.id}: '{self.term}'>"


class SharedMedia(db.Model):
    """Model untuk pustaka media bersama (BGM, Watermark, dll)."""
    __tablename__ = 'shared_media'
    id = db.Column(db.Integer, primary_key=True)
    media_type = db.Column(db.String(30), nullable=False, index=True)
    display_name = db.Column(db.String(200), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=True)
    source_webpage_url = db.Column(db.String(500), nullable=True)
    is_verified = db.Column(db.Boolean, default=False, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)
    description = db.Column(db.Text, nullable=True)
    direct_stream_url = db.Column(db.String(1024), nullable=True)
    title = db.Column(db.String(255), nullable=True)
    uploader_artist = db.Column(db.String(150), nullable=True)
    duration_seconds = db.Column(db.Integer, nullable=True)
    thumbnail_url = db.Column(db.String(500), nullable=True)
    is_manual_entry = db.Column(db.Boolean, default=False, nullable=False)

    def get_full_server_path(self, app_config) -> Optional[str]:
        if not self.filename or 'SHARED_MEDIA_FOLDER' not in app_config: return None
        return os.path.join(app_config['SHARED_MEDIA_FOLDER'], self.media_type, self.filename)

    def __repr__(self):
        return f"<SharedMedia {self.id}: '{self.display_name}' ({self.media_type})>"


class SourceMedia(db.Model):
    """Model untuk merepresentasikan satu file video sumber yang diunggah pengguna."""
    __tablename__ = 'source_media_item'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    original_filename = db.Column(db.String(255), nullable=False)
    display_filename = db.Column(db.String(255), nullable=True)  # Store original filename with Unicode characters
    server_filename = db.Column(db.String(255), unique=True, nullable=False)
    server_path = db.Column(db.String(512), unique=True, nullable=False)
    status = db.Column(db.String(50), default='uploaded', nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow, nullable=False)
    error_message = db.Column(db.Text, nullable=True)
    is_processed = db.Column(db.Boolean, default=False, nullable=False, index=True)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)
    
    uploader = db.relationship('User', back_populates='uploaded_source_media')
    associated_jobs = db.relationship('Job', back_populates='source_media', lazy='dynamic', foreign_keys=[Job.source_media_item_id])
    
    last_job_id_processed = db.Column(db.String(36), db.ForeignKey('job.id', use_alter=True, ondelete='SET NULL'), nullable=True)

    def get_absolute_path(self) -> Optional[str]:
        """Mengembalikan path absolut ke file di server."""
        # Asumsi 'server_path' sudah menyimpan path absolut.
        # Jika tidak, path perlu dibangun di sini.
        return self.server_path
    
    def get_latest_job(self) -> Optional[Job]:
        if self.last_job_id_processed:
            return db.session.get(Job, self.last_job_id_processed)
        return self.associated_jobs.order_by(Job.created_at.desc()).first()
    
    def mark_as_processed(self, success: bool = True):
        """Mark the source media as processed with success or failure status"""
        self.is_processed = True
        self.status = 'success' if success else 'failed_processing'
        
    def should_be_deleted(self) -> bool:
        """Determine if this source media should be deleted based on processing status"""
        # Only delete if it's been processed successfully and marked for deletion
        return self.is_processed and self.is_deleted and self.status == 'success'

    def __repr__(self):
        return f"<SourceMedia {self.id}: '{self.original_filename}' (User: {self.user_id}, Status: {self.status})>"
