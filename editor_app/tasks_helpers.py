# editor_app/tasks_helpers.py
import json
from typing import Optional
from flask import current_app

from .celery_app import celery_app
from .models import Job, SourceMedia, User
from .extensions import db
from .task_router import UserTaskRouter

def _create_retry_task_helper(job_settings_dict: dict, smi_db_item: SourceMedia, user_for_job: User, logger_instance):
    """
    Helper terpusat untuk membuat dan mengirim task retry ke Celery.
    """
    logger_instance.info(f"Helper: Preparing Celery retry job for SMI ID: {smi_db_item.id}")

    current_task_settings = job_settings_dict.copy()

    current_task_settings['input_video_path'] = smi_db_item.server_path
    current_task_settings['original_filename'] = smi_db_item.original_filename
    current_task_settings['source_media_item_id'] = smi_db_item.id
    current_task_settings['user_id_for_job'] = user_for_job.id
    if current_app:
        current_task_settings['output_folder'] = current_app.config['PROCESSED_FOLDER']
    
    keys_to_remove_for_retry = [
        'subtitle_file_path', 'final_watermark_font_path', 'task_id',
        'bgm_path', 'watermark_image_path_abs',
        'local_audio_path', 'uploaded_watermark_image_path'
    ]
    for key in keys_to_remove_for_retry: 
        current_task_settings.pop(key, None)
    
    # Add user priority information
    priority = 'normal'
    if hasattr(user_for_job, 'priority_level'):
        priority = user_for_job.priority_level
    
    current_task_settings['priority'] = priority
    current_task_settings['user_id'] = user_for_job.id
    
    try:
        # Directly send task without trying to get task object first
        # This avoids the NotRegistered error
        routing_options = UserTaskRouter.get_queue_for_task(
            'editor_app.tasks.process_video_task',
            user_id=user_for_job.id,
            priority=priority
        )
        
        # Send the task with routing options
        task_retry_obj = celery_app.send_task(
            'editor_app.tasks.process_video_task',
            args=[current_task_settings],
            **routing_options
        )
        
        new_retry_job = Job(id=task_retry_obj.id, user_id=user_for_job.id, original_filename=smi_db_item.original_filename,
                            status='PENDING', settings_json=json.dumps(current_task_settings, default=str),
                            source_media_item_id=smi_db_item.id)
        db.session.add(new_retry_job)

        smi_db_item.status = 'queued'
        smi_db_item.last_job_id_processed = task_retry_obj.id
        smi_db_item.error_message = None
        db.session.add(smi_db_item)
        
        # Commit dan verifikasi perubahan
        try:
            db.session.commit()
            
            # Verifikasi bahwa entri Job berhasil dibuat
            verification_job = db.session.get(Job, task_retry_obj.id)
            if not verification_job:
                logger_instance.error(f"CRITICAL: Job entry verification failed for retry task ID {task_retry_obj.id}")
                # Coba commit lagi
                db.session.add(new_retry_job)
                db.session.commit()
        except Exception as e_commit:
            logger_instance.error(f"Database commit error in _create_retry_task_helper: {e_commit}", exc_info=True)
            # Coba rollback dan commit lagi
            db.session.rollback()
            db.session.add(new_retry_job)
            db.session.add(smi_db_item)
            db.session.commit()

        return True, f"Pekerjaan untuk '{smi_db_item.original_filename}' berhasil dikirim ulang."
    
    except Exception as e_create_retry:
        logger_instance.error(f"FAILED to create Celery retry job for SMI ID {smi_db_item.id}: {e_create_retry}", exc_info=True)
        return False, f"Gagal mengirim ulang '{smi_db_item.original_filename}'."

def enqueue_new_job(smi: SourceMedia, settings_from_form: dict, user: User, logger_instance, db_session_from_caller, job_name: Optional[str] = None):
    """
    Helper terpusat untuk membuat dan mengirimkan task BARU ke Celery.
    """
    logger_instance.info(f"Helper: Enqueuing new Celery job for SMI ID: {smi.id}")
    
    current_task_settings = settings_from_form.copy()
    
    keys_to_remove = [
        'subtitle_file_path', 'final_watermark_font_path', 
        'task_id', 'bgm_path', 'watermark_image_path_abs'
    ]
    for key in keys_to_remove:
        current_task_settings.pop(key, None)

    # Selalu tambahkan path video utama sebagai referensi, bahkan untuk mode combine/split
    current_task_settings.update({
        'input_video_path': smi.server_path,
        'original_filename': smi.original_filename,
    })

    current_task_settings.update({
        'source_media_item_id': smi.id, # Tetap gunakan ID pertama sebagai referensi
        'user_id_for_job': user.id
    })
    if 'output_folder' not in current_task_settings and current_app:
        current_task_settings['output_folder'] = current_app.config['PROCESSED_FOLDER']
    
    # Add user priority information
    priority = 'normal'
    if hasattr(user, 'priority_level'):
        priority = user.priority_level
    
    current_task_settings['priority'] = priority
    current_task_settings['user_id'] = user.id
    
    try:
        # Directly send task without trying to get task object first
        # This avoids the NotRegistered error
        routing_options = UserTaskRouter.get_queue_for_task(
            'editor_app.tasks.process_video_task',
            user_id=user.id,
            priority=priority
        )
        
        # Send the task with routing options
        celery_task_obj = celery_app.send_task(
            'editor_app.tasks.process_video_task',
            args=[current_task_settings],
            **routing_options
        )
        
        job_display_name = job_name or smi.original_filename
        new_job_entry = Job(id=celery_task_obj.id, user_id=user.id, original_filename=job_display_name,
                            status='PENDING', settings_json=json.dumps(current_task_settings, default=str),
                            source_media_item_id=smi.id)
        db_session_from_caller.add(new_job_entry)

        smi.status = 'queued'
        smi.last_job_id_processed = celery_task_obj.id
        smi.error_message = None
        db_session_from_caller.add(smi)
        
        # Commit the changes to the database to ensure the job is available to the worker
        try:
            db_session_from_caller.commit()
            
            # Verifikasi bahwa entri Job berhasil dibuat
            verification_job = db_session_from_caller.get(Job, celery_task_obj.id)
            if not verification_job:
                logger_instance.error(f"CRITICAL: Job entry verification failed for task ID {celery_task_obj.id}")
                # Coba commit lagi
                db_session_from_caller.add(new_job_entry)
                db_session_from_caller.commit()
        except Exception as e_commit:
            logger_instance.error(f"Database commit error in enqueue_new_job: {e_commit}", exc_info=True)
            # Coba rollback dan commit lagi
            db_session_from_caller.rollback()
            db_session_from_caller.add(new_job_entry)
            db_session_from_caller.add(smi)
            db_session_from_caller.commit()

        return True, f"Pekerjaan untuk '{smi.original_filename}' berhasil dikirim ke antrian."
    
    except Exception as e_enqueue:
        logger_instance.error(f"FAILED to enqueue new Celery job for SMI ID {smi.id}: {e_enqueue}", exc_info=True)
        smi.status = 'failed_to_queue'
        smi.error_message = f"Gagal mengirim ke antrian: {str(e_enqueue)[:200]}"
        return False, f"Gagal mengirim '{smi.original_filename}' ke antrian."
