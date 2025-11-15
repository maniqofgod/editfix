# editor_app/routes/admin.py
import os
import uuid
import datetime
import json
from flask import (
    Blueprint, render_template, request, redirect, url_for, flash, current_app,
    jsonify, session
)
from flask_login import current_user
from sqlalchemy.exc import IntegrityError
from sqlalchemy import or_

from ..models import db, User, Job, SharedMedia, SourceMedia, AppConfiguration, ApiKey, ScrubTerm
from ..utils import admin_required, _get_form_value
from ..celery_app import celery_app
from ..tasks_helpers import _create_retry_task_helper

admin_bp = Blueprint('admin', __name__)

# --- Helper untuk Konfigurasi ---
def get_initial_config_values():
    """Mendefinisikan konfigurasi awal yang akan dimasukkan ke DB."""
    return {
        'APP_NAME': ('Nama Aplikasi', 'AutoEditor AI', 'str', 'General', False, None, True),
        'MAX_UPLOAD_MB': ('Ukuran Max Upload (MB)', '500', 'int', 'Uploads', False, 'app', True),
        'HISTORY_ITEMS_PER_PAGE': ('Item per Halaman Riwayat', '10', 'int', 'Display', False, None, True),
        'ADMIN_ITEMS_PER_PAGE': ('Item per Halaman Admin', '20', 'int', 'Display', False, None, True),
        'DEFAULT_USER_CONCURRENCY_LIMIT': ('Batas Konkurensi User Default', '2', 'int', 'Users', False, None, True),
        'ADMIN_DEFAULT_CONCURRENCY_LIMIT': ('Batas Konkurensi Admin Default', '5', 'int', 'Users', False, None, True),
        'WHISPER_MODEL_SIZE': ('Ukuran Model Whisper', 'base', 'str', 'AI Models', False, 'celery', True),
    }

def populate_initial_config_db():
    """Mengisi DB dengan konfigurasi awal jika belum ada. Idempotent."""
    try:
        with current_app.app_context():
            initial_configs = get_initial_config_values()

            # Ambil semua kunci yang sudah ada di DB dalam satu query
            existing_keys = {item.key for item in AppConfiguration.query.with_entities(AppConfiguration.key).all()}

            new_items_added = False
            for key, details in initial_configs.items():
                # Cek keberadaan kunci di dalam set yang sudah diambil
                if key not in existing_keys:
                    current_val = current_app.config.get(key.upper(), details[1])
                    new_config = AppConfiguration(
                        key=key, description=details[0], value=str(current_val), value_type=details[2],
                        category=details[3], is_secret=details[4], requires_restart=details[5],
                        editable_by_admin=details[6]
                    )
                    db.session.add(new_config)
                    new_items_added = True

            if new_items_added:
                db.session.commit()
                current_app.logger.info(f"Populated {len(initial_configs) - len(existing_keys)} new initial AppConfiguration entries.")
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Failed to populate initial AppConfiguration: {e}", exc_info=True)


# --- DASHBOARD ---
@admin_bp.route('/')
@admin_required
def dashboard():
    all_users = User.query.order_by(User.is_admin.desc(), User.username).all()
    media_count = SharedMedia.query.count()
    active_jobs = Job.query.filter(Job.status.in_(['PENDING', 'STARTED', 'PROGRESS'])).count()
    smi_pending = SourceMedia.query.filter(SourceMedia.status.in_(['uploaded', 'queued', 'processing'])).count()
    return render_template('admin.html', users=all_users, media_items_count=media_count,
                           active_jobs_count=active_jobs, smi_pending_count=smi_pending)

# --- MANAJEMEN USER ---
@admin_bp.route('/add_user', methods=['POST'])
@admin_required
def add_user():
    username = request.form.get('username', '').strip()
    password = request.form.get('password')
    if not username or not password:
        flash('Username dan password wajib diisi.', 'danger')
        return redirect(url_for('admin.dashboard'))
    if User.query.filter(User.username.ilike(username)).first():
        flash(f'Username "{username}" sudah ada.', 'warning')
        return redirect(url_for('admin.dashboard'))
    try:
        new_user = User(username=username, is_admin='is_admin' in request.form, is_active='is_active' in request.form,
                        concurrency_limit=_get_form_value('concurrency_limit', 1, int, min_val=1))
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.commit()
        flash(f'Pengguna "{username}" berhasil dibuat.', 'success')
    except (ValueError, IntegrityError) as e:
        db.session.rollback(); flash(f'Gagal membuat pengguna: {e}', 'danger')
    except Exception as e:
        db.session.rollback(); current_app.logger.error(f"Error adding user: {e}", exc_info=True)
        flash('Terjadi kesalahan internal saat membuat pengguna.', 'danger')
    return redirect(url_for('admin.dashboard'))

@admin_bp.route('/edit_user/<int:user_id>', methods=['GET', 'POST'])
@admin_required
def edit_user(user_id):
    user = db.session.get(User, user_id)
    if not user: flash('Pengguna tidak ditemukan.', 'danger'); return redirect(url_for('admin.dashboard'))
    other_admins_exist = User.query.filter(User.id != user_id, User.is_admin == True, User.is_active == True).count() > 0
    if request.method == 'POST':
        if user.id == current_user.id and not other_admins_exist:
            if not ('is_admin' in request.form):
                flash('Tidak bisa mencabut hak admin diri sendiri jika Anda adalah admin aktif terakhir.', 'danger')
                return redirect(url_for('admin.edit_user', user_id=user_id))
            if not ('is_active' in request.form):
                flash('Tidak bisa menonaktifkan akun sendiri jika Anda adalah admin aktif terakhir.', 'danger')
                return redirect(url_for('admin.edit_user', user_id=user_id))
        user.is_admin = 'is_admin' in request.form
        user.is_active = 'is_active' in request.form
        user.concurrency_limit = _get_form_value('concurrency_limit', user.concurrency_limit, int, min_val=1)
        new_password = request.form.get('password')
        if new_password:
            try: user.set_password(new_password); flash('Password berhasil diubah.', 'info')
            except ValueError as e: flash(f'Gagal ubah password: {e}', 'warning')
        try:
            db.session.commit(); flash(f'Data pengguna {user.username} berhasil diperbarui.', 'success')
            return redirect(url_for('admin.dashboard'))
        except Exception as e: db.session.rollback(); flash('Gagal memperbarui data pengguna.', 'danger')
    return render_template('edit_user.html', user=user, other_active_admins_exist=other_admins_exist)

# --- MANAJEMEN PEKERJAAN (JOBS) ---
@admin_bp.route('/jobs')
@admin_required
def jobs():
    lookback = datetime.datetime.utcnow() - datetime.timedelta(hours=current_app.config.get('ADMIN_JOB_LOOKBACK_HOURS', 24))
    all_jobs = Job.query.filter(or_(Job.status.in_(['PENDING', 'STARTED', 'PROGRESS']), Job.finished_at >= lookback)).options(db.joinedload(Job.user)).order_by(Job.created_at.desc()).all()
    return render_template('admin_jobs.html', jobs=all_jobs)

@admin_bp.route('/revoke_task/<task_id>', methods=['POST'])
@admin_required
def revoke_task(task_id):
    try:
        celery_app.control.revoke(task_id, terminate=True, signal='SIGTERM')
        job = db.session.get(Job, task_id)
        if job and job.status not in ['SUCCESS', 'FAILURE', 'REVOKED']:
            job.status = 'REVOKED'; job.result_message = f"Dibatalkan oleh admin {current_user.username}"; job.finished_at = datetime.datetime.utcnow()
            if job.source_media and job.source_media.status in ['processing', 'queued']: job.source_media.status = 'failed_processing'
            db.session.commit(); flash(f"Perintah hentikan untuk task {task_id[:8]}... telah dikirim.", "success")
        elif job: flash(f"Task {task_id[:8]}... sudah selesai (Status: {job.status}).", "info")
    except Exception as e: db.session.rollback(); flash(f"Gagal mengirim perintah hentikan ke task {task_id[:8]}....", "danger")
    return redirect(url_for('admin.jobs'))

@admin_bp.route('/retry_job/<task_id>', methods=['POST'])
@admin_required
def retry_failed_job(task_id):
    job = db.session.get(Job, task_id);
    if not job: flash('Pekerjaan tidak ditemukan.', 'danger'); return redirect(url_for('admin.jobs'))
    if not job.source_media: flash('File sumber untuk pekerjaan ini tidak ditemukan.', 'danger'); return redirect(url_for('admin.jobs'))
    if not job.source_media.server_path or not os.path.exists(job.source_media.server_path):
        job.source_media.status = 'failed_file_missing'; db.session.commit()
        flash('File fisik sumber hilang, tidak bisa retry.', 'danger'); return redirect(url_for('admin.jobs'))
    try:
        settings = json.loads(job.settings_json); user_owner = job.user
        if not user_owner: flash(f"Pemilik pekerjaan (user_id: {job.user_id}) tidak ditemukan lagi.", 'danger'); return redirect(url_for('admin.jobs'))
        active_jobs = Job.query.filter(Job.user_id == user_owner.id, Job.status.in_(['PENDING', 'STARTED', 'PROGRESS'])).count()
        if active_jobs >= user_owner.concurrency_limit: flash(f"Gagal: Pengguna {user_owner.username} sudah capai batas proses.", "warning"); return redirect(url_for('admin.jobs'))
        success, message = _create_retry_task_helper(settings, job.source_media, user_owner, current_app.logger)
        if success: db.session.commit(); flash(message, 'success')
        else: db.session.rollback(); flash(message, 'danger')
    except (json.JSONDecodeError, TypeError): flash('Pengaturan pekerjaan lama rusak.', 'danger')
    return redirect(url_for('admin.jobs'))

@admin_bp.route('/delete_job_files/<task_id>', methods=['POST'])
@admin_required
def delete_job_files(task_id):
    """Menghapus file hasil dari sebuah pekerjaan, tetapi menyimpan record pekerjaan."""
    job = db.session.get(Job, task_id)
    if not job:
        flash('Pekerjaan tidak ditemukan.', 'danger')
        return redirect(url_for('admin.jobs'))

    if job.status != 'SUCCESS':
        flash('Hanya file dari pekerjaan yang SUKSES yang bisa dihapus.', 'warning')
        return redirect(url_for('admin.jobs'))

    try:
        import shutil
        processed_folder = current_app.config.get('PROCESSED_FOLDER')
        result_data = job.get_result_dict()
        files_deleted = False

        if result_data.get('type') in ['video_penuh', 'bundle', 'hightlight_combined', 'clips_cut_combined']:
            filename = result_data.get('filename') or result_data.get('output_filename')
            if filename:
                file_path = os.path.join(processed_folder, filename)
                if os.path.exists(file_path):
                    os.remove(file_path)
                    files_deleted = True
        elif result_data.get('type') in ['hightlight', 'clips_cut']:
            clips = result_data.get('clips', [])
            if clips:
                clip_dir_rel = os.path.dirname(clips[0].get('filename', ''))
                if clip_dir_rel:
                    full_clip_dir_path = os.path.join(processed_folder, clip_dir_rel)
                    if os.path.isdir(full_clip_dir_path):
                        shutil.rmtree(full_clip_dir_path)
                        files_deleted = True

        if files_deleted:
            job.status = 'ARCHIVED'
            job.result_message = '{"status": "archived", "message": "Files deleted by admin."}'
            db.session.commit()
            flash(f'File hasil untuk pekerjaan {job.id[:8]}... telah dihapus.', 'success')
        else:
            flash('Tidak ada file hasil yang ditemukan untuk dihapus.', 'info')

    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat menghapus file: {e}', 'danger')
        current_app.logger.error(f"Error deleting files for job {task_id}: {e}", exc_info=True)

    return redirect(url_for('admin.jobs'))

@admin_bp.route('/tasks/bulk-revoke', methods=['POST'])
@admin_required
def bulk_revoke_tasks():
    """Menghentikan paksa beberapa pekerjaan sekaligus."""
    try:
        data = request.get_json()
        if not data or not isinstance(data.get('task_ids'), list) or not data['task_ids']:
            return jsonify(status='error', message='Data tidak valid atau tidak ada item yang dipilih.'), 400

        task_ids = data['task_ids']
        revoked_count = 0

        for task_id in task_ids:
            try:
                celery_app.control.revoke(task_id, terminate=True, signal='SIGTERM')
                job = db.session.get(Job, task_id)
                if job and job.status not in ['SUCCESS', 'FAILURE', 'REVOKED']:
                    job.status = 'REVOKED'
                    job.result_message = f"Dibatalkan oleh admin {current_user.username} (bulk action)"
                    job.finished_at = datetime.datetime.utcnow()

                    if job.source_media and job.source_media.status in ['processing', 'queued']:
                        job.source_media.status = 'failed_processing'

                    db.session.add(job)
                    revoked_count += 1
            except Exception as e:
                current_app.logger.error(f"Failed to revoke task {task_id}: {e}")
                continue

        db.session.commit()
        return jsonify(status='success', message=f'{revoked_count} pekerjaan berhasil dihentikan.'), 200
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error in bulk_revoke_tasks: {e}", exc_info=True)
        return jsonify(status='error', message='Terjadi kesalahan saat menghentikan pekerjaan.'), 500

@admin_bp.route('/delete_job_record/<task_id>', methods=['POST'])
@admin_required
def delete_job_record(task_id):
    """Menghapus record pekerjaan DAN semua file hasil yang terkait secara permanen."""
    job = db.session.get(Job, task_id)
    if not job:
        flash('Pekerjaan tidak ditemukan.', 'danger')
        return redirect(url_for('admin.jobs'))

    try:
        import shutil
        processed_folder = current_app.config.get('PROCESSED_FOLDER')

        # Hapus file hasil terlebih dahulu. Jika gagal, seluruh operasi akan dibatalkan.
        result_data = job.get_result_dict()
        if result_data.get('type') in ['video_penuh', 'bundle', 'hightlight_combined', 'clips_cut_combined']:
            filename = result_data.get('filename') or result_data.get('output_filename')
            if filename:
                file_path = os.path.join(processed_folder, filename)
                if os.path.exists(file_path):
                    os.remove(file_path)
                    current_app.logger.info(f"Admin {current_user.username} deleted job output file: {file_path}")
        elif result_data.get('type') in ['hightlight', 'clips_cut']:
            clips = result_data.get('clips', [])
            if clips and clips[0].get('filename'):
                clip_dir_rel = os.path.dirname(clips[0].get('filename'))
                if clip_dir_rel:
                    full_clip_dir_path = os.path.join(processed_folder, clip_dir_rel)
                    if os.path.isdir(full_clip_dir_path):
                        shutil.rmtree(full_clip_dir_path)
                        current_app.logger.info(f"Admin {current_user.username} deleted job output directory: {full_clip_dir_path}")

        # Hanya hapus record DB jika penghapusan file berhasil
        db.session.delete(job)
        db.session.commit()
        flash(f'Pekerjaan {job.id[:8]}... dan file terkait telah dihapus permanen.', 'success')

    except Exception as e:
        db.session.rollback()
        flash(f'Terjadi kesalahan saat menghapus pekerjaan: {e}', 'danger')
        current_app.logger.error(f"Error deleting job record {task_id}: {e}", exc_info=True)

    return redirect(url_for('admin.jobs'))

@admin_bp.route('/jobs/delete-all-finished', methods=['POST'])
@admin_required
def delete_all_finished_jobs():
    """Menghapus SEMUA pekerjaan yang telah selesai (SUCCESS, FAILURE, REVOKED, ARCHIVED) dan file-filenya."""
    finished_jobs = Job.query.filter(Job.status.in_(['SUCCESS', 'FAILURE', 'REVOKED', 'ARCHIVED'])).all()
    if not finished_jobs:
        flash('Tidak ada pekerjaan selesai yang bisa dihapus.', 'info')
        return redirect(url_for('admin.jobs'))

    deleted_count = 0
    errors = []
    processed_folder = current_app.config.get('PROCESSED_FOLDER')
    import shutil

    for job in finished_jobs:
        try:
            # Hapus file hasil terlebih dahulu
            result_data = job.get_result_dict()
            if result_data.get('type') in ['video_penuh', 'bundle', 'hightlight_combined', 'clips_cut_combined']:
                filename = result_data.get('filename') or result_data.get('output_filename')
                if filename:
                    file_path = os.path.join(processed_folder, filename)
                    if os.path.exists(file_path): os.remove(file_path)
            elif result_data.get('type') in ['hightlight', 'clips_cut']:
                clips = result_data.get('clips', [])
                if clips and clips[0].get('filename'):
                    clip_dir_rel = os.path.dirname(clips[0].get('filename'))
                    if clip_dir_rel:
                        full_clip_dir_path = os.path.join(processed_folder, clip_dir_rel)
                        if os.path.isdir(full_clip_dir_path): shutil.rmtree(full_clip_dir_path)

            # Jika penghapusan file berhasil, hapus record DB
            db.session.delete(job)
            deleted_count += 1
        except Exception as e:
            db.session.rollback() # Batalkan penghapusan job saat ini jika file gagal dihapus
            error_msg = f"Gagal menghapus pekerjaan {job.id[:8]}: {e}"
            current_app.logger.error(error_msg, exc_info=True)
            errors.append(error_msg)
            # Lanjutkan ke pekerjaan berikutnya
            continue

    try:
        db.session.commit() # Commit semua penghapusan yang berhasil
        if deleted_count > 0:
            flash(f'{deleted_count} pekerjaan yang telah selesai berhasil dihapus secara permanen.', 'success')
        if errors:
            flash(f'Beberapa pekerjaan gagal dihapus: {"; ".join(errors)}', 'danger')
        elif deleted_count == 0 and not errors:
             flash('Tidak ada file pekerjaan yang ditemukan untuk dihapus.', 'info')
    except Exception as e:
        flash(f'Terjadi kesalahan saat menyimpan perubahan ke database: {e}', 'danger')

    return redirect(url_for('admin.jobs'))

# --- MANAJEMEN PUSTAKA MEDIA ---
@admin_bp.route('/media_library')
@admin_required
def manage_shared_media():
    page = request.args.get('page', 1, type=int); per_page = current_app.config.get('ADMIN_ITEMS_PER_PAGE', 20)
    media_pagination = SharedMedia.query.order_by(SharedMedia.media_type, SharedMedia.display_name).paginate(page=page, per_page=per_page, error_out=False)
    for item in media_pagination.items:
        if item.filename:
            static_path = f"shared_media/{item.media_type}/{item.filename}"
            item.effective_url = url_for('static', filename=static_path)
        else:
            item.effective_url = item.direct_stream_url or None
    return render_template('admin_media_library.html', pagination=media_pagination, media_items=media_pagination.items)

@admin_bp.route('/media/form', defaults={'media_id': None}, methods=['GET', 'POST'])
@admin_bp.route('/media/form/<int:media_id>', methods=['GET', 'POST'])
@admin_required
def media_form(media_id):
    media_item = db.session.get(SharedMedia, media_id) if media_id else None
    if media_id and not media_item: flash('Media tidak ditemukan.', 'danger'); return redirect(url_for('admin.manage_shared_media'))
    if request.method == 'POST':
        target = media_item or SharedMedia(is_manual_entry=True)
        target.display_name = _get_form_value('display_name', '', str)
        if not target.display_name: flash('Nama Tampilan wajib diisi.', 'danger'); return render_template('admin_manage_media_form.html', media_item=media_item, form_data=request.form, action='edit' if media_id else 'add', title='Edit Media' if media_id else 'Tambah Media')
        target.media_type = _get_form_value('media_type', 'audio', str, ['audio', 'overlay_image']); target.title = _get_form_value('title', None, str)
        target.uploader_artist = _get_form_value('uploader_artist', None, str); target.description = _get_form_value('description', None, str)
        target.duration_seconds = _get_form_value('duration_seconds', None, int); target.source_webpage_url = _get_form_value('source_webpage_url', None, str)
        target.direct_stream_url = _get_form_value('direct_stream_url', None, str); target.thumbnail_url = _get_form_value('thumbnail_url', None, str)
        target.is_verified = 'is_verified_admin' in request.form
        uploaded_file = request.files.get('media_file_upload_manual')
        if uploaded_file and uploaded_file.filename:
            target_folder = os.path.join(current_app.config['SHARED_MEDIA_FOLDER'], target.media_type); os.makedirs(target_folder, exist_ok=True)
            ext = os.path.splitext(uploaded_file.filename)[1]; unique_filename = f"{uuid.uuid4().hex}{ext}"
            # Safely handle old file deletion
            old_path = None
            if target.filename:
                old_path = os.path.join(target_folder, target.filename)
                if os.path.exists(old_path):
                    os.remove(old_path)
            uploaded_file.save(os.path.join(target_folder, unique_filename)); target.filename = unique_filename
        if not media_id: db.session.add(target)
        try: db.session.commit(); flash(f'Media "{target.display_name}" berhasil disimpan.', 'success'); return redirect(url_for('admin.manage_shared_media'))
        except Exception as e: db.session.rollback(); flash(f'Gagal simpan ke database: {e}', 'danger')
    return render_template('admin_manage_media_form.html', media_item=media_item, form_data=media_item or {}, action='edit' if media_id else 'add', title='Edit Media' if media_id else 'Tambah Media')

@admin_bp.route('/media/bulk-delete', methods=['POST'])
@admin_required
def bulk_delete_media():
    """Menghapus beberapa media dari pustaka sekaligus."""
    try:
        data = request.get_json()
        if not data or not isinstance(data.get('media_ids'), list) or not data['media_ids']:
            return jsonify(status='error', message='Data tidak valid atau tidak ada item yang dipilih.'), 400

        media_ids = data['media_ids']
        deleted_count = 0

        for media_id in media_ids:
            media_item = db.session.get(SharedMedia, media_id)
            if not media_item:
                continue

            # Hapus file fisik jika ada
            if media_item.filename:
                try:
                    file_path = os.path.join(current_app.config['SHARED_MEDIA_FOLDER'], media_item.media_type, media_item.filename)
                    if os.path.exists(file_path):
                        os.remove(file_path)
                        current_app.logger.info(f"Deleted shared media file: {file_path} by admin {current_user.username}")
                except Exception as e:
                    current_app.logger.error(f"Failed to delete shared media file {media_item.filename}: {e}")

            db.session.delete(media_item)
            deleted_count += 1

        db.session.commit()
        return jsonify(status='success', message=f'{deleted_count} media berhasil dihapus dari pustaka.'), 200
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error in bulk_delete_media: {e}", exc_info=True)
        return jsonify(status='error', message='Terjadi kesalahan saat menghapus media.'), 500

# --- MANAJEMEN FILE SUMBER (SourceMedia) ---
@admin_bp.route('/source_media_items')
@admin_required
def admin_source_media():
    page = request.args.get('page', 1, type=int); per_page = current_app.config.get('ADMIN_ITEMS_PER_PAGE', 20)
    query = SourceMedia.query.options(db.joinedload(SourceMedia.uploader))
    filters = {'filename': request.args.get('filename', '').strip(), 'user_id': request.args.get('user_id', type=int), 'status': request.args.get('status', '').strip()}
    if filters['filename']: query = query.filter(SourceMedia.original_filename.ilike(f"%{filters['filename']}%"))
    if filters['user_id']: query = query.filter_by(user_id=filters['user_id'])
    if filters['status']: query = query.filter_by(status=filters['status'])
    pagination = query.order_by(SourceMedia.created_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
    for item in pagination.items:
        item.file_exists_on_server = os.path.exists(item.server_path) if item.server_path else False
        if not item.file_exists_on_server and item.server_path and item.status not in ['success', 'failed_file_missing']:
            item.status = 'failed_file_missing'; item.error_message = "File fisik hilang (dideteksi admin panel)."; db.session.add(item)
    if db.session.dirty: db.session.commit()
    users = User.query.order_by(User.username).all()
    return render_template('admin_source_media.html', source_items=pagination.items, pagination=pagination, users_for_filter=users, current_filters=filters)

@admin_bp.route('/source_media_items/delete/<int:item_id>', methods=['POST'])
@admin_required
def delete_source_media_item_admin(item_id):
    smi = db.session.get(SourceMedia, item_id)
    if not smi:
        flash('Item tidak ditemukan.', 'danger')
        return redirect(request.referrer or url_for('admin.admin_source_media'))
    if smi.status in ['processing', 'queued']:
        flash('Tidak bisa hapus file yang sedang diproses.', 'warning')
        return redirect(request.referrer or url_for('admin.admin_source_media'))

    filename_msg = smi.original_filename

    # Hapus file fisik jika ada
    if smi.server_path and os.path.exists(smi.server_path):
        try:
            os.remove(smi.server_path)
        except OSError as e:
            flash(f'Gagal hapus file fisik: {e}', 'warning')
            # Lanjutkan untuk menghapus record DB meskipun file fisik gagal dihapus

    try:
        db.session.delete(smi)
        db.session.commit()
        flash(f'Item "{filename_msg}" (ID: {item_id}) telah dihapus.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Gagal menghapus item dari database: {e}', 'danger')

    return redirect(request.referrer or url_for('admin.admin_source_media'))

@admin_bp.route('/source_media_items/retry/<int:item_id>', methods=['POST'])
@admin_required
def retry_failed_smi_admin(item_id):
    smi = db.session.get(SourceMedia, item_id)
    if not smi: flash('Item tidak ditemukan.', 'danger'); return redirect(request.referrer or url_for('admin.admin_source_media'))
    if not smi.server_path or not os.path.exists(smi.server_path):
        smi.status = 'failed_file_missing'; db.session.commit(); flash(f'File fisik untuk "{smi.original_filename}" hilang.', 'danger'); return redirect(request.referrer or url_for('admin.admin_source_media'))
    user_owner = smi.uploader
    if not user_owner: flash('Pemilik item tidak ditemukan.', 'danger'); return redirect(request.referrer or url_for('admin.admin_source_media'))
    last_job = smi.get_latest_job()
    if not last_job or not last_job.settings_json: flash('Tidak ada pengaturan dari job sebelumnya.', 'danger'); return redirect(request.referrer or url_for('admin.admin_source_media'))
    try:
        settings = json.loads(last_job.settings_json)
        success, message = _create_retry_task_helper(settings, smi, user_owner, current_app.logger)
        if success: db.session.commit(); flash(message, 'success')
        else: db.session.rollback(); flash(message, 'danger')
    except (json.JSONDecodeError, TypeError): flash('Pengaturan job sebelumnya rusak.', 'danger')
    return redirect(request.referrer or url_for('admin.admin_source_media'))

@admin_bp.route('/source-media/bulk-delete', methods=['POST'])
@admin_required
def bulk_delete_source_media():
    """Menghapus beberapa file sumber sekaligus."""
    try:
        data = request.get_json()
        if not data or not isinstance(data.get('item_ids'), list) or not data['item_ids']:
            return jsonify(status='error', message='Data tidak valid atau tidak ada item yang dipilih.'), 400

        item_ids = data['item_ids']
        deleted_count = 0
        skipped_count = 0

        for item_id in item_ids:
            smi = db.session.get(SourceMedia, item_id)
            if not smi:
                continue

            # Skip items that are currently being processed
            if smi.status in ['processing', 'queued']:
                skipped_count += 1
                continue

            # Hapus file fisik jika ada
            if smi.server_path and os.path.exists(smi.server_path):
                try:
                    os.remove(smi.server_path)
                    current_app.logger.info(f"Deleted source media file: {smi.server_path} by admin {current_user.username}")
                except OSError as e:
                    current_app.logger.error(f"Failed to delete source media file {smi.server_path}: {e}")

            db.session.delete(smi)
            deleted_count += 1

        db.session.commit()

        message = f'{deleted_count} file sumber berhasil dihapus.'
        if skipped_count > 0:
            message += f' {skipped_count} file dilewati karena sedang diproses.'

        return jsonify(status='success', message=message), 200
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error in bulk_delete_source_media: {e}", exc_info=True)
        return jsonify(status='error', message='Terjadi kesalahan saat menghapus file sumber.'), 500

# --- MANAJEMEN KONFIGURASI APLIKASI ---

# --- FILE MANAGER ---
def get_human_readable_size(size, decimal_places=2):
    if size is None: return ""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size < 1024.0:
            break
        size /= 1024.0
    return f"{size:.{decimal_places}f} {unit}"

@admin_bp.route('/file_manager')
@admin_required
def file_manager():
    base_path = current_app.instance_path

    # Sanitize and validate the requested subpath
    requested_path = request.args.get('path', '')
    # Prevent directory traversal attacks
    safe_path = os.path.normpath(requested_path).lstrip('.').lstrip('/')
    current_path = os.path.join(base_path, safe_path)

    # Final security check: ensure the resolved path is still within the instance folder
    if not os.path.realpath(current_path).startswith(os.path.realpath(base_path)):
        flash("Akses ditolak: Upaya navigasi di luar folder yang diizinkan.", "danger")
        return redirect(url_for('admin.file_manager'))

    items = []
    try:
        for item_name in os.listdir(current_path):
            # Always hide the database file
            if os.path.join(current_path, item_name) == os.path.join(base_path, 'app.db'):
                continue

            full_path = os.path.join(current_path, item_name)
            stat_info = os.stat(full_path)
            is_dir = os.path.isdir(full_path)

            size = stat_info.st_size if not is_dir else None

            items.append({
                'name': item_name,
                'is_dir': is_dir,
                'size_bytes': size,
                'size_human': get_human_readable_size(size),
                'modified_timestamp': stat_info.st_mtime,
                'modified_human': datetime.datetime.fromtimestamp(stat_info.st_mtime).strftime('%Y-%m-%d %H:%M:%S')
            })

        items.sort(key=lambda x: (not x['is_dir'], x['name'].lower()))

    except FileNotFoundError:
        flash(f"Folder tidak ditemukan: {safe_path}", "danger")
        return redirect(url_for('admin.file_manager'))
    except Exception as e:
        flash(f"Gagal membaca folder: {e}", "danger")
        current_app.logger.error(f"Error reading instance folder path '{safe_path}': {e}", exc_info=True)

    # For breadcrumbs and 'up' button
    path_parts = safe_path.split(os.sep) if safe_path else []

    return render_template('admin_file_manager.html', items=items, current_path=safe_path, path_parts=path_parts)

@admin_bp.route('/file_manager/delete', methods=['POST'])
@admin_required
def file_manager_delete():
    item_name = request.form.get('item_name')
    current_subpath = request.form.get('current_path', '')

    # Security checks
    if not item_name or '..' in item_name or item_name.startswith('/'):
        flash("Nama item tidak valid.", "danger")
        return redirect(url_for('admin.file_manager', path=current_subpath))

    safe_subpath = os.path.normpath(current_subpath).lstrip('.').lstrip('/')
    base_path = current_app.instance_path
    item_path = os.path.join(base_path, safe_subpath, item_name)

    if os.path.realpath(item_path) == os.path.join(base_path, 'app.db'):
        flash("File database tidak dapat dihapus.", "danger")
        return redirect(url_for('admin.file_manager', path=current_subpath))

    if not os.path.realpath(item_path).startswith(os.path.realpath(base_path)):
        flash("Akses ditolak: Upaya penghapusan di luar folder yang diizinkan.", "danger")
        return redirect(url_for('admin.file_manager', path=current_subpath))

    try:
        if os.path.isdir(item_path):
            import shutil
            shutil.rmtree(item_path)
            flash(f"Folder '{item_name}' berhasil dihapus.", "success")
        elif os.path.isfile(item_path):
            os.remove(item_path)
            flash(f"File '{item_name}' berhasil dihapus.", "success")
        else:
            flash(f"Item '{item_name}' tidak ditemukan.", "warning")

    except Exception as e:
        flash(f"Gagal menghapus '{item_name}': {e}", "danger")
        current_app.logger.error(f"Error deleting instance item '{item_name}': {e}", exc_info=True)

    return redirect(url_for('admin.file_manager', path=current_subpath))

@admin_bp.route('/file_manager/bulk_delete', methods=['POST'])
@admin_required
def file_manager_bulk_delete():
    items_to_delete = request.form.getlist('selected_items')
    current_subpath = request.form.get('current_path', '')

    if not items_to_delete:
        flash("Tidak ada item yang dipilih untuk dihapus.", "warning")
        return redirect(url_for('admin.file_manager', path=current_subpath))

    safe_subpath = os.path.normpath(current_subpath).lstrip('.').lstrip('/')
    base_path = current_app.instance_path
    deleted_count = 0
    error_count = 0

    for item_name in items_to_delete:
        # Basic validation for each item
        if not item_name or '..' in item_name or item_name.startswith('/'):
            current_app.logger.warning(f"Skipping invalid item in bulk delete: {item_name}")
            error_count += 1
            continue

        item_path = os.path.join(base_path, safe_subpath, item_name)

        # Security checks
        if os.path.realpath(item_path) == os.path.join(base_path, 'app.db'):
            error_count += 1
            continue
        if not os.path.realpath(item_path).startswith(os.path.realpath(base_path)):
            error_count += 1
            continue

        try:
            if os.path.isdir(item_path):
                import shutil
                shutil.rmtree(item_path)
                deleted_count += 1
            elif os.path.isfile(item_path):
                os.remove(item_path)
                deleted_count += 1
        except Exception as e:
            error_count += 1
            current_app.logger.error(f"Error during bulk delete of '{item_name}': {e}", exc_info=True)

    if deleted_count > 0:
        flash(f"{deleted_count} item berhasil dihapus.", "success")
    if error_count > 0:
        flash(f"{error_count} item gagal dihapus karena kesalahan atau masalah keamanan.", "danger")

    return redirect(url_for('admin.file_manager', path=current_subpath))

@admin_bp.route('/file_manager/edit', methods=['GET'])
@admin_required
def file_manager_edit():
    file_path_req = request.args.get('path', '')
    base_path = current_app.instance_path

    # Security checks
    safe_path = os.path.normpath(file_path_req).lstrip('.').lstrip('/')
    full_path = os.path.join(base_path, safe_path)

    if not os.path.realpath(full_path).startswith(os.path.realpath(base_path)) or '..' in safe_path:
        flash("Akses ditolak.", "danger")
        return redirect(url_for('admin.file_manager'))

    if not os.path.isfile(full_path):
        flash("Item bukan file atau tidak ditemukan.", "danger")
        return redirect(url_for('admin.file_manager'))

    # Prevent editing sensitive or very large files
    if os.path.basename(full_path) == 'app.db':
        flash("File database tidak dapat diedit.", "danger")
        return redirect(url_for('admin.file_manager'))

    try:
        file_size = os.path.getsize(full_path)
        if file_size > 1 * 1024 * 1024: # 1 MB limit for editing
            flash("File terlalu besar untuk diedit di browser.", "warning")
            return redirect(url_for('admin.file_manager', path=os.path.dirname(safe_path)))

        with open(full_path, 'r', encoding='utf-8', errors='ignore') as f:
            file_content = f.read()
    except Exception as e:
        flash(f"Gagal membaca file: {e}", "danger")
        return redirect(url_for('admin.file_manager', path=os.path.dirname(safe_path)))

    parent_path = os.path.dirname(safe_path)
    return render_template('admin_file_editor.html', file_path=safe_path, file_content=file_content, parent_path=parent_path)

@admin_bp.route('/file_manager/view/<path:path>')
@admin_required
def file_manager_serve_file(path):
    from flask import Response, send_file
    import re

    base_path = current_app.instance_path
    safe_path = os.path.normpath(path).lstrip('.').lstrip('/')
    full_path = os.path.join(base_path, safe_path)

    if not os.path.realpath(full_path).startswith(os.path.realpath(base_path)) or not os.path.isfile(full_path):
        return "Access denied or file not found", 404

    range_header = request.headers.get('Range', None)
    if not range_header:
        return send_file(full_path)

    size = os.path.getsize(full_path)
    byte1, byte2 = 0, None

    m = re.search(r'(\d+)-(\d*)', range_header)
    g = m.groups()

    if g[0]: byte1 = int(g[0])
    if g[1]: byte2 = int(g[1])

    length = size - byte1
    if byte2 is not None:
        length = byte2 - byte1 + 1

    data = None
    with open(full_path, 'rb') as f:
        f.seek(byte1)
        data = f.read(length)

    rv = Response(data, 206, mimetype="video/mp4", content_type="video/mp4", direct_passthrough=True)
    rv.headers.add('Content-Range', f'bytes {byte1}-{byte1 + len(data) - 1}/{size}')
    rv.headers.add('Accept-Ranges', 'bytes')
    return rv

@admin_bp.route('/file_manager/save', methods=['POST'])
@admin_required
def file_manager_save():
    file_path_req = request.form.get('file_path', '')
    file_content = request.form.get('file_content', '')
    base_path = current_app.instance_path

    # Security checks
    safe_path = os.path.normpath(file_path_req).lstrip('.').lstrip('/')
    full_path = os.path.join(base_path, safe_path)

    if not os.path.realpath(full_path).startswith(os.path.realpath(base_path)) or '..' in safe_path:
        flash("Akses ditolak.", "danger")
        return redirect(url_for('admin.file_manager'))

    if os.path.basename(full_path) == 'app.db':
        flash("File database tidak dapat diubah.", "danger")
        return redirect(url_for('admin.file_manager'))

    try:
        with open(full_path, 'w', encoding='utf-8') as f:
            f.write(file_content)
        flash(f"File '{os.path.basename(safe_path)}' berhasil disimpan.", "success")
    except Exception as e:
        flash(f"Gagal menyimpan file: {e}", "danger")

    parent_path = os.path.dirname(safe_path)
    return redirect(url_for('admin.file_manager', path=parent_path))


# --- AI SCRIPT SCRUB LIST ---
@admin_bp.route('/scrub_list', methods=['GET'])
@admin_required
def manage_scrub_list():
    terms = ScrubTerm.query.order_by(ScrubTerm.term).all()
    return render_template('admin_scrub_list.html', terms=terms)

@admin_bp.route('/scrub_list/add', methods=['POST'])
@admin_required
def add_scrub_term():
    term = request.form.get('term', '').strip()
    if not term:
        flash('Kata/frasa tidak boleh kosong.', 'danger')
        return redirect(url_for('admin.manage_scrub_list'))

    existing = ScrubTerm.query.filter(ScrubTerm.term.ilike(term)).first()
    if existing:
        flash(f'"{term}" sudah ada dalam daftar.', 'warning')
        return redirect(url_for('admin.manage_scrub_list'))

    new_term = ScrubTerm(term=term)
    db.session.add(new_term)
    try:
        db.session.commit()
        flash(f'"{term}" berhasil ditambahkan.', 'success')
    except IntegrityError:
        db.session.rollback()
        flash(f'"{term}" sudah ada.', 'warning')
    except Exception as e:
        db.session.rollback()
        flash(f'Gagal menambahkan: {e}', 'danger')

    return redirect(url_for('admin.manage_scrub_list'))

@admin_bp.route('/scrub_list/delete/<int:term_id>', methods=['POST'])
@admin_required
def delete_scrub_term(term_id):
    term = db.session.get(ScrubTerm, term_id)
    if term:
        term_text = term.term
        db.session.delete(term)
        db.session.commit()
        flash(f'"{term_text}" telah dihapus.', 'success')
    else:
        flash('Item tidak ditemukan.', 'danger')
    return redirect(url_for('admin.manage_scrub_list'))


# --- MANAJEMEN KUNCI API ---
@admin_bp.route('/api_keys')
@admin_required
def manage_api_keys():
    keys = ApiKey.query.order_by(ApiKey.service_name, ApiKey.created_at.desc()).all()
    return render_template('admin_api_keys.html', api_keys=keys)

@admin_bp.route('/api_keys/add', methods=['POST'])
@admin_required
def add_api_key():
    service = request.form.get('service_name')
    name = request.form.get('key_name')
    key_value = None

    if not service or not name:
        flash('Layanan dan Nama Kunci wajib diisi.', 'danger')
        return redirect(url_for('admin.manage_api_keys'))

    if service == 'GEMINI' or service == 'GOOGLE_FONTS':
        key_value = request.form.get(f'{service.lower()}_key_value')
        if not key_value:
            flash(f'Kunci API {service.replace("_", " ")} tidak boleh kosong.', 'danger')
            return redirect(url_for('admin.manage_api_keys'))

    elif service == 'GOOGLE_TTS':
        if 'tts_json_file' not in request.files:
            flash('File JSON tidak ditemukan.', 'danger')
            return redirect(url_for('admin.manage_api_keys'))
        file = request.files['tts_json_file']
        if file.filename == '':
            flash('Tidak ada file JSON yang dipilih.', 'danger')
            return redirect(url_for('admin.manage_api_keys'))
        if file and file.filename.endswith('.json'):
            try:
                key_value = file.read().decode('utf-8')
                # Validasi JSON sederhana
                json.loads(key_value)
            except Exception as e:
                flash(f'File JSON tidak valid: {e}', 'danger')
                return redirect(url_for('admin.manage_api_keys'))
        else:
            flash('File harus berekstensi .json', 'danger')
            return redirect(url_for('admin.manage_api_keys'))


    if key_value:
        new_key = ApiKey(service_name=service, key_name=name, key_value=key_value)
        db.session.add(new_key)
        db.session.commit()
        flash(f'Kunci API untuk {service} berhasil ditambahkan.', 'success')
    else:
        flash('Gagal memproses kunci API.', 'danger')

    return redirect(url_for('admin.manage_api_keys'))

@admin_bp.route('/api_keys/delete/<int:key_id>', methods=['POST'])
@admin_required
def delete_api_key(key_id):
    key = db.session.get(ApiKey, key_id)
    if key:
        db.session.delete(key)
        db.session.commit()
        flash(f'Kunci API "{key.key_name}" telah dihapus.', 'success')
    else:
        flash('Kunci API tidak ditemukan.', 'danger')
    return redirect(url_for('admin.manage_api_keys'))

@admin_bp.route('/api_keys/toggle/<int:key_id>', methods=['POST'])
@admin_required
def toggle_api_key(key_id):
    key = db.session.get(ApiKey, key_id)
    if key:
        key.is_active = not key.is_active
        db.session.commit()
        status = "diaktifkan" if key.is_active else "dinonaktifkan"
        flash(f'Kunci API "{key.key_name}" telah {status}.', 'success')
    else:
        flash('Kunci API tidak ditemukan.', 'danger')
    return redirect(url_for('admin.manage_api_keys'))


@admin_bp.route('/api_keys/validate/<int:key_id>', methods=['POST'])
@admin_required
def validate_single_api_key(key_id):
    """Validasi status API key individual."""
    try:
        current_app.logger.info(f"Validating API key ID: {key_id}")

        api_key = db.session.get(ApiKey, key_id)
        if not api_key:
            current_app.logger.error(f"API key {key_id} not found")
            return jsonify({
                'success': False,
                'error': 'API key tidak ditemukan'
            }), 404

        current_app.logger.info(f"Found API key: {api_key.service_name} - {api_key.key_name}")

        if not api_key.is_active:
            current_app.logger.warning(f"API key {key_id} is not active")
            return jsonify({
                'success': False,
                'error': 'API key tidak aktif'
            })

        # Import validation functions based on service type
        if api_key.service_name == 'GEMINI':
            try:
                from ..gemini_services import validate_gemini_api_key
                current_app.logger.info("Calling validate_gemini_api_key function")
                result = validate_gemini_api_key(api_key.key_value)
                current_app.logger.info(f"Gemini validation result: {result}")

                if result.get('valid'):
                    return jsonify({
                        'success': True,
                        'message': 'API key Gemini valid dan dapat digunakan'
                    })
                else:
                    error_msg = result.get("error", "Unknown error")
                    current_app.logger.error(f"Gemini API key validation failed: {error_msg}")
                    return jsonify({
                        'success': False,
                        'error': f'API key Gemini tidak valid: {error_msg}'
                    })

            except ImportError as e:
                current_app.logger.error(f"Import error in Gemini validation: {e}")
                return jsonify({
                    'success': False,
                    'error': f'Import error: {str(e)}'
                }), 500
            except Exception as e:
                current_app.logger.error(f"Error in Gemini validation: {e}", exc_info=True)
                return jsonify({
                    'success': False,
                    'error': f'Error validasi Gemini: {str(e)}'
                }), 500

        elif api_key.service_name == 'GOOGLE_FONTS':
            # Basic validation for Google Fonts API key format
            if api_key.key_value.startswith('AIza') and len(api_key.key_value) > 20:
                return jsonify({
                    'success': True,
                    'message': 'Format API key Google Fonts terlihat benar'
                })
            else:
                return jsonify({
                    'success': False,
                    'error': 'Format API key Google Fonts tidak valid'
                })

        elif api_key.service_name == 'GOOGLE_TTS':
            try:
                import json
                creds_data = json.loads(api_key.key_value)
                if 'type' in creds_data and creds_data.get('type') == 'service_account':
                    return jsonify({
                        'success': True,
                        'message': 'Kredensial Google TTS valid'
                    })
                else:
                    return jsonify({
                        'success': False,
                        'error': 'Format kredensial Google TTS tidak valid'
                    })
            except json.JSONDecodeError:
                return jsonify({
                    'success': False,
                    'error': 'Format JSON kredensial Google TTS tidak valid'
                })


        else:
            return jsonify({
                'success': False,
                'error': f'Validasi untuk service {api_key.service_name} belum diimplementasi'
            })

    except Exception as e:
        current_app.logger.error(f"Unexpected error validating API key {key_id}: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error internal: {str(e)}'
        }), 500


# --- API GEMINI VALIDATION ---
@admin_bp.route('/gemini_api_check')
@admin_required
def gemini_api_check():
    """Halaman untuk pengecekan status API Gemini."""
    from ..gemini_services import validate_gemini_api, check_gemini_api_health

    # Quick health check
    health_result = check_gemini_api_health()

    # Comprehensive validation
    validation_result = validate_gemini_api()

    return render_template('admin_gemini_api_check.html',
                         health_result=health_result,
                         validation_result=validation_result)

@admin_bp.route('/api/gemini_check', methods=['POST'])
@admin_required
def api_gemini_check():
    """API endpoint untuk pengecekan Gemini via AJAX."""
    try:
        from ..gemini_services import validate_gemini_api

        result = validate_gemini_api()

        return jsonify({
            'success': True,
            'result': result
        })
    except Exception as e:
        current_app.logger.error(f"API Gemini check error: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


       
