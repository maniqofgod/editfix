# editor_app/tasks.py
import datetime
import traceback
import os
import json
import logging
import time

from .celery_app import celery_app 
from . import create_app 
from .extensions import db 
from .models import Job, SourceMedia
from .task_orchestrator import TaskOrchestrator

from celery.signals import worker_process_init
from sqlalchemy import or_
from sqlalchemy.exc import OperationalError, DBAPIError

@worker_process_init.connect(weak=False)
def on_worker_start(sender=None, **kwargs):
    """
    Fungsi ini dijalankan saat worker Celery dimulai.
    Ini akan memeriksa tugas yang tertunda dan mengirimkannya kembali ke antrian jika perlu.
    """
    temp_app = create_app(os.getenv('FLASK_CONFIG') or 'default')
    with temp_app.app_context():
        logger = temp_app.logger
        logger.info("--- [CELERY WORKER START] Checking for stale tasks... ---")
        
        # Hanya anggap "stale" jika sudah lebih dari 5 menit untuk menghindari re-queue loop
        stale_time = datetime.datetime.utcnow() - datetime.timedelta(minutes=5)
        
        stale_jobs = Job.query.filter(
            or_(
                (Job.status == 'PENDING' and Job.created_at < stale_time),
                (Job.status == 'STARTED' and Job.started_at < stale_time)
            )
        ).all()
        
        if not stale_jobs:
            logger.info("--- [CELERY WORKER START] No stale tasks found. ---")
            return
            
        logger.info(f"--- [CELERY WORKER START] Found {len(stale_jobs)} stale tasks. Re-queueing... ---")
        
        for job in stale_jobs:
            try:
                # Periksa apakah tugas masih ada di antrian
                task = celery_app.AsyncResult(job.id)
                
                # Jika tugas tidak ada di antrian, kirim ulang
                if task.state not in ['PENDING', 'STARTED', 'RETRY']:
                    logger.info(f"--- [CELERY WORKER START] Re-queueing task {job.id} ---")
                    
                    # Dapatkan pengaturan tugas dari database
                    settings = json.loads(job.settings_json)
                    
                    # Kirim ulang tugas ke Celery
                    celery_app.send_task(
                        'editor_app.tasks.process_video_task',
                        args=[settings],
                        task_id=job.id
                    )
                    
                    # Perbarui status Job di database
                    job.status = 'PENDING'
                    db.session.commit()
                    
            except Exception as e:
                logger.error(f"--- [CELERY WORKER START] Failed to re-queue task {job.id}: {e} ---")
                db.session.rollback()
                
        logger.info("--- [CELERY WORKER START] Stale task check complete. ---")


@celery_app.task(bind=True, name='editor_app.tasks.process_video_task', acks_late=True, track_started=True)
def process_video_task(self, settings: dict):
    app = create_app(os.getenv('FLASK_CONFIG') or 'default')
    orchestrator = None
    job_id = self.request.id
    
    # Get user priority from settings
    user_id = settings.get('user_id')
    priority = settings.get('priority', 'normal')
    
    with app.app_context():
        logger = app.logger
        job_db = None
        
        try:
            # Coba beberapa kali untuk mendapatkan entri Job dari database
            max_retries = 3
            retry_delay = 2  # detik
            
            for attempt in range(max_retries):
                job_db = db.session.get(Job, job_id)
                if job_db:
                    break
                    
                if attempt < max_retries - 1:
                    logger.warning(f"[TASK ID:{job_id}] Job DB entry not found, retrying in {retry_delay}s (attempt {attempt+1}/{max_retries})")
                    time.sleep(retry_delay)
                    # Refresh koneksi database untuk memastikan kita mendapatkan data terbaru
                    db.session.rollback()
            
            if not job_db:
                # Jika masih tidak ditemukan setelah beberapa percobaan, coba buat entri Job baru
                logger.warning(f"[TASK ID:{job_id}] Creating emergency Job entry for task")
                
                # Ekstrak informasi dari settings
                user_id = settings.get('user_id')
                original_filename = settings.get('original_filename', 'Unknown File')
                source_media_id = settings.get('source_media_item_id')
                
                if not user_id:
                    raise ValueError(f"Cannot create emergency Job: user_id not found in settings")
                
                # Buat entri Job darurat
                job_db = Job(
                    id=job_id,
                    user_id=user_id,
                    original_filename=original_filename,
                    status='STARTED',
                    settings_json=json.dumps(settings, default=str),
                    source_media_item_id=source_media_id
                )
                db.session.add(job_db)
                
                # Jika ada source_media_id, coba dapatkan dan perbarui
                if source_media_id:
                    source_media = db.session.get(SourceMedia, source_media_id)
                    if source_media:
                        source_media.status = 'processing'
                        source_media.error_message = None
                        source_media.last_job_id_processed = job_id
                        job_db.source_media = source_media
            else:
                # Update status jika entri Job ditemukan
                job_db.status = 'STARTED'
                job_db.started_at = datetime.datetime.utcnow()
                if job_db.source_media:
                    job_db.source_media.status = 'processing'
                    job_db.source_media.error_message = None
            
            db.session.commit()
            logger.info(f"[TASK ID:{job_id}] Status set to STARTED.")
        except Exception as e_initial:
            logger.error(f"!!! [TASK FATAL ID:{job_id}] Failed during initial setup: {e_initial}", exc_info=True)
            db.session.rollback()
            return

        execution_success = False
        result_or_error_data = None
        
        try:
            orchestrator = TaskOrchestrator(
                task_instance=self, task_settings=settings,
                app_logger=logger
            )
            result_or_error_data = orchestrator.run()
            execution_success = True
            logger.info(f"--- [TASK ID:{job_id}] Orchestrator finished successfully. ---")
        except Exception as e:
            logger.error(f"!!! [TASK FAILURE ID:{job_id}] Exception caught during orchestration: {e}", exc_info=True)
            execution_success = False
            result_or_error_data = {
                'error_type': type(e).__name__,
                'error_message': str(e),
                'traceback': traceback.format_exc()
            }
        
        try:
            final_job_db = db.session.get(Job, job_id)
            if not final_job_db:
                logger.error(f"!!! [TASK CRITICAL ID:{job_id}] Could not retrieve job for final update.")
                return

            if execution_success:
                final_job_db.status = 'SUCCESS'
                final_job_db.result_message_normalized = result_or_error_data
                final_job_db.result_file_size = result_or_error_data.get('total_size')
                
                # Logika baru untuk memperbarui status SEMUA SMI yang terlibat
                job_settings = json.loads(final_job_db.settings_json)
                if job_settings.get('ai_output_mode') == 'combine' and 'source_media_ids_for_job' in job_settings:
                    smi_ids_to_update = job_settings['source_media_ids_for_job']
                    logger.info(f"[TASK ID:{job_id}] Combine job success. Updating status for SMIs: {smi_ids_to_update}")
                    all_smis = SourceMedia.query.filter(SourceMedia.id.in_(smi_ids_to_update)).all()
                    for smi in all_smis:
                        smi.mark_as_processed(success=True)
                elif final_job_db.source_media:
                    # Logika lama untuk mode non-combine
                    final_job_db.source_media.mark_as_processed(success=True)
                    
                    # Check if this source media should be deleted
                    if final_job_db.source_media.should_be_deleted():
                        logger.info(f"[TASK ID:{job_id}] Source media marked for deletion after successful processing")
                        try:
                            # Delete the actual file if it exists
                            if os.path.exists(final_job_db.source_media.server_path):
                                os.remove(final_job_db.source_media.server_path)
                                logger.info(f"[TASK ID:{job_id}] Deleted source media file: {final_job_db.source_media.server_path}")
                        except Exception as e_delete:
                            logger.error(f"[TASK ID:{job_id}] Failed to delete source media file: {e_delete}")
            else:
                final_job_db.status = 'FAILURE'
                final_job_db.result_message_normalized = result_or_error_data
                if final_job_db.source_media:
                    # Mark source media as processed with failure
                    final_job_db.source_media.mark_as_processed(success=False)
                    final_job_db.source_media.error_message = f"{result_or_error_data.get('error_type', 'Unknown')}: {result_or_error_data.get('error_message', '')[:400]}"

            final_job_db.finished_at = datetime.datetime.utcnow()
            
            db.session.commit()
            logger.info(f"--- [TASK FINISH ID:{job_id}] Final status '{final_job_db.status}' committed. ---")

        except Exception as e_commit:
            logger.error(f"!!! [TASK CRITICAL ID:{job_id}] FAILED TO COMMIT FINAL STATE: {e_commit}", exc_info=True)
            db.session.rollback()

        finally:
            if orchestrator:
                orchestrator.cleanup()
        
        return result_or_error_data if execution_success else None
