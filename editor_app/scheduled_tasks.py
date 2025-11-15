# editor_app/scheduled_tasks.py
import os
import shutil
from datetime import datetime, timedelta
from .celery_app import celery_app
from .models import db, Job
from flask import current_app

@celery_app.task(name='app.tasks.cleanup_old_files')
def cleanup_old_files():
    """
    Membersihkan file hasil render yang lebih tua dari 24 jam.
    Tugas ini harus dijalankan secara berkala oleh Celery Beat.
    """
    logger = current_app.logger
    logger.info("--- [SCHEDULER] Starting cleanup of old processed files ---")
    
    try:
        # Tentukan batas waktu (24 jam yang lalu)
        expiration_date = datetime.utcnow() - timedelta(hours=24)
        
        # Cari semua pekerjaan yang berhasil dan lebih tua dari batas waktu
        jobs_to_cleanup = Job.query.filter(
            Job.status == 'SUCCESS',
            Job.finished_at < expiration_date
        ).all()
        
        if not jobs_to_cleanup:
            logger.info("[SCHEDULER] No old files to clean up.")
            return "No old files to clean up."

        deleted_count = 0
        processed_folder = current_app.config.get('PROCESSED_FOLDER')

        for job in jobs_to_cleanup:
            logger.info(f"[SCHEDULER] Processing job {job.id} finished at {job.finished_at}")
            result_data = job.get_result_dict()
            
            files_to_delete = []
            if result_data.get('type') in ['video_penuh', 'bundle', 'hightlight_combined', 'clips_cut_combined']:
                filename = result_data.get('filename') or result_data.get('output_filename')
                if filename:
                    files_to_delete.append(os.path.join(processed_folder, filename))
            elif result_data.get('type') in ['hightlight', 'clips_cut']:
                clips = result_data.get('clips', [])
                if clips:
                    # Path klip disimpan relatif terhadap folder 'processed'
                    # Contoh: "clips_TASKID/random_highlights_1.mp4"
                    clip_dir = os.path.dirname(clips[0].get('filename', ''))
                    if clip_dir:
                        full_clip_dir_path = os.path.join(processed_folder, clip_dir)
                        if os.path.isdir(full_clip_dir_path):
                            logger.info(f"[SCHEDULER] Deleting clip directory: {full_clip_dir_path}")
                            try:
                                shutil.rmtree(full_clip_dir_path)
                                deleted_count += 1
                            except OSError as e:
                                logger.error(f"[SCHEDULER] Failed to delete directory {full_clip_dir_path}: {e}")
                        else:
                             logger.warning(f"[SCHEDULER] Clip directory not found: {full_clip_dir_path}")

            for file_path in files_to_delete:
                if os.path.exists(file_path):
                    try:
                        os.remove(file_path)
                        logger.info(f"[SCHEDULER] Deleted file: {file_path}")
                        deleted_count += 1
                    except OSError as e:
                        logger.error(f"[SCHEDULER] Failed to delete file {file_path}: {e}")
                else:
                    logger.warning(f"[SCHEDULER] File not found for deletion: {file_path}")

            # Setelah file dihapus, perbarui status pekerjaan di database
            job.status = 'ARCHIVED'
            job.result_message = '{"status": "archived", "message": "Files deleted after 24 hours."}'
            db.session.add(job)

        db.session.commit()
        logger.info(f"--- [SCHEDULER] Cleanup finished. Deleted {deleted_count} files/directories. ---")
        return f"Cleanup finished. Deleted {deleted_count} files/directories."

    except Exception as e:
        logger.error(f"[SCHEDULER] An error occurred during cleanup: {e}", exc_info=True)
        db.session.rollback()
        return "An error occurred during cleanup."
