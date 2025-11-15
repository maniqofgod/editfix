# editor_app/routes/main_views.py
import os
import json
import shutil
import tempfile
import uuid
from flask import (
    Blueprint, render_template, redirect, url_for, current_app,
    flash, request, abort, jsonify, send_from_directory, send_file
)
# CSRF exempt akan ditambahkan langsung pada endpoint
from flask_login import login_required, current_user
from sqlalchemy import or_
from werkzeug.utils import secure_filename

from ..models import db, Preset, WatermarkPreset, SharedMedia, Job, SourceMedia
from ..tasks_helpers import _create_retry_task_helper
from ..utils import convert_utc_to_local

main_views_bp = Blueprint('main_views', __name__)

@main_views_bp.route('/')
def home():
    if current_user.is_authenticated:
        return redirect(url_for('main_views.editor'))
    return redirect(url_for('auth.login'))

@main_views_bp.route('/editor')
@login_required
def editor():
    """Halaman editor utama yang menampilkan semua alat."""
    user_presets = current_user.presets.order_by(Preset.name).all()
    user_watermark_presets = current_user.watermark_presets.order_by(WatermarkPreset.name).all()
    shared_audios_db = SharedMedia.query.filter_by(media_type='audio', is_verified=True).order_by(SharedMedia.display_name).all()
    shared_watermarks_db = SharedMedia.query.filter_by(media_type='overlay_image', is_verified=True).order_by(SharedMedia.display_name).all()

    def process_media_for_template(media_list):
        processed = []
        for item in media_list:
            if item.direct_stream_url:
                item.effective_url_for_player = item.direct_stream_url
            elif item.filename:
                # Menggunakan f-string untuk memastikan path URL yang konsisten
                static_path = f"shared_media/{item.media_type}/{item.filename}"
                item.effective_url_for_player = url_for('static', filename=static_path)
            else:
                item.effective_url_for_player = ''
            processed.append(item)
        return processed

    shared_audios = process_media_for_template(shared_audios_db)
    shared_watermark_images = process_media_for_template(shared_watermarks_db)
    
    smi_in_panel = SourceMedia.query.filter(
        SourceMedia.user_id == current_user.id, 
        SourceMedia.status != 'success'
    ).order_by(
        db.case(
            (SourceMedia.status.like('failed%'), 1),
            (SourceMedia.status == 'uploaded', 2),
            (SourceMedia.status == 'queued', 3),
            (SourceMedia.status == 'processing', 4),
            else_=5
        ), SourceMedia.created_at.desc()
    ).limit(100).all()
    
    for smi in smi_in_panel:
        smi.file_exists_on_server = os.path.exists(smi.server_path) if smi.server_path else False
        if smi.file_exists_on_server:
            try:
                fs = os.path.getsize(smi.server_path)
                if fs > 1073741824: smi.size_str = f"{fs / 1073741824:.2f} GB"
                elif fs > 1048576: smi.size_str = f"{fs / 1048576:.2f} MB"
                elif fs > 1024: smi.size_str = f"{fs / 1024:.1f} KB"
                else: smi.size_str = f"{fs} Bytes"

                # Hitung durasi video
                try:
                    from ..video_processor import get_video_duration
                    duration = get_video_duration(smi.server_path)
                    if duration > 0:
                        if duration >= 3600:  # >= 1 jam
                            hours = int(duration // 3600)
                            minutes = int((duration % 3600) // 60)
                            seconds = int(duration % 60)
                            smi.duration_str = f"{hours}:{minutes:02d}:{seconds:02d}"
                        elif duration >= 60:  # >= 1 menit
                            minutes = int(duration // 60)
                            seconds = int(duration % 60)
                            smi.duration_str = f"{minutes}:{seconds:02d}"
                        else:  # < 1 menit
                            smi.duration_str = f"{duration:.1f}s"
                    else:
                        smi.duration_str = "N/A"
                except Exception as e:
                    current_app.logger.debug(f"Could not get duration for {smi.original_filename}: {e}")
                    smi.duration_str = "N/A"

            except OSError: smi.size_str = "Error Size"
        else:
            smi.size_str = "File Hilang"
            smi.duration_str = "N/A"
            if smi.status not in ['success', 'failed_file_missing']:
                smi.status = 'failed_file_missing'
                smi.error_message = "File sumber fisik tidak ditemukan di server."
                db.session.add(smi)
    if db.session.dirty:
        db.session.commit()
    
    
    ai_scrub_list = current_app.config.get('AI_SCRIPT_SCRUB_LIST', '')

    return render_template('editor.html',
                           presets=user_presets,
                           watermark_presets=user_watermark_presets,
                           audios=shared_audios,
                           watermark_images_library=shared_watermark_images,
                           pending_source_media=smi_in_panel,
                           ai_script_scrub_list=ai_scrub_list)

@main_views_bp.route('/tutorial')
@login_required
def tutorial():
    """Menampilkan halaman tutorial."""
    return render_template('tutorial.html')

from ..models import db, Preset, SharedMedia, Job, SourceMedia, User

@main_views_bp.route('/history')
@login_required
def history():
    page = request.args.get('page', 1, type=int)
    per_page = current_app.config.get('HISTORY_ITEMS_PER_PAGE', 15)
    
    # Filter and search logic
    query = Job.query.options(db.joinedload(Job.user)).order_by(Job.created_at.desc())
    
    # Admin can see all, users only see their own
    if not current_user.is_admin:
        query = query.filter_by(user_id=current_user.id)
    elif request.args.get('view') != 'all':
         query = query.filter_by(user_id=current_user.id)

    # Apply search filters
    search_filename = request.args.get('filename', '').strip()
    search_user_id = request.args.get('user_id', type=int)

    if search_filename:
        query = query.filter(Job.original_filename.ilike(f"%{search_filename}%"))
    if search_user_id and current_user.is_admin:
        query = query.filter(Job.user_id == search_user_id)

    jobs_pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    
    # Get all users for the filter dropdown if admin
    all_users = User.query.order_by(User.username).all() if current_user.is_admin else []

    for job in jobs_pagination.items:
        # Format file size
        job.formatted_size = "-"
        if job.result_file_size:
            s = job.result_file_size
            if s > 1073741824: job.formatted_size = f"{s / 1073741824:.2f} GB"
            elif s > 1048576: job.formatted_size = f"{s / 1048576:.2f} MB"
            elif s > 1024: job.formatted_size = f"{s / 1024:.1f} KB"
            else: job.formatted_size = f"{s} Bytes"
        
        # Convert timestamps from UTC to local time (Asia/Jakarta)
        job.local_finished_at = convert_utc_to_local(job.finished_at) if job.finished_at else None
        job.local_created_at = convert_utc_to_local(job.created_at) if job.created_at else None
    
    current_filters = {
        'filename': search_filename,
        'user_id': search_user_id,
        'view': request.args.get('view', '')
    }

    return render_template('history.html', 
                           jobs_pagination=jobs_pagination, 
                           all_users=all_users,
                           processed_folder=current_app.config['PROCESSED_FOLDER'],
                           current_filters=current_filters,)

@main_views_bp.route('/source_media/preview/<int:smi_id>')
@login_required
def preview_source_video(smi_id):
    smi = db.session.get(SourceMedia, smi_id)
    if not smi or smi.user_id != current_user.id:
        abort(404, "File not found or access denied.")

    if not smi.server_path or not os.path.exists(smi.server_path):
        abort(404, "Physical file does not exist on server.")

    directory = os.path.dirname(smi.server_path)
    filename = os.path.basename(smi.server_path)
    return send_from_directory(directory, filename)

@main_views_bp.route('/shared_media/<media_type>/<filename>')
@login_required
def serve_shared_media(media_type, filename):
    """Serve shared media files (audio, video, images) from instance/shared_media directory."""
    # Security: Validate media_type to prevent directory traversal
    allowed_types = ['audio', 'video', 'overlay_image', 'merge_video']
    if media_type not in allowed_types:
        abort(400, "Invalid media type.")

    # Get the project root directory (parent of editor_app)
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    media_directory = os.path.join(project_root, 'instance', 'shared_media', media_type)

    # Security: Ensure the file is within the allowed directory
    safe_path = os.path.normpath(os.path.join(media_directory, filename))
    if not safe_path.startswith(os.path.abspath(media_directory)):
        abort(400, "Invalid file path.")

    if not os.path.exists(safe_path):
        abort(404, "File not found.")

    # Determine MIME type based on file extension
    mime_types = {
        '.mp3': 'audio/mpeg',
        '.wav': 'audio/wav',
        '.ogg': 'audio/ogg',
        '.mp4': 'video/mp4',
        '.webm': 'video/webm',
        '.avi': 'video/avi',
        '.mov': 'video/quicktime',
        '.png': 'image/png',
        '.jpg': 'image/jpeg',
        '.jpeg': 'image/jpeg',
        '.gif': 'image/gif',
        '.svg': 'image/svg+xml'
    }

    file_ext = os.path.splitext(filename)[1].lower()
    mime_type = mime_types.get(file_ext, 'application/octet-stream')

    return send_file(safe_path, mimetype=mime_type)


@main_views_bp.route('/source_media/delete/<int:smi_id>', methods=['POST'])
@login_required
def delete_source_media(smi_id):
    smi = db.session.get(SourceMedia, smi_id)
    if not smi or smi.user_id != current_user.id:
        return jsonify(status='error', message='File tidak ditemukan atau Anda tidak memiliki akses.'), 404
        
    # if smi.status in ['processing', 'queued']:
    #     return jsonify(status='error', message='Tidak dapat menghapus file yang sedang diproses atau di antrian.'), 409
    
    original_filename_for_message = smi.original_filename
    
    # 1. Temukan dan hapus semua pekerjaan terkait dan file hasilnya
    associated_jobs = Job.query.filter_by(source_media_item_id=smi.id).all()
    if associated_jobs:
        current_app.logger.info(f"Deleting {len(associated_jobs)} associated jobs for SMI ID {smi.id}")
        for job in associated_jobs:
            # Hapus file hasil dari setiap pekerjaan
            try:
                result_data = json.loads(job.result_message or '{}')
                processed_folder = current_app.config['PROCESSED_FOLDER']
                files_to_delete = []
                
                if result_data.get('filename'):
                    files_to_delete.append(result_data.get('filename'))
                elif result_data.get('clips'):
                    for clip in result_data.get('clips', []):
                        if clip.get('filename'): files_to_delete.append(clip.get('filename'))
                elif result_data.get('highlight_clips'):
                     for clip in result_data.get('highlight_clips', []):
                        if clip.get('filename'): files_to_delete.append(clip.get('filename'))

                for filename in files_to_delete:
                    # Path bisa jadi absolut atau relatif, tangani keduanya
                    if os.path.isabs(filename):
                        file_path = filename
                    else:
                        file_path = os.path.join(processed_folder, filename)
                    
                    # Hapus direktori klip jika ada
                    if f"clips_{job.id}" in file_path:
                        clip_dir = os.path.dirname(file_path)
                        if os.path.isdir(clip_dir):
                            shutil.rmtree(clip_dir, ignore_errors=True)
                            current_app.logger.info(f"Deleted clip directory: {clip_dir}")
                    elif os.path.isfile(file_path):
                        os.remove(file_path)
                        current_app.logger.info(f"Deleted processed file: {file_path}")

            except Exception as e:
                current_app.logger.error(f"Error deleting files for job {job.id}: {e}")
            
            # Hapus entri pekerjaan dari database
            db.session.delete(job)

    # 2. Hapus file video sumber itu sendiri
    if smi.server_path and os.path.exists(smi.server_path):
        try:
            os.remove(smi.server_path)
            current_app.logger.info(f"Physical file {smi.server_path} deleted by user {current_user.username}.")
        except OSError as e:
            current_app.logger.error(f"Failed to delete physical file {smi.server_path}: {e}")
    
    # 3. Hapus entri video sumber dari database
    db.session.delete(smi)
    db.session.commit()
    return jsonify(status='success', message=f'File "{original_filename_for_message}" dan semua riwayat pekerjaan terkait telah dihapus.')


@main_views_bp.route('/source_media/retry/<int:smi_id>', methods=['POST'])
@login_required
def retry_source_media(smi_id):
    smi = db.session.get(SourceMedia, smi_id)
    if not smi or smi.user_id != current_user.id:
        return jsonify(status='error', message='File tidak ditemukan atau Anda tidak memiliki akses.'), 404

    if not smi.server_path or not os.path.exists(smi.server_path):
        smi.status = 'failed_file_missing'
        smi.error_message = "File fisik sumber hilang saat akan dicoba ulang."
        db.session.commit()
        return jsonify(status='error', message=f'File fisik untuk "{smi.original_filename}" hilang dari server.'), 404

    active_jobs_count = Job.query.filter(Job.user_id == current_user.id, Job.status.in_(['PENDING', 'STARTED', 'PROGRESS'])).count()
    if active_jobs_count >= current_user.concurrency_limit:
        return jsonify(status='error', message=f"Anda telah mencapai batas {current_user.concurrency_limit} pekerjaan bersamaan."), 429

    last_job = smi.get_latest_job()
    if not last_job or not last_job.settings_json:
        return jsonify(status='error', message='Tidak ada pengaturan dari pekerjaan sebelumnya untuk dicoba ulang.'), 400

    try:
        settings = json.loads(last_job.settings_json)
    except json.JSONDecodeError:
        return jsonify(status='error', message='Data pengaturan dari pekerjaan sebelumnya rusak.'), 500

    success, message = _create_retry_task_helper(settings, smi, current_user, current_app.logger)
    
    if success:
        db.session.commit()
        updated_smi_data = { 
            'id': smi.id, 
            'status': smi.status, 
            'original_filename': smi.original_filename,
            'file_exists_on_server': True,
            'size_str': getattr(smi, 'size_str', "N/A")
        } 
        return jsonify(status='success', message=message, smi_updated_data=updated_smi_data, new_task_id=smi.last_job_id_processed)
    else:
        db.session.rollback()
        return jsonify(status='error', message=message), 500

@main_views_bp.route('/job/delete/<task_id>', methods=['POST'])
@login_required
def delete_job(task_id):
    """Menghapus catatan Job dari riwayat dan file hasil terkait."""
    job = db.session.get(Job, task_id)
    
    # Keamanan: Pastikan user hanya bisa menghapus job miliknya (kecuali admin)
    if not job or (not current_user.is_admin and job.user_id != current_user.id):
        return jsonify(status='error', message='Pekerjaan tidak ditemukan atau akses ditolak.'), 404

    try:
        result_data = json.loads(job.result_message or '{}')
    except json.JSONDecodeError:
        result_data = {}

    processed_folder = current_app.config['PROCESSED_FOLDER']
    files_to_delete = []
    if result_data.get('type') == 'full_video' and result_data.get('filename'):
        files_to_delete.append(result_data.get('filename'))
    elif result_data.get('type') == 'clips' and result_data.get('clips'):
        for clip in result_data.get('clips', []):
            if clip.get('filename'):
                files_to_delete.append(clip.get('filename'))

    for filename in files_to_delete:
        try:
            secure_fn = secure_filename(filename)
            file_path = os.path.join(processed_folder, secure_fn)
            if os.path.isfile(file_path):
                os.remove(file_path)
                current_app.logger.info(f"Deleted processed file: {file_path} by user {current_user.id}")
        except Exception as e:
            current_app.logger.error(f"Failed to delete processed file {filename}: {e}")

    original_filename = job.original_filename
    db.session.delete(job)
    db.session.commit()
    
    return jsonify(status='success', message=f'Pekerjaan untuk "{original_filename}" telah dihapus dari riwayat.')

@main_views_bp.route('/job/download/thumbnail/<task_id>')
@login_required
def download_thumbnail(task_id):
    """Menyajikan file thumbnail yang dihasilkan untuk sebuah pekerjaan."""
    job = db.session.get(Job, task_id)
    if not job or (not current_user.is_admin and job.user_id != current_user.id):
        abort(404, "Pekerjaan tidak ditemukan atau akses ditolak.")

    try:
        result_data = job.get_result_dict()
        thumbnail_path = result_data.get('thumbnail_path')
        
        if not thumbnail_path or not os.path.exists(thumbnail_path):
            # Fallback to a default placeholder image if you have one
            # return send_from_directory(os.path.join(current_app.root_path, 'static/images'), 'default_thumbnail.jpg')
            abort(404, "File thumbnail tidak ditemukan.")
            
        return send_file(thumbnail_path, as_attachment=False, mimetype='image/jpeg')
    except Exception as e:
        current_app.logger.error(f"Gagal menyajikan thumbnail untuk job {task_id}: {e}", exc_info=True)
        abort(500)

@main_views_bp.route('/job/bulk-delete', methods=['POST'])
@login_required
def bulk_delete_jobs():
    """Menghapus beberapa catatan Job dari riwayat dan file hasil terkait sekaligus."""
    try:
        data = request.get_json()
        if not data or not isinstance(data.get('task_ids'), list) or not data['task_ids']:
            return jsonify(status='error', message='Data tidak valid atau tidak ada item yang dipilih.'), 400
        
        task_ids = data['task_ids']
        deleted_count = 0
        processed_folder = current_app.config['PROCESSED_FOLDER']
        
        for task_id in task_ids:
            job = db.session.get(Job, task_id)
            
            # Keamanan: Pastikan user hanya bisa menghapus job miliknya (kecuali admin)
            if not job or (not current_user.is_admin and job.user_id != current_user.id):
                continue
                
            try:
                result_data = json.loads(job.result_message or '{}')
            except json.JSONDecodeError:
                result_data = {}
                
            files_to_delete = []
            if result_data.get('type') == 'full_video' and result_data.get('filename'):
                files_to_delete.append(result_data.get('filename'))
            elif result_data.get('type') == 'clips' and result_data.get('clips'):
                for clip in result_data.get('clips', []):
                    if clip.get('filename'):
                        files_to_delete.append(clip.get('filename'))
                        
            for filename in files_to_delete:
                try:
                    secure_fn = secure_filename(filename)
                    file_path = os.path.join(processed_folder, secure_fn)
                    if os.path.isfile(file_path):
                        os.remove(file_path)
                        current_app.logger.info(f"Deleted processed file: {file_path} by user {current_user.id}")
                except Exception as e:
                    current_app.logger.error(f"Failed to delete processed file {filename}: {e}")
                    
            db.session.delete(job)
            deleted_count += 1
            
        db.session.commit()
        return jsonify(status='success', message=f'{deleted_count} pekerjaan telah dihapus dari riwayat.')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error in bulk_delete_jobs: {e}", exc_info=True)
        return jsonify(status='error', message='Terjadi kesalahan saat menghapus pekerjaan.'), 500


@main_views_bp.route('/api/debug-upload', methods=['POST'])
def debug_upload():
    """Debug endpoint untuk test upload tanpa authentication."""
    try:
        current_app.logger.info("=== DEBUG UPLOAD REQUEST ===")
        current_app.logger.info(f"Request method: {request.method}")
        current_app.logger.info(f"Request files: {list(request.files.keys())}")
        current_app.logger.info(f"Request form: {dict(request.form)}")
        current_app.logger.info(f"Content-Type: {request.content_type}")

        # Check if any file is uploaded
        if not request.files:
            return jsonify({
                'success': False,
                'error': 'No files in request',
                'debug': {
                    'files': list(request.files.keys()),
                    'form': dict(request.form),
                    'method': request.method
                }
            }), 400

        # Get the first file regardless of field name
        first_field = list(request.files.keys())[0]
        uploaded_file = request.files[first_field]

        if not uploaded_file or not uploaded_file.filename:
            return jsonify({
                'success': False,
                'error': 'File is empty or has no filename',
                'debug': {
                    'filename': uploaded_file.filename if uploaded_file else 'No file',
                    'field_name': first_field
                }
            }), 400

        # Save to a debug location
        debug_dir = os.path.join(current_app.config.get('BASE_DIR', ''), 'debug_uploads')
        os.makedirs(debug_dir, exist_ok=True)

        unique_filename = f"debug_{uuid.uuid4().hex}.txt"
        debug_file_path = os.path.join(debug_dir, unique_filename)

        # Save file info instead of the actual file for debugging
        with open(debug_file_path, 'w') as f:
            f.write(f"Original filename: {uploaded_file.filename}\n")
            f.write(f"Field name: {first_field}\n")
            f.write(f"Content type: {request.content_type}\n")
            f.write(f"File size: {len(uploaded_file.read())}\n")
            uploaded_file.seek(0)  # Reset

        return jsonify({
            'success': True,
            'message': 'Debug upload berhasil',
            'debug_info': {
                'original_filename': uploaded_file.filename,
                'field_name': first_field,
                'file_size': len(uploaded_file.read()),
                'content_type': request.content_type
            }
        })

    except Exception as e:
        current_app.logger.error(f"Debug upload error: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Debug upload error: {str(e)}'
        }), 500


@main_views_bp.route('/api/test-upload', methods=['POST'])
@login_required
def test_upload():
    """Simple test endpoint untuk debug upload issues."""
    try:
        current_app.logger.info("=== TEST UPLOAD REQUEST ===")
        current_app.logger.info(f"Request method: {request.method}")
        current_app.logger.info(f"Request files: {list(request.files.keys())}")
        current_app.logger.info(f"Request form: {dict(request.form)}")
        current_app.logger.info(f"Content-Type: {request.content_type}")

        if 'test_file' in request.files:
            test_file = request.files['test_file']
            current_app.logger.info(f"Test file: {test_file.filename}, size: {len(test_file.read())}")
            test_file.seek(0)

            return jsonify({
                'success': True,
                'message': 'Test upload berhasil',
                'filename': test_file.filename,
                'file_size': len(test_file.read())
            })
        else:
            return jsonify({
                'success': False,
                'error': 'Test file tidak ditemukan',
                'available_fields': list(request.files.keys())
            }), 400

    except Exception as e:
        current_app.logger.error(f"Test upload error: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Test upload error: {str(e)}'
        }), 500


@main_views_bp.route('/api/merge-videos')
@login_required
def get_merge_videos():
    """API endpoint untuk mendapatkan daftar video yang tersimpan untuk merge."""
    try:
        # Get videos uploaded specifically for merge purposes
        # Use SharedMedia with media_type='video' but mark them as merge videos
        merge_videos = SharedMedia.query.filter_by(
            media_type='merge_video',
            is_verified=True
        ).order_by(SharedMedia.display_name).all()

        videos_data = []
        for video in merge_videos:
            video_data = {
                'id': video.id,
                'display_name': video.display_name,
                'filename': video.filename,
                'duration_seconds': video.duration_seconds,
                'created_at': video.created_at.isoformat() if video.created_at else None,
                'file_size': None
            }

            # Get file size if file exists
            if video.filename:
                try:
                    # Use correct absolute path for merge videos (project root)
                    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
                    full_path = os.path.join(project_root, 'instance', 'shared_media', 'merge_video', video.filename)
                    if full_path and os.path.exists(full_path):
                        video_data['file_size'] = os.path.getsize(full_path)
                except Exception as e:
                    current_app.logger.debug(f"Could not get file size for merge video {video.id}: {e}")

            videos_data.append(video_data)

        return jsonify({
            'success': True,
            'videos': videos_data
        })

    except Exception as e:
        current_app.logger.error(f"Error getting merge videos: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': 'Gagal memuat daftar video merge'
        }), 500


@main_views_bp.route('/api/merge-videos/upload', methods=['POST'])
@login_required
def upload_merge_video():
    """API endpoint untuk upload video baru khusus untuk merge."""
    try:
        current_app.logger.info("=== MERGE VIDEO UPLOAD REQUEST ===")
        current_app.logger.info(f"Request method: {request.method}")
        current_app.logger.info(f"Content-Type: {request.content_type}")
        current_app.logger.info(f"Request files keys: {list(request.files.keys())}")
        current_app.logger.info(f"Request form keys: {list(request.form.keys())}")

        # Check for file - try multiple possible field names
        uploaded_file = None
        field_names = ['merge_video_file', 'video_file', 'file']

        for field_name in field_names:
            if field_name in request.files:
                uploaded_file = request.files[field_name]
                current_app.logger.info(f"Found file in field: {field_name}")
                break

        if not uploaded_file or uploaded_file.filename == '':
            current_app.logger.error(f"No valid file found. Available fields: {list(request.files.keys())}")
            return jsonify({
                'success': False,
                'error': f'Tidak ada file video yang diupload. Field yang tersedia: {list(request.files.keys())}'
            }), 400

        current_app.logger.info(f"Processing file: {uploaded_file.filename}, size: {len(uploaded_file.read())} bytes")
        uploaded_file.seek(0)  # Reset file pointer

        # Validate file type
        allowed_extensions = ['mp4', 'mov', 'avi', 'mkv', 'webm']
        file_ext = os.path.splitext(uploaded_file.filename)[1].lower().lstrip('.')

        if file_ext not in allowed_extensions:
            current_app.logger.error(f"Unsupported file extension: {file_ext}")
            return jsonify({
                'success': False,
                'error': f'Format file tidak didukung: {file_ext}. Format yang didukung: {", ".join(allowed_extensions)}'
            }), 400

        # Validate file size (max 500MB)
        max_file_size = 500 * 1024 * 1024  # 500MB
        if len(uploaded_file.read()) > max_file_size:
            uploaded_file.seek(0)
            current_app.logger.error(f"File too large: {len(uploaded_file.read())} bytes")
            return jsonify({
                'success': False,
                'error': 'File terlalu besar. Maksimal 500MB.'
            }), 400
        uploaded_file.seek(0)

        # Get display name
        display_name = request.form.get('display_name', '').strip()
        if not display_name:
            display_name = os.path.splitext(uploaded_file.filename)[0]
            current_app.logger.info(f"Using filename as display name: {display_name}")

        current_app.logger.info(f"Display name: {display_name}")

        # Create directory for merge videos - use project root instead of editor_app folder
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        merge_videos_folder = os.path.join(project_root, 'instance', 'shared_media', 'merge_video')

        try:
            os.makedirs(merge_videos_folder, exist_ok=True)
            current_app.logger.info(f"Created/verified merge videos folder: {merge_videos_folder}")
        except Exception as e:
            current_app.logger.error(f"Failed to create merge videos folder: {e}")
            return jsonify({
                'success': False,
                'error': 'Gagal membuat folder penyimpanan'
            }), 500

        # Generate unique filename
        unique_filename = f"{uuid.uuid4().hex}.{file_ext}"
        file_path = os.path.join(merge_videos_folder, unique_filename)
        current_app.logger.info(f"Target file path: {file_path}")

        # Save file
        try:
            uploaded_file.save(file_path)
            current_app.logger.info(f"File saved successfully to: {file_path}")
        except Exception as e:
            current_app.logger.error(f"Failed to save file: {e}")
            return jsonify({
                'success': False,
                'error': f'Gagal menyimpan file: {str(e)}'
            }), 500

        # Get video duration
        duration_seconds = None
        try:
            from ..video_processor import get_video_duration
            duration_seconds = int(get_video_duration(file_path))
            current_app.logger.info(f"Video duration: {duration_seconds} seconds")
        except Exception as e:
            current_app.logger.warning(f"Could not get duration: {e}")

        # Save to database
        try:
            new_video = SharedMedia(
                media_type='merge_video',
                display_name=display_name,
                filename=unique_filename,
                is_verified=True,
                is_manual_entry=False,
                duration_seconds=duration_seconds
            )

            db.session.add(new_video)
            db.session.commit()
            current_app.logger.info(f"Video record saved to database with ID: {new_video.id}")

        except Exception as e:
            # Clean up file if database save fails
            if os.path.exists(file_path):
                os.remove(file_path)
            current_app.logger.error(f"Failed to save to database: {e}")
            return jsonify({
                'success': False,
                'error': f'Gagal menyimpan ke database: {str(e)}'
            }), 500

        file_size = os.path.getsize(file_path) if os.path.exists(file_path) else 0

        current_app.logger.info("Video upload successful!")
        return jsonify({
            'success': True,
            'message': 'Video berhasil diupload untuk merge',
            'video': {
                'id': new_video.id,
                'display_name': new_video.display_name,
                'filename': new_video.filename,
                'duration_seconds': new_video.duration_seconds,
                'file_size': file_size,
                'created_at': new_video.created_at.isoformat() if new_video.created_at else None
            }
        })

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Unexpected error uploading merge video: {e}", exc_info=True)

        # Handle CSRF errors specifically
        if "CSRF" in str(e).upper() or "csrf" in str(e).lower():
            current_app.logger.warning(f"CSRF error detected, returning specific message: {e}")
            return jsonify({
                'success': False,
                'error': 'CSRF token error. Endpoint ini tidak memerlukan CSRF token untuk API requests.'
            }), 400

        return jsonify({
            'success': False,
            'error': f'Error tak terduga: {str(e)}'
        }), 500


@main_views_bp.route('/api/source-media/list', methods=['GET'])
@login_required
def get_source_media_list():
    """API endpoint untuk mendapatkan daftar source media yang pending."""
    try:
        smi_list = SourceMedia.query.filter(
            SourceMedia.user_id == current_user.id,
            SourceMedia.status != 'success'
        ).order_by(
            db.case(
                (SourceMedia.status.like('failed%'), 1),
                (SourceMedia.status == 'uploaded', 2),
                (SourceMedia.status == 'queued', 3),
                (SourceMedia.status == 'processing', 4),
                else_=5
            ), SourceMedia.created_at.desc()
        ).limit(100).all()

        media_items = []
        for smi in smi_list:
            smi.file_exists_on_server = os.path.exists(smi.server_path) if smi.server_path else False
            if smi.file_exists_on_server:
                try:
                    fs = os.path.getsize(smi.server_path)
                    if fs > 1073741824: smi.size_str = f"{fs / 1073741824:.2f} GB"
                    elif fs > 1048576: smi.size_str = f"{fs / 1048576:.2f} MB"
                    elif fs > 1024: smi.size_str = f"{fs / 1024:.1f} KB"
                    else: smi.size_str = f"{fs} Bytes"

                    # Hitung durasi video
                    try:
                        from ..video_processor import get_video_duration
                        duration = get_video_duration(smi.server_path)
                        if duration > 0:
                            if duration >= 3600:  # >= 1 jam
                                hours = int(duration // 3600)
                                minutes = int((duration % 3600) // 60)
                                seconds = int(duration % 60)
                                smi.duration_str = f"{hours}:{minutes:02d}:{seconds:02d}"
                            elif duration >= 60:  # >= 1 menit
                                minutes = int(duration // 60)
                                seconds = int(duration % 60)
                                smi.duration_str = f"{minutes}:{seconds:02d}"
                            else:  # < 1 menit
                                smi.duration_str = f"{duration:.1f}s"
                        else:
                            smi.duration_str = "N/A"
                    except Exception as e:
                        current_app.logger.debug(f"Could not get duration for {smi.original_filename}: {e}")
                        smi.duration_str = "N/A"

                except OSError: smi.size_str = "Error Size"
            else:
                smi.size_str = "File Hilang"
                smi.duration_str = "N/A"
                if smi.status not in ['success', 'failed_file_missing']:
                    smi.status = 'failed_file_missing'
                    smi.error_message = "File sumber fisik tidak ditemukan di server."
                    db.session.add(smi)
        if db.session.dirty:
            db.session.commit()

        for smi in smi_list:
            media_items.append({
                'id': smi.id,
                'original_filename': smi.original_filename,
                'display_filename': smi.display_filename,
                'status': smi.status,
                'file_exists_on_server': smi.file_exists_on_server,
                'size_str': smi.size_str or 'N/A',
                'duration_str': smi.duration_str or 'N/A',
                'created_at': smi.created_at.isoformat() if smi.created_at else None
            })

        return jsonify({
            'success': True,
            'media_items': media_items
        })

    except Exception as e:
        current_app.logger.error(f"Error getting source media list: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': 'Gagal memuat daftar video sumber'
        }), 500
