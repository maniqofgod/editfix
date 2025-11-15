# editor_app/asset_preparer.py
import os
import shutil
import json
from typing import Optional, Dict, Any, Tuple, List

# current_app akan tersedia karena fungsi-fungsi ini dipanggil dari dalam task Celery
# yang memiliki konteks aplikasi.
from flask import current_app 

from .models import db, SharedMedia
from .api_handlers import download_font, download_media

def prepare_font(font_family_name: Optional[str], temp_font_dir: str, logger, task_specific_assets_dir: Optional[str] = None) -> Tuple[Optional[str], str]:
    """
    Prepares a font for use by FFmpeg. Checks task-specific assets, system fonts, and then downloads.
    For ASS subtitles: returns font family name (not path) for FFmpeg subtitles filter
    For other uses: returns absolute path for FFmpeg drawtext filter
    """
    if not font_family_name:
        logger.warning("Font name not provided, defaulting to 'Arial'.")
        font_family_name = 'Arial'

    font_path_abs: Optional[str] = None
    ffmpeg_font_name_or_path: str = font_family_name

    # 1. Check for the font in the task-specific assets directory first.
    if task_specific_assets_dir:
        # A more robust check that doesn't assume the filename matches the family name exactly.
        # It checks if the font family name is part of the filename.
        try:
            for filename in os.listdir(task_specific_assets_dir):
                if font_family_name.lower().replace(" ", "") in filename.lower().replace(" ", ""):
                    if filename.lower().endswith(('.ttf', '.otf')):
                        potential_path = os.path.join(task_specific_assets_dir, filename)
                        font_path_abs = potential_path
                        # For ASS subtitles, use font family name, not path
                        # For drawtext, use escaped path
                        ffmpeg_font_name_or_path = font_family_name
                        logger.info(f"Found font '{font_family_name}' in task-specific assets as '{filename}'. Using font name for ASS: {ffmpeg_font_name_or_path}")
                        return font_path_abs, ffmpeg_font_name_or_path
        except FileNotFoundError:
            logger.warning(f"Task-specific assets directory '{task_specific_assets_dir}' not found during font search.")
            pass # Continue to other methods

    # 2. Check if the font is a system font.
    system_fonts = current_app.config.get('AVAILABLE_SYSTEM_FONTS', [])
    if font_family_name.lower() in [sf.lower() for sf in system_fonts]:
        logger.info(f"System font '{font_family_name}' selected for use.")
        if os.name == 'nt':
            # Map common font names to their Windows font file paths
            font_paths = {
                'arial': 'C:/Windows/Fonts/arial.ttf',
                'verdana': 'C:/Windows/Fonts/verdana.ttf',
                'times new roman': 'C:/Windows/Fonts/times.ttf',
                'impact': 'C:/Windows/Fonts/impact.ttf',
                'georgia': 'C:/Windows/Fonts/georgia.ttf',
                'courier new': 'C:/Windows/Fonts/cour.ttf'
            }
            font_key = font_family_name.lower()
            if font_key in font_paths:
                system_font_path = font_paths[font_key]
                if os.path.exists(system_font_path):
                    font_path_abs = system_font_path
                    # For ASS subtitles, use font family name, not path
                    ffmpeg_font_name_or_path = font_family_name
                    logger.info(f"Using system font file: {system_font_path}, ASS font name: {ffmpeg_font_name_or_path}")
                else:
                    logger.warning(f"System font file not found: '{system_font_path}'. Using font name only.")
                    ffmpeg_font_name_or_path = font_family_name
        return font_path_abs, ffmpeg_font_name_or_path

    # 3. If not found locally, attempt to download it.
    logger.info(f"Font '{font_family_name}' not found locally, attempting to download...")
    downloaded_path = download_font(font_family_name, temp_font_dir)

    if downloaded_path and os.path.exists(downloaded_path):
        font_path_abs = downloaded_path
        # For ASS subtitles, use font family name, not path
        ffmpeg_font_name_or_path = font_family_name
        logger.info(f"Font '{font_family_name}' downloaded. ASS font name: {ffmpeg_font_name_or_path}")
    else:
        logger.warning(f"Failed to download font '{font_family_name}'. Defaulting to Arial.")
        font_family_name = 'Arial' # Fallback
        ffmpeg_font_name_or_path = 'Arial'

    return font_path_abs, ffmpeg_font_name_or_path


def prepare_background_music(task_settings: Dict[str, Any], logger) -> Optional[str]:
    """
    Menyiapkan path absolut untuk BGM. Menangani semua sumber.
    File yang diunduh akan ditempatkan di folder aset spesifik task.
    """
    audio_mode = task_settings.get('audio_mode')
    if audio_mode not in ['replace', 'mix']:
        return None

    audio_source = task_settings.get('audio_source')
    assets_dir = task_settings.get('task_specific_assets_dir')
    if not assets_dir:
        logger.error("`task_specific_assets_dir` not found in settings for audio preparation.")
        return None

    if audio_source == 'library' and task_settings.get('shared_audio_id', '').isdigit():
        audio_id = int(task_settings['shared_audio_id'])
        audio_db_item = db.session.get(SharedMedia, audio_id)
        if audio_db_item and audio_db_item.media_type == 'audio':
            path_from_library = audio_db_item.get_full_server_path(current_app.config)
            if path_from_library and os.path.exists(path_from_library):
                logger.info(f"Using BGM from library: {os.path.basename(path_from_library)}")
                return path_from_library
        logger.warning(f"Audio from library (ID: {audio_id}) not found or path is invalid.")
    
    elif audio_source == 'local' and task_settings.get('local_audio_path'):
        temp_upload_path = task_settings['local_audio_path']
        if os.path.exists(temp_upload_path):
            bgm_basename = os.path.basename(temp_upload_path)
            task_asset_path = os.path.join(assets_dir, f"local_bgm_{task_settings.get('task_id', 'unk')}_{bgm_basename}")
            try:
                shutil.copy2(temp_upload_path, task_asset_path)
                logger.info(f"Local BGM copied to task asset folder: {os.path.basename(task_asset_path)}")
                return task_asset_path
            except Exception as e:
                logger.error(f"Failed to copy temporary local BGM '{temp_upload_path}': {e}", exc_info=True)
                return None
                
    elif audio_source == 'search' and task_settings.get('soundcloud_url'):
        sc_url = task_settings['soundcloud_url']
        
        # --- Logika Anti-Duplikasi Baru (Double-Checked Locking) ---
        # 1. Cek Pertama (sebelum download)
        existing_media = SharedMedia.query.filter_by(source_webpage_url=sc_url).first()
        if existing_media:
            existing_path = existing_media.get_full_server_path(current_app.config)
            if existing_path and os.path.exists(existing_path):
                logger.info(f"SoundCloud URL '{sc_url}' found in DB (first check). Using existing file.")
                return existing_path
            else:
                logger.warning(f"SoundCloud media for URL '{sc_url}' in DB but file missing. Re-downloading.")

        # 2. Jika tidak ada, unduh file
        logger.info(f"Downloading audio from SoundCloud URL: {sc_url}")
        downloaded_path = download_media(url=sc_url, target_dir=assets_dir, audio_format='mp3', prefix='sc_dl')
        
        if not (downloaded_path and os.path.exists(downloaded_path)):
            logger.error(f"Failed to download audio from SoundCloud URL: {sc_url}")
            return None

        logger.info(f"Successfully downloaded to temp path: {os.path.basename(downloaded_path)}")
        
        # 3. Cek Kedua (setelah download, sebelum commit) - untuk mengatasi race condition
        try:
            db.session.flush() # Pastikan sesi melihat data terbaru sebelum query
            second_check_media = SharedMedia.query.filter_by(source_webpage_url=sc_url).first()
            if second_check_media:
                logger.warning(f"Race condition detected. Another worker saved this URL while we were downloading.")
                # Hapus file yang baru diunduh karena sudah ada
                os.remove(downloaded_path)
                logger.info(f"Removed redundant download: {os.path.basename(downloaded_path)}")
                # Gunakan file yang sudah ada di database
                return second_check_media.get_full_server_path(current_app.config)

            # 4. Jika masih belum ada, simpan ke pustaka media
            shared_media_folder = current_app.config.get('SHARED_MEDIA_FOLDER')
            if not shared_media_folder:
                raise ValueError("SHARED_MEDIA_FOLDER is not configured.")
                
            audio_folder = os.path.join(shared_media_folder, 'audio')
            os.makedirs(audio_folder, exist_ok=True)
            
            library_filename = f"sc_{os.path.basename(downloaded_path)}"
            library_path = os.path.join(audio_folder, library_filename)
            
            shutil.copy2(downloaded_path, library_path)
            
            track_title = task_settings.get('soundcloud_track_title', 'SoundCloud Track')
            track_artist = task_settings.get('soundcloud_track_artist', 'SoundCloud Artist')
            display_name = f"{track_title} - {track_artist}"
            
            new_media = SharedMedia(
                media_type='audio',
                display_name=display_name,
                filename=library_filename,
                source_webpage_url=sc_url,
                is_verified=True,
                direct_stream_url=sc_url,
                title=track_title,
                uploader_artist=track_artist,
                is_manual_entry=False
            )
            db.session.add(new_media)
            db.session.commit()
            logger.info(f"Audio automatically saved to media library: {library_filename}")
            
            # Mengembalikan path asli yang diunduh untuk digunakan oleh task saat ini
            return downloaded_path

        except Exception as e:
            db.session.rollback()
            logger.error(f"Failed to save audio to media library: {e}", exc_info=True)
            # Jika gagal menyimpan, tetap gunakan file yang diunduh untuk task saat ini
            return downloaded_path

    logger.warning("No valid BGM file was prepared for 'replace' mode.")
    return None
