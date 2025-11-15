# editor_app/task_orchestrator.py
import os
import shutil
import math
import json
import uuid
import warnings
from typing import Dict, Any, List, Optional, Tuple

from celery import Task
from flask import current_app

# Suppress PyTorch FutureWarning about weights_only in whisper library
warnings.filterwarnings("ignore", message=".*You are using `torch.load` with `weights_only=False`.*", category=FutureWarning)

from .video_processor import trim_video, get_video_duration, merge_videos, picture_in_picture_videos
from .process_visuals_and_render_fixed import process_visuals_and_render
from .highlight_analyzer import HighlightAnalyzer
from .asset_preparer import prepare_font, prepare_background_music
from .autocaption_services import generate_ass_file, translate_ass_file
from .gemini_services import generate_thumbnail_text
from .thumbnail_generator import create_thumbnail
from .font_manager import FontManager, collect_fonts_for_ass
from .extensions import db
from .models import SharedMedia
import ffmpeg
from .process_visuals_and_render_fixed import _get_ffmpeg_path

class TaskOrchestrator:
    """
    Mengelola alur kerja untuk satu task pemrosesan video.
    Mulai dari persiapan, analisis, hingga rendering dan pembersihan.
    """
    def __init__(self, task_instance: Task, task_settings: Dict[str, Any], app_logger):
        self.task = task_instance
        self.settings = task_settings
        self.logger = app_logger
        
        self.task_id = self.task.request.id
        self.settings['task_id'] = self.task_id 
        
        self.temp_files_to_cleanup: List[str] = []
        self.temp_dirs_to_cleanup: List[str] = []
        self.original_filename_for_log = self.settings.get('original_filename', f'N/A_Orchestrator_{self.task_id}')
    
    def _update_progress(self, status_message: str, progress_percent: int, current_step: str):
        """Mengirim update progress ke Celery backend."""
        self.logger.info(f"[Orchestrator TASK:{self.task_id}] Progress ({progress_percent}%): {status_message} [Step: {current_step}]")
        meta_info = {
            'status': status_message, 
            'progress': max(0, min(100, progress_percent)), 
            'original_filename': self.original_filename_for_log,
            'current_step': current_step
        }
        self.task.update_state(state='PROGRESS', meta=meta_info)

    def run(self) -> Dict[str, Any]:
        """Menjalankan seluruh alur kerja pemrosesan video."""
        try:
            output_mode = self.settings.get('ai_output_mode')
            self.logger.info(f"--- [Orchestrator] Starting task in '{output_mode}' mode. ---")

            self._update_progress("Memulai persiapan lingkungan...", 2, "env_setup")
            self._prepare_environment_folders()
            self._update_progress("Lingkungan siap. Mempersiapkan aset...", 5, "asset_prep")
            self._prepare_assets()
            self._update_progress("Aset berhasil disiapkan.", 10, "asset_prep_done")

            clips_to_render = None
            
            if output_mode == 'bundle':
                self.logger.info("Bundle mode: Skipping preprocessing and analysis.")
                self.settings['input_for_visuals'] = self.settings['input_video_paths']
            else:
                self.logger.info("--- [Orchestrator] STAGE 2: VIDEO PRE-PROCESSING & ANALYSIS ---")
                
                autocaption_source = self.settings.get('autocaption_source', 'original')
                
                # Jika caption dari audio asli, transkrip dulu sebelum audio diubah
                if self.settings.get('autocaption_enabled') and autocaption_source == 'original':
                    self.logger.info("--- Transcribing from ORIGINAL audio source ---")
                    original_video_path = self.settings['input_video_path']
                    self._run_transcription(original_video_path)

                video_path_after_preprocessing, duration_for_analysis = self._preprocess_video()
                if not video_path_after_preprocessing or not os.path.exists(video_path_after_preprocessing):
                    raise RuntimeError("Pra-pemrosesan video gagal.")
                self.settings['input_for_visuals'] = video_path_after_preprocessing
                self._update_progress("Pra-pemrosesan video selesai.", 30, "video_preproc_done")

                # Jika caption dari audio hasil proses, transkrip setelah audio diubah
                if self.settings.get('autocaption_enabled') and autocaption_source == 'processed':
                    self.logger.info("--- Transcribing from PROCESSED audio source ---")
                    self._run_transcription(video_path_after_preprocessing)

                self.logger.info("--- [Orchestrator] STAGE 3: CONTENT ANALYSIS (HIGHLIGHTS/CLIPS) ---")
                _, clips_to_render = self._analyze_content(video_path_after_preprocessing, duration_for_analysis)
                self._update_progress("Analisis konten selesai.", 60, "content_analysis_done")

            self.logger.info("--- [Orchestrator] STAGE 4: FINAL RENDERING ---")
            self.logger.info(f"[Orchestrator] Final settings before render: {json.dumps(self.settings, default=str, indent=2)}")
            self._update_progress("Memulai proses rendering...", 70, "rendering_start")

            # Handle merge mode separately
            if output_mode == 'merge':
                # Prepare BGM if needed for merge mode
                audio_mode = self.settings.get('audio_mode', 'original')
                if audio_mode in ['replace', 'mix'] and not self.settings.get('bgm_path'):
                    audio_asset_path = prepare_background_music(self.settings, self.logger)
                    if audio_asset_path:
                        self.settings['bgm_path'] = audio_asset_path
                        self.logger.info(f"BGM prepared for merge mode: {os.path.basename(audio_asset_path)}")
                    elif audio_mode == 'replace':
                        self.logger.warning("BGM preparation failed for merge mode replace, reverting to original audio.")
                        self.settings['audio_mode'] = 'original'

                merge_result = self._handle_merge_mode()
                if merge_result['status'] == 'success':
                    # Generate thumbnail for merge mode if enabled
                    if self.settings.get('autothumbnail_enabled'):
                        self._update_progress("Membuat thumbnail AI untuk merge...", 96, "thumbnail_start")
                        final_video_path = merge_result.get('output_path')
                        if final_video_path and os.path.exists(final_video_path):
                            thumbnail_path = self._generate_ai_thumbnail(final_video_path)
                            if thumbnail_path:
                                merge_result['thumbnail_path'] = thumbnail_path
                                self._update_progress("Thumbnail AI berhasil dibuat untuk merge.", 98, "thumbnail_done")
                        else:
                            self.logger.warning("Cannot generate thumbnail for merge, final video path not found.")

                    self._update_progress("Merge video selesai.", 99, "merge_done")
                    return merge_result
                else:
                    raise RuntimeError(f"Merge mode failed: {merge_result.get('message', 'Unknown error')}")

            # Handle picture-in-picture mode separately
            if output_mode == 'picture_in_picture':
                # Prepare BGM if needed for picture-in-picture mode
                audio_mode = self.settings.get('audio_mode', 'original')
                if audio_mode in ['replace', 'mix'] and not self.settings.get('bgm_path'):
                    audio_asset_path = prepare_background_music(self.settings, self.logger)
                    if audio_asset_path:
                        self.settings['bgm_path'] = audio_asset_path
                        self.logger.info(f"BGM prepared for picture-in-picture mode: {os.path.basename(audio_asset_path)}")
                    elif audio_mode == 'replace':
                        self.logger.warning("BGM preparation failed for picture-in-picture mode replace, reverting to original audio.")
                        self.settings['audio_mode'] = 'original'

                pip_result = self._handle_picture_in_picture_mode()
                if pip_result['status'] == 'success':
                    # Generate thumbnail for picture-in-picture mode if enabled
                    if self.settings.get('autothumbnail_enabled'):
                        self._update_progress("Membuat thumbnail AI untuk picture-in-picture...", 96, "thumbnail_start")
                        final_video_path = pip_result.get('output_path')
                        if final_video_path and os.path.exists(final_video_path):
                            thumbnail_path = self._generate_ai_thumbnail(final_video_path)
                            if thumbnail_path:
                                pip_result['thumbnail_path'] = thumbnail_path
                                self._update_progress("Thumbnail AI berhasil dibuat untuk picture-in-picture.", 98, "thumbnail_done")
                        else:
                            self.logger.warning("Cannot generate thumbnail for picture-in-picture, final video path not found.")

                    self._update_progress("Picture-in-Picture video selesai.", 99, "pip_done")
                    return pip_result
                else:
                    raise RuntimeError(f"Picture-in-Picture mode failed: {pip_result.get('message', 'Unknown error')}")

            render_result = process_visuals_and_render(
                settings=self.settings,
                output_clips_info_list=clips_to_render,
                progress_callback=self._update_progress
            )

            self.logger.info("--- [Orchestrator] STAGE 5: FINALIZATION ---")
            if not isinstance(render_result, dict) or render_result.get('status') != 'success':
                raise RuntimeError(f"Rendering akhir gagal: {render_result.get('message', 'Kesalahan tidak diketahui.')}")
            
            self._update_progress("Pemrosesan video selesai.", 95, "rendering_done")

            if self.settings.get('autothumbnail_enabled'):
                self._update_progress("Membuat thumbnail AI...", 96, "thumbnail_start")
                final_video_path = render_result.get('output_path')
                if final_video_path and os.path.exists(final_video_path):
                    thumbnail_path = self._generate_ai_thumbnail(final_video_path)
                    if thumbnail_path:
                        render_result['thumbnail_path'] = thumbnail_path
                        self._update_progress("Thumbnail AI berhasil dibuat.", 98, "thumbnail_done")
                else:
                    self.logger.warning("Cannot generate thumbnail, final video path not found in render result.")

            self._update_progress("Finalisasi selesai.", 99, "finalizing")
            return render_result
        
        except Exception as e:
            self.logger.error(f"[Orchestrator TASK:{self.task_id}] An unrecoverable error occurred: {e}", exc_info=True)
            raise e

    def _prepare_environment_folders(self):
        """Membuat folder-folder yang dibutuhkan untuk task ini."""
        main_output_folder = self.settings.get('output_folder')
        if not main_output_folder or not os.path.isdir(main_output_folder):
            raise ValueError(f"Main output folder '{main_output_folder}' is not a valid directory.")
            
        task_specific_assets_dir = os.path.join(main_output_folder, f"task_assets_{self.task_id}")
        os.makedirs(task_specific_assets_dir, exist_ok=True)
        self.temp_dirs_to_cleanup.append(task_specific_assets_dir)
        
        self.settings['task_specific_assets_dir'] = task_specific_assets_dir
        self.settings['task_specific_fonts_dir'] = task_specific_assets_dir

    def _prepare_assets(self):
        """Prepares all assets like fonts, watermarks, and audio (BGM)."""
        # Define the central font storage directory
        shared_media_folder = current_app.config.get('SHARED_MEDIA_FOLDER')
        font_storage_dir = None
        if shared_media_folder:
            font_storage_dir = os.path.join(shared_media_folder, 'fonts')
            self.settings['font_storage_dir'] = font_storage_dir
            self.logger.info(f"Central font storage directory set to: {font_storage_dir}")
        else:
            self.logger.warning("SHARED_MEDIA_FOLDER not configured. Font handling may be limited.")

        # Helper function to reduce repetition
        def _setup_font(font_family_key: str, final_path_key: str, final_name_key: str):
            font_family = self.settings.get(font_family_key)
            if font_family:
                font_path, font_name = prepare_font(
                    font_family_name=font_family,
                    temp_font_dir=self.settings['task_specific_fonts_dir'],
                    logger=self.logger,
                    task_specific_assets_dir=font_storage_dir  # Pass the central font dir
                )
                self.settings[final_path_key] = font_path
                self.settings[final_name_key] = font_name

        # Prepare fonts for title, captions, and watermark
        output_mode = self.settings.get('ai_output_mode')

        # For merge mode, we need to prepare fonts even if other conditions aren't met
        # because merge applies filters after merging
        should_prepare_title_font = (
            self.settings.get('layout_title') or
            (output_mode == 'merge' and self.settings.get('title_font_family'))
        )

        if should_prepare_title_font:
            _setup_font('title_font_family', 'final_title_font_path', 'title_font_name_for_ffmpeg')

        # Prepare caption font with the same helper function as title and watermark
        if self.settings.get('autocaption_enabled'):
            user_selected_caption_font = self.settings.get('caption_font_family', 'Arial')
            self.logger.info(f"User selected caption font: '{user_selected_caption_font}'")
            _setup_font('caption_font_family', 'final_caption_font_path', 'final_caption_font_name')
            prepared_font_name = self.settings.get('final_caption_font_name', 'Unknown')
            prepared_font_path = self.settings.get('final_caption_font_path', 'Unknown')
            self.logger.info(f"Caption font prepared - Name: '{prepared_font_name}', Path: '{prepared_font_path}'")

        watermark_type = self.settings.get('watermark_type', 'none')
        should_prepare_watermark_font = (
            watermark_type == 'text' or
            (output_mode == 'merge' and watermark_type == 'text')
        )

        if should_prepare_watermark_font:
            _setup_font('watermark_font_family', 'final_watermark_font_path', 'watermark_font_name_for_ffmpeg')
        elif watermark_type == 'image':
            # Prioritize direct upload over library selection
            if self.settings.get('watermark_image_upload_path'):
                self.settings['watermark_image_path_abs'] = self.settings['watermark_image_upload_path']
                self.logger.info(f"Using directly uploaded watermark image: {self.settings['watermark_image_path_abs']}")
            elif self.settings.get('watermark_image_id', '').isdigit():
                media_item = db.session.get(SharedMedia, int(self.settings['watermark_image_id']))
                if media_item and media_item.media_type == 'overlay_image':
                    self.settings['watermark_image_path_abs'] = media_item.get_full_server_path(current_app.config)
                    self.logger.info(f"Using watermark image from library: {self.settings['watermark_image_path_abs']}")
        
        audio_asset_path = prepare_background_music(self.settings, self.logger)
        if audio_asset_path:
            self.settings['bgm_path'] = audio_asset_path
        elif self.settings.get('audio_mode') == 'replace': # Only applies if BGM is intended
            self.logger.warning(f"BGM preparation failed for mode 'replace'. Reverting to 'original'.")
            self.settings['audio_mode'] = 'original'
            self._update_progress("Gagal siapkan BGM, audio asli digunakan.", 25, "asset_prep_warning")
    
    def _preprocess_video(self) -> Tuple[str, float]:
        """Melakukan trim video dan semua pemrosesan audio dalam satu langkah FFmpeg."""
        import ffmpeg
        from .process_visuals_and_render_fixed import _get_ffmpeg_path, _run_ffmpeg_command
        from .video_processor import _parse_time_to_seconds

        current_path = self.settings['input_video_path']
        
        trimmed_path = trim_video(current_path, self.settings, self.logger)
        if trimmed_path != current_path:
            self.logger.info(f"Video trimmed to temp file: {os.path.basename(trimmed_path)}")
        
        duration_after_trim = get_video_duration(trimmed_path)
        self.logger.info(f"Duration for analysis (post-trim): {duration_after_trim}s")

        audio_mode = self.settings.get('audio_mode', 'original')
        final_output_path = os.path.join(self.settings['task_specific_assets_dir'], f"preprocessed_{self.task_id}.mp4")
        video_input_stream = ffmpeg.input(trimmed_path)

        try:
            probe = ffmpeg.probe(trimmed_path)
            has_audio_stream = any(s.get('codec_type') == 'audio' for s in probe.get('streams', []))
        except ffmpeg.Error:
            has_audio_stream = False

        # Kondisi 1: Hapus audio
        if audio_mode == 'remove' or (not has_audio_stream and audio_mode != 'replace'):
            self.logger.info("Removing audio stream or no audio to process.")
            stream = ffmpeg.output(video_input_stream.video, final_output_path, vcodec='copy', an=None)
        
        # Kondisi 2: Ganti atau Campur audio
        elif audio_mode == 'replace' and self.settings.get('bgm_path'):
            bgm_path = self.settings['bgm_path']
            mix_volume_mode = self.settings.get('mix_volume_mode', 'manual')

            if mix_volume_mode == 'auto':
                preset_value = self.settings.get('mix_volume_preset', 'original_70_bgm_30')
                self.logger.info(f"Using volume preset: {preset_value}")
                try:
                    parts = preset_value.split('_')
                    original_vol_percent = float(parts[1])
                    bgm_vol_percent = float(parts[3])
                except (ValueError, IndexError):
                    self.logger.warning(f"Invalid preset format '{preset_value}'. Falling back to 70/30.")
                    original_vol_percent, bgm_vol_percent = 70.0, 30.0
            else: # manual
                original_vol_percent = float(self.settings.get('original_video_volume_mix', 70))
                bgm_vol_percent = float(self.settings.get('bgm_volume_mix_percent', 30))

            original_video_volume = original_vol_percent / 100.0
            bgm_volume = bgm_vol_percent / 100.0
            
            bgm_input = ffmpeg.input(bgm_path)
            bgm_audio = bgm_input.audio

            # Terapkan pemotongan audio BGM jika ada
            audio_trim_start = _parse_time_to_seconds(self.settings.get('audio_trim_start'), self.logger)
            audio_trim_end = _parse_time_to_seconds(self.settings.get('audio_trim_end'), self.logger)
            
            if audio_trim_start is not None:
                self.logger.info(f"Applying BGM start trim: {audio_trim_start}s")
                bgm_audio = bgm_audio.filter('atrim', start=audio_trim_start)
                bgm_audio = bgm_audio.filter('asetpts', 'PTS-STARTPTS')

            # Logika baru untuk memastikan audio BGM sesuai dengan durasi video
            bgm_target_duration = duration_after_trim
            
            # Jika audio_trim_end diisi, durasi BGM dibatasi oleh itu ATAU durasi video
            if audio_trim_end is not None and audio_trim_end > (audio_trim_start or 0):
                user_defined_duration = audio_trim_end - (audio_trim_start or 0)
                # Ambil nilai yang lebih kecil antara durasi yang diinginkan pengguna dan durasi video
                bgm_target_duration = min(user_defined_duration, duration_after_trim)
                self.logger.info(f"BGM duration will be capped at {bgm_target_duration:.2f}s (min of user-defined {user_defined_duration:.2f}s and video {duration_after_trim:.2f}s).")

            # Logika baru: Loop audio jika lebih pendek, lalu potong sesuai durasi video
            # Ini memastikan audio selalu memiliki panjang yang sama dengan video
            self.logger.info(f"Looping and trimming BGM to match video duration of {duration_after_trim:.2f}s.")
            bgm_audio = bgm_audio.filter('aloop', loop=-1, size=2e9) # Loop indefinitely
            bgm_audio = bgm_audio.filter('atrim', duration=duration_after_trim)
            bgm_audio = bgm_audio.filter('asetpts', 'PTS-STARTPTS')

            bgm_audio = bgm_audio.filter('aformat', sample_fmts='fltp', sample_rates='44100', channel_layouts='stereo').filter('volume', volume=bgm_volume)

            if has_audio_stream and original_video_volume > 0.001: # Lakukan MIX
                self.logger.info(f"Mixing audio: Original at {original_vol_percent}%, BGM at {bgm_vol_percent}%")
                original_audio = video_input_stream.audio.filter('aformat', sample_fmts='fltp', sample_rates='44100', channel_layouts='stereo').filter('volume', volume=original_video_volume)
                # Gunakan 'duration=first' untuk memastikan output berhenti dengan video
                final_audio = ffmpeg.filter(
                    [original_audio, bgm_audio], 'amix', inputs=2, duration='first', dropout_transition=2, normalize=False
                ).filter('asetpts', 'PTS-STARTPTS')
            else: # Lakukan REPLACE
                self.logger.info(f"Replacing audio with BGM at {bgm_vol_percent}% volume (Original volume is {original_vol_percent}%).")
                final_audio = bgm_audio.filter('asetpts', 'PTS-STARTPTS')

            # Tidak perlu -shortest lagi karena durasi audio sudah diatur secara eksplisit
            stream = ffmpeg.output(video_input_stream.video, final_audio, final_output_path, vcodec='libx264', acodec='aac', audio_bitrate='320k', preset='fast', crf=23, ac=2)

        # Kondisi 3: Gunakan audio asli (dengan atau tanpa penyesuaian volume)
        else:
            self.logger.info("Processing 'original' audio mode.")
            original_video_volume = float(self.settings.get('original_video_volume', 100)) / 100.0
            if abs(original_video_volume - 1.0) > 0.01 and has_audio_stream:
                self.logger.info(f"Adjusting original audio volume to {original_video_volume*100}%.")
                audio_stream = video_input_stream.audio.filter('volume', volume=original_video_volume)
                stream = ffmpeg.output(video_input_stream.video, audio_stream, final_output_path, vcodec='libx264', acodec='aac', audio_bitrate='320k', preset='fast', crf=23, ac=2)
            else:
                self.logger.info("Original audio volume is 100% or no audio stream exists. Copying file directly.")
                shutil.copy(trimmed_path, final_output_path)
                return final_output_path, duration_after_trim
        
        cmd_list = ffmpeg.compile(stream, overwrite_output=True)
        self.logger.info(f"COMPILED FFMPEG COMMAND: {' '.join(cmd_list)}")
        _run_ffmpeg_command(cmd_list, _get_ffmpeg_path(self.settings))
        return final_output_path, duration_after_trim

    def _run_transcription(self, video_path: str):
        """Generates an ASS subtitle file using advanced FontManager."""
        self.logger.info(f"[TRANSCRIPTION] Starting transcription process for video: {os.path.basename(video_path)}")

        try:
            self._update_progress("Preparing fonts for subtitles...", 38, "autocaption_font_prep")

            # Initialize FontManager untuk handling font yang lebih advanced
            font_manager = FontManager(self.logger)

            # Validate font yang sudah disiapkan
            final_caption_font_name = self.settings.get('final_caption_font_name')
            if final_caption_font_name:
                font_validation = font_manager.validate_font_availability(final_caption_font_name)
                if not font_validation['available']:
                    self.logger.warning(f"Caption font '{final_caption_font_name}' not available. Status: {font_validation['status']}")
                    if font_validation['alternatives']:
                        alt_font = font_validation['alternatives'][0]
                        self.logger.info(f"Using alternative font: {alt_font}")
                        # Update settings dengan font alternatif
                        self.settings['final_caption_font_name'] = alt_font
                        # Cari path untuk font alternatif
                        alt_path = font_manager.find_font_in_system(alt_font)
                        if alt_path:
                            self.settings['final_caption_font_path'] = alt_path

            self.logger.info("[TRANSCRIPTION] Generating ASS file...")
            # Generate ASS file
            ass_file_path = generate_ass_file(
                video_path=video_path,
                settings=self.settings,
                task_specific_assets_dir=self.settings['task_specific_assets_dir'],
                logger=self.logger
            )

            if ass_file_path and os.path.exists(ass_file_path):
                file_size = os.path.getsize(ass_file_path)
                self.logger.info(f"[TRANSCRIPTION] ASS file successfully created: {ass_file_path} (size: {file_size} bytes)")

                # Gunakan FontManager untuk collect fonts yang dibutuhkan
                subtitle_font_dir = os.path.join(self.settings['task_specific_assets_dir'], 'subtitle_font')
                font_collection = collect_fonts_for_ass(ass_file_path, subtitle_font_dir, self.logger)

                self.logger.info(f"[TRANSCRIPTION] Font collection result: {len(font_collection['fonts_collected'])} collected, {len(font_collection['fonts_missing'])} missing")

                if font_collection['fonts_collected']:
                    self.settings['subtitle_fonts_dir'] = subtitle_font_dir
                    self._update_progress(f"Font preparation complete: {len(font_collection['fonts_collected'])} fonts collected", 42, "autocaption_font_done")
                else:
                    self.logger.warning("No fonts were collected for subtitles")
                    self._update_progress("Font preparation warning: No fonts collected", 42, "autocaption_font_warning")
            else:
                self.logger.error(f"[TRANSCRIPTION] ASS file generation failed - no file created or file doesn't exist")
                self.logger.error(f"[TRANSCRIPTION] Expected path: {self.settings['task_specific_assets_dir']}")
                self._update_progress("ASS file generation failed", 42, "autocaption_failed")
                return

            self._update_progress("Starting ASS subtitle generation...", 40, "autocaption_start")

            self.logger.info("[TRANSCRIPTION] Re-generating ASS file for final processing...")
            # Re-generate ASS file untuk memastikan konsistensi
            final_ass_file_path = generate_ass_file(
                video_path=video_path,
                settings=self.settings,
                task_specific_assets_dir=self.settings['task_specific_assets_dir'],
                logger=self.logger
            )

            if final_ass_file_path and os.path.exists(final_ass_file_path):
                self.settings['ass_file_path'] = final_ass_file_path
                self.logger.info(f"[TRANSCRIPTION] ASS file path set in settings: {final_ass_file_path}")
                self._update_progress("File subtitle ASS berhasil dibuat.", 45, "autocaption_done")

                # Check if translation is enabled
                auto_translate_enabled = self.settings.get('auto_translate_enabled', False)
                target_language = self.settings.get('target_language', 'en')

                if auto_translate_enabled and target_language != 'id':
                    self._update_progress("Memulai terjemahan subtitle...", 46, "translate_start")
                    self.logger.info(f"[TRANSCRIPTION] Auto translate enabled, translating ASS to {target_language}")

                    translated_ass_path = translate_ass_file(
                        ass_path=final_ass_file_path,
                        target_language=target_language,
                        task_specific_assets_dir=self.settings['task_specific_assets_dir'],
                        logger=self.logger
                    )

                    if translated_ass_path and os.path.exists(translated_ass_path):
                        self.settings['ass_file_path'] = translated_ass_path
                        self.logger.info(f"[TRANSCRIPTION] ASS translation successful, using translated file: {translated_ass_path}")
                        self._update_progress("Terjemahan subtitle berhasil.", 48, "translate_done")
                    else:
                        self.logger.warning(f"[TRANSCRIPTION] ASS translation failed, using original ASS file: {final_ass_file_path}")
                        self._update_progress("Gagal menerjemahkan subtitle.", 48, "translate_failed")
                else:
                    self.logger.info("[TRANSCRIPTION] Auto translate not enabled or target language is Indonesian, skipping translation")
            else:
                self.logger.error(f"[TRANSCRIPTION] Final ASS file generation failed")
                self.logger.error(f"[TRANSCRIPTION] Video path: {video_path}")
                self.logger.error(f"[TRANSCRIPTION] Settings keys: {list(self.settings.keys())}")
                self._update_progress("Gagal membuat file ASS.", 45, "autocaption_failed")
                return

        except Exception as e:
            self.logger.error(f"[TRANSCRIPTION] Unexpected error during transcription: {str(e)}", exc_info=True)
            self._update_progress("Unexpected error during transcription", 42, "autocaption_error")
            return

        self.logger.info(f"[TRANSCRIPTION] Transcription process completed successfully")

    def _analyze_content(self, video_path: str, video_duration: float) -> Tuple[List[Dict[str, Any]], Optional[List[Dict[str, Any]]]]:
        """Melakukan analisis konten (highlight/pemotongan) berdasarkan durasi video."""
        # Note: Highlight analysis based on transcript is now decoupled.
        # This part would need significant changes to re-integrate if needed.
        # For now, it will operate without transcript data.
        transcript_segments = [] 
        clips_to_render: Optional[List[Dict[str, Any]]] = None
        output_mode = self.settings.get('ai_output_mode', 'video_penuh')
        
        if output_mode == 'hightlight':
            self._update_progress("Analyzing for highlights...", 50, "highlight_analysis")
            try:
                analyzer = HighlightAnalyzer(video_path=video_path, transcript_segments=transcript_segments, logger=self.logger)
                keywords = [k.strip() for k in self.settings.get('highlight_keywords','').split(',') if k.strip()]
                clips_to_render, _ = analyzer.get_highlights(
                    num_highlights_desired=int(self.settings.get('random_clip_count', 3)),
                    clip_duration_target_seconds=int(self.settings.get('random_clip_duration', 15)),
                    custom_text_keywords=keywords
                )
                if not clips_to_render:
                    self.logger.warning("Highlight analysis did not find any suitable clips.")
            except Exception as e:
                self.logger.error(f"Highlight analysis failed: {e}. Will render the full video as fallback.", exc_info=True)
                
        elif output_mode == 'clips_cut':
            self._update_progress("Mempersiapkan pemotongan video...", 50, "split_setup")
            try:
                target_duration = int(self.settings.get('auto_split_duration', 60))
                if video_duration > 0 and target_duration > 0:
                    clips_to_render = []
                    num_clips = math.ceil(video_duration / target_duration)
                    for i in range(num_clips):
                        start = i * target_duration
                        end = min((i + 1) * target_duration, video_duration)
                        if start < end:
                            clips_to_render.append({'start_seconds': start, 'end_seconds': end})
                else:
                    self.logger.warning("Video duration is zero or invalid split duration, cannot perform splitting.")
            except Exception as e:
                self.logger.error(f"Gagal mempersiapkan klip untuk dipotong: {e}", exc_info=True)

        return transcript_segments, clips_to_render

    def _apply_visual_filters_to_merged_video(self, merged_video_path: str) -> str:
        """Apply visual filters (title, watermark, etc.) to a merged video."""
        try:
            self.logger.info(f"[MERGE-FILTERS] Applying visual filters to merged video: {os.path.basename(merged_video_path)}")

            # Check if any visual filters are needed
            has_title = bool(self.settings.get('layout_title'))
            has_watermark = self.settings.get('watermark_type', 'none') != 'none'
            has_caption = bool(self.settings.get('autocaption_enabled'))

            if not (has_title or has_watermark or has_caption):
                self.logger.info("[MERGE-FILTERS] No visual filters to apply, returning original merged video")
                return merged_video_path

            # Create output path for filtered video
            output_dir = self.settings.get('output_folder')
            task_id = self.settings.get('task_id', 'merge_task')
            output_filename = f"{task_id}_merged_filtered_{uuid.uuid4().hex[:8]}.mp4"
            filtered_output_path = os.path.join(output_dir, output_filename)

            # Import the filter application function
            from .process_visuals_and_render_fixed import _apply_filters, _get_ffmpeg_path, _run_ffmpeg_command, get_video_duration, has_audio_stream
            import ffmpeg

            # Get video info
            video_duration = get_video_duration(merged_video_path)
            has_audio = has_audio_stream(merged_video_path)

            # Create input stream
            input_stream = ffmpeg.input(merged_video_path)

            # Apply filters
            video_stream = _apply_filters(input_stream.video, self.settings)

            # Build output streams
            output_streams = [video_stream]
            if has_audio:
                output_streams.append(input_stream.audio)

            # Use GPU encoder if available
            from .process_visuals_and_render_fixed import get_optimal_gpu_encoder, GPU_INFO
            gpu_encoder = get_optimal_gpu_encoder('h264', GPU_INFO)

            if gpu_encoder != 'libx264':
                output_kwargs = {
                    'vcodec': gpu_encoder,
                    'preset': 'fast',
                    'cq': 23,
                    'acodec': 'aac',
                    'strict': '-2',
                    'movflags': '+faststart'
                }
                self.logger.info(f"[MERGE-FILTERS] Using GPU encoder: {gpu_encoder}")
            else:
                output_kwargs = {
                    'vcodec': 'libx264',
                    'preset': 'fast',
                    'crf': 23,
                    'acodec': 'aac',
                    'strict': '-2',
                    'movflags': '+faststart'
                }
                self.logger.info("[MERGE-FILTERS] Using CPU encoder: libx264")

            if not has_audio:
                output_kwargs['an'] = None

            # Create and run ffmpeg command
            output = ffmpeg.output(*output_streams, filtered_output_path, **output_kwargs)
            cmd = ffmpeg.compile(output, overwrite_output=True)
            _run_ffmpeg_command(cmd, _get_ffmpeg_path(self.settings))

            if os.path.exists(filtered_output_path) and os.path.getsize(filtered_output_path) > 0:
                self.logger.info(f"[MERGE-FILTERS] Successfully applied visual filters. Output: {os.path.basename(filtered_output_path)}")
                return filtered_output_path
            else:
                self.logger.error("[MERGE-FILTERS] Filtered video file not created or empty")
                return merged_video_path

        except Exception as e:
            self.logger.error(f"[MERGE-FILTERS] Failed to apply visual filters: {str(e)}", exc_info=True)
            return merged_video_path

    def _generate_ai_thumbnail(self, final_video_path: str) -> Optional[str]:
        """
        Orchestrates the entire AI thumbnail generation process.
        """
        self.logger.info("Starting AI thumbnail generation process...")
        
        # Save thumbnails in a dedicated folder within the main processed folder
        processed_folder = current_app.config['PROCESSED_FOLDER']
        thumbnail_dir = os.path.join(processed_folder, 'thumbnails')
        os.makedirs(thumbnail_dir, exist_ok=True)

        # Use a temporary directory for intermediate files like the video frame
        assets_dir = self.settings.get('task_specific_assets_dir')
        if not assets_dir:
            self.logger.error("Cannot generate thumbnail, task_specific_assets_dir not found.")
            return None

        # 1. Extract a frame from the video (e.g., from the middle)
        frame_output_path = os.path.join(assets_dir, f"thumbnail_base_frame_{self.task_id}.jpg")
        try:
            duration = get_video_duration(final_video_path)
            midpoint = duration / 2
            (
                ffmpeg.input(final_video_path, ss=midpoint)
                .output(frame_output_path, vframes=1, format='image2', vcodec='mjpeg')
                .overwrite_output()
                .run(quiet=True, cmd=_get_ffmpeg_path(self.settings))
            )
            if not os.path.exists(frame_output_path):
                raise RuntimeError("FFmpeg failed to extract frame.")
            self.logger.info(f"Successfully extracted frame to {frame_output_path}")
        except Exception as e:
            self.logger.error(f"Failed to extract frame for thumbnail: {e}", exc_info=True)
            return None

        # 2. Get transcript for context
        transcript = ""
        ass_path = self.settings.get('ass_file_path')
        if ass_path and os.path.exists(ass_path):
            try:
                with open(ass_path, 'r', encoding='utf-8') as f:
                    lines = [line.split(',', 9)[-1].strip() for line in f if line.startswith('Dialogue:')]
                    transcript = " ".join(lines)
            except Exception as e:
                self.logger.error(f"Failed to read transcript from ASS file: {e}")
        
        # 3. Generate catchy text with Gemini
        thumbnail_text_result = generate_thumbnail_text(transcript, self.original_filename_for_log)
        if 'error' in thumbnail_text_result or not thumbnail_text_result.get('text'):
            self.logger.error(f"Failed to generate thumbnail text: {thumbnail_text_result.get('error', 'No text returned.')}")
            # Fallback to a simpler title
            thumbnail_text = self.original_filename_for_log.replace('_', ' ').replace('-', ' ')
        else:
            thumbnail_text = thumbnail_text_result['text']

        # 4. Create the thumbnail image
        final_thumbnail_path = os.path.join(thumbnail_dir, f"thumbnail_{self.task_id}.jpg")
        
        # Use a default or specified font for the thumbnail text
        # For simplicity, we'll find a default font here or use None
        font_path = self.settings.get('final_title_font_path') # Reuse title font if available
        if not font_path or not os.path.exists(font_path):
             font_path = None # Let the thumbnail generator find a default

        generated_path = create_thumbnail(
            base_image_path=frame_output_path,
            text=thumbnail_text.upper(), # Use uppercase for impact
            output_path=final_thumbnail_path,
            font_path=font_path,
            font_size=80
        )

        if generated_path:
            self.logger.info(f"Successfully created final thumbnail: {generated_path}")
            return generated_path
        else:
            self.logger.error("Thumbnail creation function failed.")
            return None

    def _handle_merge_mode(self) -> Dict[str, Any]:
        """Menangani mode merge untuk menggabungkan 1 atau 2 video."""
        try:
            self.logger.info("--- [Orchestrator] Handling merge mode ---")

            # Ambil input video paths (SourceMedia videos)
            input_paths = self.settings.get('input_video_paths', [])
            if len(input_paths) != 1:
                return {"status": "failure", "message": "Merge mode requires exactly 1 video from SourceMedia."}

            video1_path = input_paths[0]  # Video from SourceMedia (checkbox selection)

            # Validasi file video1 ada
            if not os.path.exists(video1_path):
                return {"status": "failure", "message": f"Source video file not found: {video1_path}"}

            # Get merge video2 ID from SharedMedia
            merge_video2_id = self.settings.get('merge_video2_id')
            if not merge_video2_id:
                return {"status": "failure", "message": "Merge video 2 ID not provided."}

            # Ambil output aspect ratio dari settings
            output_aspect_ratio = self.settings.get('merge_output_aspect_ratio', '16:9')
            if output_aspect_ratio not in ['9:16', '16:9']:
                output_aspect_ratio = '16:9'  # Default to landscape

            # Buat output path
            output_dir = self.settings.get('output_folder')
            task_id = self.settings.get('task_id', 'merge_task')
            original_filename = self.settings.get('original_filename', '')

            # Use only video 1 filename for merge output, preserving Unicode characters
            # Get video 1's original filename from the settings
            video1_filename = ""
            if self.settings.get('source_media_ids_for_job') and len(self.settings['source_media_ids_for_job']) > 0:
                from .models import SourceMedia
                video1_sm = db.session.get(SourceMedia, self.settings['source_media_ids_for_job'][0])
                if video1_sm:
                    # Use display_filename if available, otherwise original_filename
                    video1_filename = video1_sm.display_filename or video1_sm.original_filename or ""

            # Preserve Unicode characters in filename, only replace problematic characters
            safe_filename = "".join([c if c.isalnum() or c in '.-_ ' else '_' for c in video1_filename])[:50] if video1_filename else ''
            output_filename = f"{task_id}_merged_{safe_filename}.mp4"
            output_path = os.path.join(output_dir, output_filename)

            self.logger.info(f"[MERGE] Merging videos with aspect ratio: {output_aspect_ratio}")
            self.logger.info(f"[MERGE] Video1 (SourceMedia): {os.path.basename(video1_path)}")
            self.logger.info(f"[MERGE] Video2 (SharedMedia ID): {merge_video2_id}")
            self.logger.info(f"[MERGE] Output path: {output_path}")

            # Lakukan merge dengan video2_id untuk SharedMedia lookup
            if merge_videos(video1_path, None, output_path, output_aspect_ratio, self.settings, self.logger, merge_video2_id):
                # Apply visual filters (title, watermark, etc.) to the merged video
                self.logger.info("[MERGE] Applying visual filters to merged video...")
                final_output_path = self._apply_visual_filters_to_merged_video(output_path)

                file_size = os.path.getsize(final_output_path)
                return {
                    "status": "success",
                    "output_path": final_output_path,
                    "filename": os.path.basename(final_output_path),
                    "total_size": file_size,
                    "type": "merge"
                }
            else:
                return {"status": "failure", "message": "Video merge failed."}

        except Exception as e:
            self.logger.error(f"[Orchestrator] Error in merge mode: {str(e)}", exc_info=True)
            return {"status": "failure", "message": f"Merge processing error: {str(e)}"}

    def _handle_picture_in_picture_mode(self) -> Dict[str, Any]:
        """Menangani mode picture-in-picture untuk membuat efek inset video."""
        try:
            self.logger.info("--- [Orchestrator] Handling picture-in-picture mode ---")

            # Ambil input video paths
            input_paths = self.settings.get('input_video_paths', [])
            if len(input_paths) != 2:
                return {"status": "failure", "message": "Picture-in-Picture mode requires exactly 2 videos."}

            video1_path = input_paths[0]
            video2_path = input_paths[1]

            # Validasi file ada
            if not os.path.exists(video1_path):
                return {"status": "failure", "message": f"First video file not found: {video1_path}"}
            if not os.path.exists(video2_path):
                return {"status": "failure", "message": f"Second video file not found: {video2_path}"}

            # Buat output path
            output_dir = self.settings.get('output_folder')
            task_id = self.settings.get('task_id', 'pip_task')
            original_filename = self.settings.get('original_filename', '')

            # Use only video 1 filename for picture-in-picture output, preserving Unicode characters
            # Get video 1's original filename from the settings
            video1_filename = ""
            if self.settings.get('pip_smi_ids') and len(self.settings['pip_smi_ids']) > 0:
                from .models import SourceMedia
                video1_sm = db.session.get(SourceMedia, self.settings['pip_smi_ids'][0])
                if video1_sm:
                    # Use display_filename if available, otherwise original_filename
                    video1_filename = video1_sm.display_filename or video1_sm.original_filename or ""

            # Preserve Unicode characters in filename, only replace problematic characters
            safe_filename = "".join([c if c.isalnum() or c in '.-_ ' else '_' for c in video1_filename])[:50] if video1_filename else ''
            output_filename = f"{task_id}_pip_{safe_filename}.mp4"
            output_path = os.path.join(output_dir, output_filename)

            self.logger.info(f"[PIP] Creating Picture-in-Picture effect")
            self.logger.info(f"[PIP] Output path: {output_path}")

            # Lakukan picture-in-picture processing
            if picture_in_picture_videos(video1_path, video2_path, output_path, self.settings, self.logger):
                # Apply visual filters (title, watermark, etc.) to the picture-in-picture video
                self.logger.info("[PIP] Applying visual filters to picture-in-picture video...")
                final_output_path = self._apply_visual_filters_to_pip_video(output_path)

                file_size = os.path.getsize(final_output_path)
                return {
                    "status": "success",
                    "output_path": final_output_path,
                    "filename": os.path.basename(final_output_path),
                    "total_size": file_size,
                    "type": "picture_in_picture"
                }
            else:
                return {"status": "failure", "message": "Picture-in-Picture processing failed."}

        except Exception as e:
            self.logger.error(f"[Orchestrator] Error in picture-in-picture mode: {str(e)}", exc_info=True)
            return {"status": "failure", "message": f"Picture-in-Picture processing error: {str(e)}"}

    def _apply_visual_filters_to_pip_video(self, pip_video_path: str) -> str:
        """Apply visual filters (title, watermark, etc.) to a picture-in-picture video."""
        try:
            self.logger.info(f"[PIP-FILTERS] Applying visual filters to picture-in-picture video: {os.path.basename(pip_video_path)}")

            # Check if any visual filters are needed
            has_title = bool(self.settings.get('layout_title'))
            has_watermark = self.settings.get('watermark_type', 'none') != 'none'
            has_caption = bool(self.settings.get('autocaption_enabled'))

            if not (has_title or has_watermark or has_caption):
                self.logger.info("[PIP-FILTERS] No visual filters to apply, returning original picture-in-picture video")
                return pip_video_path

            # Create output path for filtered video
            output_dir = self.settings.get('output_folder')
            task_id = self.settings.get('task_id', 'pip_task')
            output_filename = f"{task_id}_pip_filtered_{uuid.uuid4().hex[:8]}.mp4"
            filtered_output_path = os.path.join(output_dir, output_filename)

            # Import the filter application function
            from .process_visuals_and_render_fixed import _apply_filters, _get_ffmpeg_path, _run_ffmpeg_command, get_video_duration, has_audio_stream
            import ffmpeg

            # Get video info
            video_duration = get_video_duration(pip_video_path)
            has_audio = has_audio_stream(pip_video_path)

            # Create input stream
            input_stream = ffmpeg.input(pip_video_path)

            # Apply filters
            video_stream = _apply_filters(input_stream.video, self.settings)

            # Build output streams
            output_streams = [video_stream]
            if has_audio:
                output_streams.append(input_stream.audio)

            # Use GPU encoder if available
            from .process_visuals_and_render_fixed import get_optimal_gpu_encoder, GPU_INFO
            gpu_encoder = get_optimal_gpu_encoder('h264', GPU_INFO)

            if gpu_encoder != 'libx264':
                output_kwargs = {
                    'vcodec': gpu_encoder,
                    'preset': 'fast',
                    'cq': 23,
                    'acodec': 'aac',
                    'strict': '-2',
                    'movflags': '+faststart'
                }
                self.logger.info(f"[PIP-FILTERS] Using GPU encoder: {gpu_encoder}")
            else:
                output_kwargs = {
                    'vcodec': 'libx264',
                    'preset': 'fast',
                    'crf': 23,
                    'acodec': 'aac',
                    'strict': '-2',
                    'movflags': '+faststart'
                }
                self.logger.info("[PIP-FILTERS] Using CPU encoder: libx264")

            if not has_audio:
                output_kwargs['an'] = None

            # Create and run ffmpeg command
            output = ffmpeg.output(*output_streams, filtered_output_path, **output_kwargs)
            cmd = ffmpeg.compile(output, overwrite_output=True)
            _run_ffmpeg_command(cmd, _get_ffmpeg_path(self.settings))

            if os.path.exists(filtered_output_path) and os.path.getsize(filtered_output_path) > 0:
                self.logger.info(f"[PIP-FILTERS] Successfully applied visual filters. Output: {os.path.basename(filtered_output_path)}")
                return filtered_output_path
            else:
                self.logger.error("[PIP-FILTERS] Filtered video file not created or empty")
                return pip_video_path

        except Exception as e:
            self.logger.error(f"[PIP-FILTERS] Failed to apply visual filters: {str(e)}", exc_info=True)
            return pip_video_path

    def cleanup(self):
        """Membersihkan semua file dan direktori temporer yang dibuat oleh orchestrator."""
        self.logger.info(f"[Orchestrator TASK:{self.task_id}] Starting cleanup process...")
        for f_path in self.temp_files_to_cleanup:
            if f_path and os.path.exists(f_path):
                try:
                    os.remove(f_path)
                except OSError as e:
                    self.logger.warning(f"Failed to delete temp file '{f_path}': {e}")

        for d_path in self.temp_dirs_to_cleanup:
            if d_path and os.path.exists(d_path):
                try:
                    shutil.rmtree(d_path)
                except OSError as e:
                    self.logger.warning(f"Failed to delete temp directory '{d_path}': {e}")

        self.logger.info(f"[Orchestrator TASK:{self.task_id}] Cleanup finished.")
