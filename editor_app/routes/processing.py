# editor_app/routes/processing.py
import uuid
import os
import json
import re
import tempfile
import zipfile
import shutil
from flask import (
    Blueprint, request, jsonify, current_app, send_from_directory, abort, url_for, send_file, after_this_request
)
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from sqlalchemy.exc import IntegrityError
import datetime

from ..models import db, Job, SourceMedia, Preset, WatermarkPreset, ScrubTerm
from ..api_handlers import (
    search_soundcloud as api_search_soundcloud,
    get_google_fonts as api_get_google_fonts,
    get_system_fonts_for_subtitle as api_get_system_fonts_for_subtitle,
    get_soundcloud_stream_url as api_get_soundcloud_stream_url
)
from ..tts_services import get_supported_languages, list_available_voices, synthesize_speech, synthesize_and_combine_speech
from ..gemini_services import generate_chat_response, analyze_video_for_script
from ..autocaption_services import transcribe_audio_to_text
from ..models import SharedMedia
from ..celery_app import celery_app
from ..utils import _get_form_value
from ..tasks_helpers import enqueue_new_job

processing_bp = Blueprint('processing', __name__)

def _save_temp_upload(file_storage, allowed_extensions_key):
    logger = current_app.logger
    if not file_storage or not file_storage.filename:
        return None, "File tidak ada."
    # Preserve Unicode characters in filenames
    import re
    original_fn = re.sub(r'[<>:"/\\|?*]', '_', file_storage.filename)
    if len(original_fn) > 100:
        name_part, ext = os.path.splitext(original_fn)
        original_fn = name_part[:95] + ext
    allowed_exts = current_app.config.get(allowed_extensions_key, set())
    file_ext = original_fn.rsplit('.', 1)[-1].lower() if '.' in original_fn else ''
    if allowed_exts and file_ext not in allowed_exts:
        return None, f"Tipe file tidak diizinkan: .{file_ext}"
    temp_dir = current_app.config['TEMP_UPLOADS_REQUEST_FOLDER']
    os.makedirs(temp_dir, exist_ok=True)
    unique_fn = f"{uuid.uuid4().hex[:12]}_{original_fn}"
    temp_path = os.path.join(temp_dir, unique_fn)
    try:
        file_storage.save(temp_path)
        logger.info(f"Saved temporary upload for request: {temp_path}")
        return temp_path, None
    except Exception as e:
        logger.error(f"Failed to save temporary upload to {temp_path}: {e}", exc_info=True)
        return None, "Gagal menyimpan file sementara di server."

@processing_bp.route('/ajax/upload-source', methods=['POST'])
@login_required
def ajax_upload_source_video():
    logger = current_app.logger
    if 'source_video_file' not in request.files:
        return jsonify(status='error', message='Tidak ada file video dikirim.'), 400
    
    video_file = request.files['source_video_file']
    if not video_file or not video_file.filename:
        return jsonify(status='error', message='File video kosong atau nama tidak valid.'), 400
    
    # Store original filename with Unicode characters for display
    original_display_fn = video_file.filename
    # Keep sanitized filename for filesystem operations, but preserve Unicode characters
    import re
    # Use secure_filename for path safety, but keep Unicode characters
    original_fn = re.sub(r'[<>:"/\\|?*]', '_', video_file.filename)
    # Limit filename length
    if len(original_fn) > 100:
        name_part, ext = os.path.splitext(original_fn)
        original_fn = name_part[:95] + ext
    allowed_ext = current_app.config.get('ALLOWED_VIDEO_EXTENSIONS', set())
    file_ext = original_fn.rsplit('.', 1)[-1].lower() if '.' in original_fn else ''

    if allowed_ext and file_ext not in allowed_ext:
        return jsonify(status='error', message=f'Tipe file tidak diizinkan. Hanya: {", ".join(allowed_ext)}'), 400

    upload_folder = current_app.config['UPLOAD_FOLDER']
    unique_stem = f"{current_user.id}_{uuid.uuid4().hex[:12]}"
    unique_fn = f"{unique_stem}.{file_ext}"
    upload_path = os.path.join(upload_folder, unique_fn)

    try:
        with open(upload_path, 'wb') as f:
            shutil.copyfileobj(video_file, f)

        new_smi = SourceMedia(
            user_id=current_user.id,
            original_filename=original_fn,  # Keep sanitized version for backward compatibility
            display_filename=original_display_fn,  # Store original with Unicode characters
            server_filename=unique_fn,
            server_path=upload_path,
            status='uploaded'
        )
        db.session.add(new_smi)
        db.session.commit()
        
        new_smi.file_exists_on_server = True
        try:
            fs = os.path.getsize(new_smi.server_path)
            if fs > 1073741824: new_smi.size_str = f"{fs / 1073741824:.2f} GB"
            elif fs > 1048576: new_smi.size_str = f"{fs / 1048576:.2f} MB"
            else: new_smi.size_str = f"{fs / 1024:.1f} KB"
        except OSError: new_smi.size_str = "N/A"

        smi_data = {
            'id': new_smi.id,
            'original_filename': new_smi.original_filename,
            'display_filename': new_smi.display_filename or new_smi.original_filename,  # Include display filename for frontend
            'status': new_smi.status,
            'size_str': new_smi.size_str,
            'file_exists_on_server': True
        }
        return jsonify(status='success', message=f'Video "{original_fn}" berhasil diunggah.', smi=smi_data), 201
    except Exception as e:
        db.session.rollback()
        logger.error(f"AJAX Upload Error for '{original_fn}' by user {current_user.id}: {e}", exc_info=True)
        if os.path.exists(upload_path): 
            try: os.remove(upload_path)
            except OSError as e_rm: logger.error(f"Failed to delete partial upload {upload_path}: {e_rm}")
        return jsonify(status='error', message='Gagal menyimpan file di server.'), 500

@processing_bp.route('/process', methods=['POST'])
@login_required
def process():
    logger = current_app.logger
    settings = {key: val for key, val in request.form.items()}
    output_mode = settings.get('ai_output_mode')
    video_layout = settings.get('video_layout')

    smi_ids_str = []
    is_single_job_mode = (output_mode == 'bundle') or (video_layout == 'split_screen_overlay') or (output_mode == 'merge') or (output_mode == 'picture_in_picture')

    if video_layout == 'split_screen_overlay':
        left_id = request.form.get('split_video_left')
        right_id = request.form.get('split_video_right')
        overlay_id = request.form.get('overlay_video')

        if left_id: smi_ids_str.append(left_id)
        if right_id: smi_ids_str.append(right_id)
        if overlay_id: smi_ids_str.append(overlay_id)
    elif output_mode == 'merge':
        # For merge mode, collect videos differently:
        # Video 1 comes from selected checkboxes (SourceMedia), Video 2 comes from dropdown (SharedMedia)
        source_media_ids = request.form.getlist('source_media_ids[]')
        merge_video2_id = request.form.get('merge_video2_source_id')

        # Validate that we have exactly 1 source media and 1 merge video
        if len(source_media_ids) != 1:
            return jsonify(status='error', message='Mode Merge memerlukan tepat 1 video dari "Video Sumber Saya" (checkbox).'), 400
        if not merge_video2_id:
            return jsonify(status='error', message='Mode Merge memerlukan 1 video dari "Pilih Video dari Sumber" (dropdown).'), 400

        # Convert to integers for validation
        try:
            source_media_id = int(source_media_ids[0])
            merge_video2_id_int = int(merge_video2_id)
        except (ValueError, TypeError):
            return jsonify(status='error', message='ID video tidak valid.'), 400

        # Check if merge video exists in SharedMedia
        merge_video = SharedMedia.query.filter(
            SharedMedia.id == merge_video2_id_int,
            SharedMedia.media_type == 'merge_video'
        ).first()

        if not merge_video:
            return jsonify(status='error', message='Video merge dari dropdown tidak ditemukan atau tidak valid.'), 404

        # Use source_media_ids for the query (only the checkbox selected video)
        smi_ids_str = source_media_ids
    else:
        smi_ids_str = request.form.getlist('source_media_ids[]')

    if not smi_ids_str:
        return jsonify(status='error', message='Pilih setidaknya satu video sumber.'), 400

    try:
        smi_ids_int = [int(id_s) for id_s in smi_ids_str if id_s]
    except (ValueError, TypeError):
        return jsonify(status='error', message='ID video sumber tidak valid.'), 400

    active_jobs_count = Job.query.filter(Job.user_id == current_user.id, Job.status.in_(['PENDING', 'STARTED', 'PROGRESS'])).count()
    available_slots = current_user.concurrency_limit - active_jobs_count
    
    # Secara eksplisit tambahkan pengaturan autocaption untuk memastikan semuanya ada
    settings['autocaption_enabled'] = 'autocaption_enabled' in request.form
    settings['caption_font_family'] = request.form.get('caption_font_family', 'Arial')
    settings['caption_position'] = request.form.get('caption_position', 'bottom')
    settings['caption_words_per_group'] = request.form.get('caption_words_per_group', '1')
    settings['caption_effect'] = request.form.get('caption_effect', 'none')
    settings['caption_highlight_color'] = request.form.get('caption_highlight_color', '#FFFF00')
    settings['caption_outline_width'] = request.form.get('caption_outline_width', 2)
    settings['caption_outline_color'] = request.form.get('caption_outline_color', '#000000')
    settings['caption_shadow_distance'] = request.form.get('caption_shadow_distance', 2)
    settings['caption_shadow_color'] = request.form.get('caption_shadow_color', '#000000')
    settings['autothumbnail_enabled'] = 'autothumbnail_enabled' in request.form
    logger.info(f"AUTOTHUMBNAIL_ENABLED from form: {settings['autothumbnail_enabled']}")

    # Secara eksplisit tambahkan pengaturan auto translate untuk memastikan semuanya ada
    settings['auto_translate_enabled'] = 'auto_translate_enabled' in request.form
    settings['target_language'] = request.form.get('target_language', 'en')
    logger.info(f"AUTO_TRANSLATE_ENABLED from form: {settings['auto_translate_enabled']}, TARGET_LANGUAGE: {settings['target_language']}")

    # Secara eksplisit tambahkan pengaturan video effects
    settings['video_effects_enabled'] = 'video_effects_enabled' in request.form
    settings['video_filter'] = request.form.get('video_filter', 'none')
    settings['video_filter_intensity'] = int(request.form.get('video_filter_intensity', 100))
    logger.info(f"VIDEO_EFFECTS_ENABLED from form: {settings['video_effects_enabled']}")

    # Logika untuk slot konkurensi
    if is_single_job_mode:
        if available_slots < 1:
            return jsonify(status='error', message=f"Slot proses tidak cukup. Anda memerlukan 1 slot untuk mode ini."), 429
    elif output_mode == 'picture_in_picture' and len(smi_ids_int) != 2:
        return jsonify(status='error', message='Picture-in-Picture mode memerlukan tepat 2 video. Silakan pilih 2 video untuk digabungkan.'), 400
    else:
        if len(smi_ids_int) > available_slots:
            return jsonify(status='error', message=f"Slot proses tidak cukup. Anda memiliki {available_slots} slot tersisa."), 429

    if settings.get('audio_mode') == 'replace' and settings.get('audio_source') == 'local' and 'local_audio_file' in request.files:
        path, err = _save_temp_upload(request.files['local_audio_file'], 'ALLOWED_AUDIO_EXTENSIONS')
        if err: return jsonify(status='error', message=f"Audio Upload Error: {err}"), 400
        settings['local_audio_path'] = path

    if settings.get('watermark_type') == 'image' and 'watermark_image_upload' in request.files:
        path, err = _save_temp_upload(request.files['watermark_image_upload'], 'ALLOWED_IMAGE_EXTENSIONS')
        if err: return jsonify(status='error', message=f"Watermark Upload Error: {err}"), 400
        settings['watermark_image_upload_path'] = path
    
    smi_to_process = SourceMedia.query.filter(
        SourceMedia.id.in_(smi_ids_int), 
        SourceMedia.user_id == current_user.id
    ).all()
    
    if len(smi_to_process) != len(smi_ids_int):
        return jsonify(status='error', message='Satu atau lebih video sumber tidak ditemukan atau bukan milik Anda.'), 404

    # --- Logika Baru untuk Mode 'bundle', 'split_screen_overlay', 'merge', dan 'picture_in_picture' ---
    if is_single_job_mode:
        job_settings = settings.copy()

        if video_layout == 'split_screen_overlay':
            if len(smi_to_process) != 3:
                return jsonify(status='error', message='Pilih tepat tiga video untuk mode Split Screen.'), 400
            job_name = "Split Screen + Overlay"
        elif output_mode == 'merge':
            # For merge mode, we have 1 source media and 1 merge video from dropdown
            if len(smi_to_process) != 1:
                return jsonify(status='error', message='Mode Merge memerlukan tepat 1 video dari checkbox dan 1 video dari dropdown.'), 400

            # Get the merge video ID from the form and validate it
            merge_video2_id = request.form.get('merge_video2_source_id')
            if not merge_video2_id:
                return jsonify(status='error', message='Video kedua dari dropdown tidak dipilih.'), 400

            try:
                merge_video2_id_int = int(merge_video2_id)
            except (ValueError, TypeError):
                return jsonify(status='error', message='ID video merge tidak valid.'), 400

            job_name = "Merge Video"
            job_settings['input_video_paths'] = [smi.server_path for smi in smi_to_process]  # Only source media path
            job_settings['merge_smi_ids'] = [smi.id for smi in smi_to_process]  # Only source media ID
            job_settings['merge_video2_id'] = merge_video2_id_int  # SharedMedia ID for video 2
            job_settings['merge_video1_position'] = settings.get('merge_video1_position', 'top')  # Default: video 1 di atas/kiri
        elif output_mode == 'picture_in_picture':
            if len(smi_to_process) != 2:
                return jsonify(status='error', message='Pilih tepat dua video untuk mode Picture-in-Picture.'), 400
            job_name = "Picture-in-Picture"
            job_settings['input_video_paths'] = [smi.server_path for smi in smi_to_process]
            job_settings['pip_smi_ids'] = [smi.id for smi in smi_to_process]  # Simpan mapping untuk UI cleanup
        else: # bundle mode
            if len(smi_to_process) < 2:
                return jsonify(status='error', message='Pilih setidaknya dua video untuk digabungkan.'), 400
            job_name = f"Gabungan dari {len(smi_to_process)} video"
            job_settings['input_video_paths'] = [smi.server_path for smi in smi_to_process]

        job_settings['source_media_ids_for_job'] = [smi.id for smi in smi_to_process]
        reference_smi = smi_to_process[0]

        success, msg = enqueue_new_job(reference_smi, job_settings, current_user, logger, db.session, job_name=job_name)

        if success:
            task_id = reference_smi.last_job_id_processed
            success_queue = []
            for i, smi in enumerate(smi_to_process):
                if output_mode == 'merge':
                    # For merge mode, mark videos as processing since they're being merged
                    smi.status = 'processing'
                elif output_mode == 'picture_in_picture':
                    # For picture-in-picture mode, mark videos as processing since they're being combined
                    smi.status = 'processing'
                else:
                    smi.status = 'queued'
                smi.last_job_id_processed = task_id
                smi.error_message = None
                db.session.add(smi)
                success_queue.append({'id': smi.id, 'status': smi.status, 'original_filename': smi.original_filename, 'task_id': task_id})
            db.session.commit()
            
            return jsonify(status='started', message=f"Pekerjaan '{job_name}' berhasil dikirim.", processed_smi_info=success_queue, task_ids=[task_id], total_videos_queued=1, errors=[])
        else:
            return jsonify(status='error', message=f"Gagal mengirim pekerjaan '{job_name}': {msg}"), 500

    # --- Logika Lama untuk mode lain (satu pekerjaan per video) ---
    else:
        success_queue, failed_queue = [], []
        for smi in smi_to_process:
            if smi.status in ['processing', 'queued']:
                failed_queue.append(f"'{smi.original_filename}' sudah dalam proses/antrian.")
                continue
            if not smi.server_path or not os.path.exists(smi.server_path):
                smi.status = 'failed_file_missing'; smi.error_message = "File fisik hilang saat akan diproses."; db.session.add(smi)
                failed_queue.append(f"'{smi.original_filename}' gagal: file fisik hilang.")
                continue
            
            success, msg = enqueue_new_job(smi, settings.copy(), current_user, logger, db.session)
            if success:
                success_queue.append({'id': smi.id, 'status': smi.status, 'original_filename': smi.original_filename, 'task_id': smi.last_job_id_processed})
            else:
                failed_queue.append(f"'{smi.original_filename}': {msg}")

        if not success_queue:
            db.session.commit() # Commit status file yang hilang
            return jsonify(status='error', message=f'Tidak ada pekerjaan yang berhasil dikirim. Error: {"; ".join(failed_queue)}'), 400
        
        db.session.commit()
        return jsonify(status='started', message=f"{len(success_queue)} pekerjaan berhasil dikirim.", processed_smi_info=success_queue, task_ids=[item['task_id'] for item in success_queue], total_videos_queued=len(success_queue), errors=failed_queue)


@processing_bp.route('/status/<task_id>')
@login_required
def task_status(task_id):
    task = celery_app.AsyncResult(task_id)
    response = {'state': task.state, 'info': {}}
    
    task_info = task.info if isinstance(task.info, dict) else {'status': str(task.info)}
    response['info'] = task_info

    if task.state == 'FAILURE' and 'error' not in response['info']:
        response['info']['error'] = str(task.info)

    job_db = db.session.get(Job, task_id)
    if job_db and (job_db.user_id == current_user.id or current_user.is_admin):
        if not response['info'].get('original_filename'):
            response['info']['original_filename'] = job_db.original_filename
        
        if task.state == 'SUCCESS':
            # Ambil hasil lengkap dari DB untuk memastikan semua data ada
            result_data = job_db.get_result_dict()
            # Gabungkan dengan info yang ada dari task, beri prioritas pada data dari DB
            if 'result' not in response['info']:
                response['info']['result'] = {}
            response['info']['result'].update(result_data)

            # Sertakan settings untuk UI cleanup (misalnya merge_smi_ids)
            try:
                settings = json.loads(job_db.settings_json)
                response['info']['settings'] = settings
            except Exception as e:
                current_app.logger.warning(f"Could not parse settings for job {task_id}: {e}")

            # Jika ini adalah pekerjaan bundle, merge, atau picture-in-picture yang berhasil, perbarui status SMI yang terlibat
            if result_data.get('type') in ['bundle', 'merge', 'picture_in_picture']:
                try:
                    settings = json.loads(job_db.settings_json)
                    if result_data.get('type') == 'bundle':
                        smi_ids = settings.get('source_media_ids_for_job', [])
                    elif result_data.get('type') == 'merge':
                        smi_ids = settings.get('merge_smi_ids', [])
                    elif result_data.get('type') == 'picture_in_picture':
                        smi_ids = settings.get('pip_smi_ids', [])
                    if smi_ids:
                        SourceMedia.query.filter(SourceMedia.id.in_(smi_ids)).update({'status': 'success'}, synchronize_session=False)
                        db.session.commit()
                        current_app.logger.info(f"Updated status to 'success' for SMIs {smi_ids} of {result_data.get('type')} job {task_id}")
                except Exception as e:
                    current_app.logger.error(f"Failed to update SMI status for {result_data.get('type')} job {task_id}: {e}")
                    db.session.rollback()

    return jsonify(response)

@processing_bp.route('/cancel/<task_id>', methods=['POST'])
@login_required
def cancel_task(task_id):
    """Membatalkan tugas yang sedang berjalan."""
    logger = current_app.logger
    
    # Verifikasi bahwa tugas ada dan milik pengguna yang sedang login
    job_db = db.session.get(Job, task_id)
    if not job_db:
        return jsonify(status='error', message='Tugas tidak ditemukan.'), 404
    
    if job_db.user_id != current_user.id and not current_user.is_admin:
        return jsonify(status='error', message='Anda tidak memiliki izin untuk membatalkan tugas ini.'), 403
    
    # Periksa apakah tugas masih dalam status yang dapat dibatalkan
    if job_db.status not in ['PENDING', 'STARTED', 'PROGRESS']:
        return jsonify(status='error', message=f'Tugas tidak dapat dibatalkan karena sudah dalam status {job_db.status}.'), 400
    
    try:
        # Batalkan tugas di Celery
        task = celery_app.AsyncResult(task_id)
        task.revoke(terminate=True, signal='SIGTERM')
        
        # Perbarui status tugas di database
        job_db.status = 'REVOKED'
        job_db.result_message = json.dumps({'error': 'Tugas dibatalkan oleh pengguna.'})
        job_db.finished_at = datetime.datetime.utcnow()
        
        # Perbarui status media sumber jika ada
        if job_db.source_media:
            job_db.source_media.status = 'uploaded'  # Kembalikan ke status uploaded agar bisa diproses lagi
            job_db.source_media.error_message = 'Pemrosesan dibatalkan oleh pengguna.'
        
        db.session.commit()
        logger.info(f"Task {task_id} dibatalkan oleh pengguna {current_user.id}")
        
        return jsonify(status='success', message='Tugas berhasil dibatalkan.'), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error saat membatalkan tugas {task_id}: {str(e)}", exc_info=True)
        return jsonify(status='error', message=f'Gagal membatalkan tugas: {str(e)}'), 500

@processing_bp.route('/download/processed/<path:filename>')
@login_required
def download_processed_file(filename):
    """Menangani unduhan file yang telah diproses dengan validasi path yang aman."""
    processed_folder = current_app.config.get('PROCESSED_FOLDER')
    if not processed_folder:
        current_app.logger.error("PROCESSED_FOLDER tidak dikonfigurasi.")
        abort(500)

    # Keamanan: Mencegah path traversal dengan menormalkan path
    # dan memastikan path yang diminta berada di dalam direktori yang diizinkan.
    safe_path = os.path.normpath(os.path.join(processed_folder, filename))
    
    if not safe_path.startswith(os.path.abspath(processed_folder)):
        current_app.logger.warning(f"Upaya download di luar direktori terotorisasi: {filename}")
        abort(400, "Invalid file path.")

    # Gunakan send_file yang lebih andal dengan path absolut
    if os.path.isfile(safe_path):
        try:
            return send_file(safe_path, as_attachment=True)
        except Exception as e:
            current_app.logger.error(f"Gagal mengirim file dengan send_file: {e}")
            abort(500)
    else:
        current_app.logger.error(f"Download gagal: File tidak ditemukan di {safe_path}")
        abort(404, "File yang diproses tidak ditemukan di server.")

@processing_bp.route('/download/all_clips/<task_id>')
@login_required
def download_all_clips(task_id):
    """Membuat dan mengirim file ZIP yang berisi semua klip dari sebuah pekerjaan."""
    job = db.session.get(Job, task_id)
    if not job or (not current_user.is_admin and job.user_id != current_user.id):
        abort(404, "Job not found or access denied.")

    if job.status != 'SUCCESS':
        abort(400, "Clips can only be downloaded for successful jobs.")

    result_data = job.get_result_dict()
    if not result_data.get('clips'):
        abort(404, "No clips found for this job.")

    processed_folder = current_app.config['PROCESSED_FOLDER']
    
    try:
        # Buat file zip temporer
        temp_zip_file = tempfile.NamedTemporaryFile(delete=False, suffix='.zip', mode='w+b')
        
        with zipfile.ZipFile(temp_zip_file, 'w', zipfile.ZIP_DEFLATED) as zf:
            for clip in result_data['clips']:
                clip_path_relative = clip.get('filename')
                if not clip_path_relative:
                    continue
                
                clip_path_absolute = os.path.join(processed_folder, clip_path_relative)
                if os.path.exists(clip_path_absolute):
                    zf.write(clip_path_absolute, arcname=os.path.basename(clip_path_relative))
                else:
                    current_app.logger.warning(f"Clip file not found for zipping: {clip_path_absolute}")
        
        temp_zip_file.close() # Tutup file handle sebelum mengirim

        @after_this_request
        def cleanup(response):
            try:
                os.remove(temp_zip_file.name)
                current_app.logger.info(f"Successfully cleaned up temp zip file: {temp_zip_file.name}")
            except Exception as e:
                current_app.logger.error(f"Error cleaning up temp zip file {temp_zip_file.name}: {e}")
            return response

        zip_filename = f"clips_{job.original_filename[:50]}_{task_id[:8]}.zip"
        
        return send_file(
            temp_zip_file.name,
            as_attachment=True,
            download_name=zip_filename,
            mimetype='application/zip'
        )
    except Exception as e:
        current_app.logger.error(f"Failed to create zip for task {task_id}: {e}", exc_info=True)
        # Jika file temporer dibuat sebelum error, coba hapus
        if 'temp_zip_file' in locals() and temp_zip_file:
            try:
                os.unlink(temp_zip_file.name)
            except:
                pass
        abort(500, "Failed to create zip file.")


@processing_bp.route('/api/fonts')
@login_required
def get_fonts_route():
    return jsonify(api_get_google_fonts())

@processing_bp.route('/api/fonts/subtitle')
@login_required
def get_subtitle_fonts_route():
    """Route khusus untuk mendapatkan font sistem saja untuk subtitle."""
    return jsonify(api_get_system_fonts_for_subtitle())

@processing_bp.route('/api/search-soundcloud', methods=['POST'])
@login_required
def search_soundcloud_route():
    query = request.form.get('query', '').strip()
    page = request.form.get('page', 1, type=int)
    if not query: return jsonify(error='Query pencarian kosong.'), 400
    results = api_search_soundcloud(query, page=page)
    if results.get('error_message_from_api'): return jsonify(error=results['error_message_from_api']), 502
    return jsonify(results)

@processing_bp.route('/api/get-stream-url', methods=['POST'])
@login_required
def get_stream_url_route():
    logger = current_app.logger
    track_url = request.form.get('url', '').strip()
    if not track_url: return jsonify(error='URL SoundCloud kosong.'), 400
    stream_url = api_get_soundcloud_stream_url(track_url)
    if stream_url: return jsonify(stream_url=stream_url)
    else: return jsonify(error='Gagal mendapatkan URL stream untuk track ini.'), 404


@processing_bp.route('/presets/save', methods=['POST'])
@login_required
def save_preset():
    data = request.get_json()
    if not data: return jsonify(status='error', message='Request JSON tidak valid.'), 400
    preset_name = str(data.get('preset_name','')).strip()
    settings = data.get('settings')
    if not preset_name or not isinstance(settings, dict): 
        return jsonify(status='error', message='Nama dan pengaturan preset wajib diisi.'), 400
    preset = Preset.query.filter_by(name=preset_name, user_id=current_user.id).first()
    action = 'diperbarui' if preset else 'disimpan'
    if not preset:
        preset = Preset(name=preset_name, user_id=current_user.id)
        db.session.add(preset)
    try:
        preset.set_settings(settings)
        db.session.commit()
        return jsonify(status='success', message=f'Preset "{preset_name}" berhasil {action}.', preset={'id': preset.id, 'name': preset.name})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error saving preset for user {current_user.id}: {e}", exc_info=True)
        return jsonify(status='error', message=f'Gagal menyimpan preset ke database.'), 500

@processing_bp.route('/presets/load/<int:preset_id>')
@login_required
def load_preset(preset_id):
    preset = db.session.get(Preset, preset_id)
    if not preset or preset.user_id != current_user.id:
        return jsonify(error='Preset tidak ditemukan atau akses ditolak.'), 404
    return jsonify(preset.get_settings())
@processing_bp.route('/presets/delete/<int:preset_id>', methods=['POST'])
@login_required
def delete_preset(preset_id):
    """Menghapus preset yang dimiliki oleh pengguna yang sedang login."""
    preset = db.session.get(Preset, preset_id)

    # Keamanan: Pastikan pengguna hanya bisa menghapus preset miliknya sendiri.
    if not preset or preset.user_id != current_user.id:
        return jsonify(status='error', message='Preset tidak ditemukan atau akses ditolak.'), 404
    
    preset_name = preset.name
    try:
        db.session.delete(preset)
        db.session.commit()
        current_app.logger.info(f"User {current_user.id} deleted preset '{preset_name}' (ID: {preset_id}).")
        return jsonify(status='success', message=f'Preset "{preset_name}" berhasil dihapus.')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error deleting preset ID {preset_id} for user {current_user.id}: {e}", exc_info=True)
        return jsonify(status='error', message='Gagal menghapus preset karena kesalahan server.'), 500


# --- Watermark Preset Routes ---

@processing_bp.route('/watermark_presets/save', methods=['POST'])
@login_required
def save_watermark_preset():
    data = request.get_json()
    if not data: return jsonify(status='error', message='Request JSON tidak valid.'), 400
    preset_name = str(data.get('preset_name','')).strip()
    settings = data.get('settings')
    if not preset_name or not isinstance(settings, dict): 
        return jsonify(status='error', message='Nama dan pengaturan preset wajib diisi.'), 400
    
    preset = WatermarkPreset.query.filter_by(name=preset_name, user_id=current_user.id).first()
    action = 'diperbarui' if preset else 'disimpan'
    if not preset:
        preset = WatermarkPreset(name=preset_name, user_id=current_user.id)
        db.session.add(preset)
    try:
        preset.set_settings(settings)
        db.session.commit()
        return jsonify(status='success', message=f'Preset watermark "{preset_name}" berhasil {action}.', preset={'id': preset.id, 'name': preset.name})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error saving watermark preset for user {current_user.id}: {e}", exc_info=True)
        return jsonify(status='error', message='Gagal menyimpan preset watermark.'), 500

@processing_bp.route('/watermark_presets/load/<int:preset_id>')
@login_required
def load_watermark_preset(preset_id):
    preset = db.session.get(WatermarkPreset, preset_id)
    if not preset or preset.user_id != current_user.id:
        return jsonify(error='Preset watermark tidak ditemukan.'), 404
    return jsonify(preset.get_settings())

@processing_bp.route('/watermark_presets/delete/<int:preset_id>', methods=['POST'])
@login_required
def delete_watermark_preset(preset_id):
    preset = db.session.get(WatermarkPreset, preset_id)
    if not preset or preset.user_id != current_user.id:
        return jsonify(status='error', message='Preset watermark tidak ditemukan.'), 404
    
    preset_name = preset.name
    try:
        db.session.delete(preset)
        db.session.commit()
        return jsonify(status='success', message=f'Preset watermark "{preset_name}" berhasil dihapus.')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error deleting watermark preset ID {preset_id} for user {current_user.id}: {e}", exc_info=True)
        return jsonify(status='error', message='Gagal menghapus preset watermark.'), 500


# --- Other API Routes ---

@processing_bp.route('/api/scrub_terms')
@login_required
def get_scrub_terms():
    """Endpoint untuk mendapatkan semua istilah scrub."""
    terms = ScrubTerm.query.all()
    return jsonify([term.term for term in terms])


# --- TTS (Text-to-Speech) API Routes ---

@processing_bp.route('/api/tts/languages')
@login_required
def get_tts_languages():
    """Endpoint untuk mendapatkan daftar bahasa yang didukung TTS."""
    languages = get_supported_languages()
    if not languages:
        return jsonify(error="TTS service not configured or failed to load languages."), 503
    return jsonify(languages)

@processing_bp.route('/api/tts/voices')
@login_required
def get_tts_voices():
    """Endpoint untuk mendapatkan daftar suara TTS untuk bahasa tertentu."""
    try:
        language_code = request.args.get('language_code', 'en-US')
        if not language_code:
            return jsonify({'error': 'Language code is required.'}), 400
        
        voices = list_available_voices(language_code)
        return jsonify(voices)
    except Exception as e:
        current_app.logger.error(f"FATAL ERROR in get_tts_voices: {e}", exc_info=True)
        return jsonify(error=f"An unexpected server error occurred: {e}"), 500

@processing_bp.route('/api/tts/preview', methods=['POST'])
@login_required
def preview_tts_voice():
    """Generates a short audio preview for a given voice."""
    data = request.get_json()
    voice_name = data.get('voice_name')
    language_code = data.get('language_code', 'en-US')

    if not voice_name:
        return jsonify(error="Voice name is required."), 400

    # Use a standard, short sample text for preview
    sample_text = "This is a preview of the selected voice."
    if language_code.startswith('id'):
        sample_text = "aku adalah orang yang ganteng,jadi anda jangan iri ya."
    elif language_code.startswith('ja'):
        sample_text = "これは、選択した音声のプレビューです。"
    elif language_code.startswith('es'):
        sample_text = "Esta es una vista previa de la voz seleccionada."

    audio_content_path = synthesize_speech(text=sample_text, voice_name=voice_name, language_code=language_code)

    if not audio_content_path:
        return jsonify(error="Failed to generate audio preview."), 500
    
    @after_this_request
    def cleanup(response):
        try:
            os.remove(audio_content_path)
        except Exception as e:
            current_app.logger.error(f"Error cleaning up TTS preview file {audio_content_path}: {e}")
        return response

    return send_file(audio_content_path, mimetype='audio/mpeg')

@processing_bp.route('/api/tts/generate-and-combine', methods=['POST'])
@login_required
def generate_and_combine_tts_audio():
    """Generates multiple TTS audio files and combines them into one."""
    logger = current_app.logger
    data = request.get_json()
    texts = data.get('texts', [])
    voice_name = data.get('voice')
    language_code = data.get('language_code')

    if not all([texts, voice_name, language_code]):
        return jsonify(error="Texts, voice, and language code are required."), 400
    
    if not isinstance(texts, list) or len(texts) == 0:
        return jsonify(error="Texts must be a non-empty list."), 400

    # Call the new service function
    result = synthesize_and_combine_speech(
        texts=texts, 
        voice_name=voice_name, 
        language_code=language_code
    )

    if result.get('error'):
        return jsonify(error=result['error']), 500

    try:
        # The service function now handles file moving and DB creation.
        # We just need to create the response for the UI.
        final_filename = result.get('filename')
        display_name = result.get('display_name')
        new_media_id = result.get('id')

        logger.info(f"User {current_user.id} generated combined TTS audio: {final_filename}")

        return jsonify(status='success', media_item={
            'id': new_media_id,
            'display_name': display_name,
            'filename': final_filename,
            'media_type': 'audio',
            'effective_url': url_for('static', filename=f'shared_media/audio/{final_filename}')
        })

    except Exception as e:
        logger.error(f"Error processing combined TTS result in route: {e}", exc_info=True)
        return jsonify(error="Failed to process the combined audio result."), 500

# --- Extract Audio dari Video Route ---

@processing_bp.route('/api/extract-audio-from-video', methods=['POST'])
@login_required
def extract_audio_from_video():
    """Extract audio from video and transcribe it to text using Whisper."""
    logger = current_app.logger
    data = request.get_json()
    smi_id = data.get('source_media_id')

    if not smi_id:
        return jsonify(error="Source Media ID is required."), 400

    smi = db.session.get(SourceMedia, smi_id)
    if not smi or smi.user_id != current_user.id:
        return jsonify(error="Source media not found or access denied."), 404

    if not smi.server_path or not os.path.exists(smi.server_path):
        return jsonify(error="Video file not found on server."), 404

    logger.info(f"User {current_user.id} requested audio extraction and transcription from video: {smi.original_filename}")

    # Transcribe the video audio directly to text
    transcribed_text = transcribe_audio_to_text(smi.server_path, logger)

    if transcribed_text is None:
        logger.error(f"Transcription failed for video: {smi.original_filename}")
        return jsonify(error="Gagal mengekstrak teks dari audio video. Pastikan file video memiliki audio yang jelas dan Whisper sudah terinstall dengan benar."), 500

    logger.info(f"Transcription successful. Extracted {len(transcribed_text)} characters of text.")
    logger.info(f"User {current_user.id} successfully transcribed audio from video: {smi.original_filename}")

    return jsonify(status='success', transcribed_text=transcribed_text)

# --- Gemini API Routes ---

@processing_bp.route('/api/gemini/chat', methods=['POST'])
@login_required
def gemini_chat():
    """Endpoint untuk berinteraksi dengan asisten skrip AI Gemini."""
    data = request.get_json()
    prompt = data.get('prompt', '').strip()
    if not prompt:
        return jsonify(error="Prompt is required."), 400
    
    result = generate_chat_response(prompt)
    if result.get('error'):
        return jsonify(error=result['error']), 503
        
    return jsonify(response=result['response'])

@processing_bp.route('/api/gemini/analyze-video', methods=['POST'])
@login_required
def gemini_analyze_video():
    """Endpoint untuk menganalisis video dan menyarankan skrip."""
    data = request.get_json()
    smi_id = data.get('source_media_id')
    deep_analysis = data.get('deep_analysis', False)

    if not smi_id:
        return jsonify(error="Source Media ID is required."), 400

    smi = db.session.get(SourceMedia, smi_id)
    if not smi or smi.user_id != current_user.id:
        return jsonify(error="Source media not found or access denied."), 404
        
    if not smi.server_path or not os.path.exists(smi.server_path):
        return jsonify(error="Video file not found on server."), 404

    # Panggil fungsi analisis dengan path lengkap dan flag analisis mendalam
    result = analyze_video_for_script(
        video_path=smi.server_path,
        video_filename=smi.original_filename,
        deep_analysis=deep_analysis
    )
    
    if result.get('error'):
        return jsonify(error=result['error']), 503
        
    return jsonify(response=result['response'])
