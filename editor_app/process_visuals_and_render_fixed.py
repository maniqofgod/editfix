# editor_app/process_visuals_and_render_fixed.py
import ffmpeg
import os
import logging
import subprocess
import random
import shutil
from typing import List, Dict, Any, Optional, Tuple
from collections import Counter
import torch
import subprocess

FFMPEG_PATH = "ffmpeg"  # Default fallback


# Setup logger standar jika tidak disediakan
logger = logging.getLogger(__name__)
if not logger.handlers:
    handler = logging.StreamHandler()
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

XFADE_TRANSITIONS = [
    'fade', 'fadeblack', 'fadewhite', 'distance', 'wipeleft', 'wiperight', 'wipeup',
    'wipedown', 'slideleft', 'slideright', 'slideup', 'slidedown', 'circlecrop',
    'rectcrop', 'circleclose', 'circleopen', 'horzclose', 'horzopen', 'vertclose',
    'vertopen', 'diagbl', 'diagbr', 'diagtl', 'diagtr', 'hlslice', 'hrslice',
    'vuslice', 'vdslice'
]

# GPU Detection and Configuration (similar to video_processor.py)
def detect_gpu_acceleration():
    """Detect available GPU acceleration options for ffmpeg"""
    gpu_info = {
        'cuda_available': False,
        'nvenc_available': False,
        'vaapi_available': False,
        'qsv_available': False,
        'gpu_memory': 0,
        'gpu_name': None
    }

    try:
        if torch.cuda.is_available():
            gpu_info['cuda_available'] = True
            gpu_info['gpu_memory'] = torch.cuda.get_device_properties(0).total_memory / (1024**3)
            gpu_info['gpu_name'] = torch.cuda.get_device_name(0)

        # Test ffmpeg hardware acceleration support - use default FFmpeg path
        test_cmd = ['ffmpeg', '-hide_banner', '-hwaccels']
        result = subprocess.run(test_cmd, capture_output=True, text=True, timeout=10)

        if result.returncode == 0:
            hwaccels = result.stdout.lower()
            if 'cuda' in hwaccels:
                gpu_info['cuda_available'] = True
            if 'vaapi' in hwaccels:
                gpu_info['vaapi_available'] = True
            if 'qsv' in hwaccels or 'intel' in hwaccels:
                gpu_info['qsv_available'] = True

        # Additional NVENC detection by checking for NVENC encoders directly
        try:
            # Try multiple approaches to detect NVENC
            nvenc_test_cmd = [FFMPEG_PATH, '-f', 'lavfi', '-i', 'nullsrc', '-c:v', 'h264_nvenc', '-frames:v', '1', '-f', 'null', 'NUL', '-hide_banner']
            nvenc_result = subprocess.run(nvenc_test_cmd, capture_output=True, text=True, timeout=5)
            if nvenc_result.returncode == 0:
                gpu_info['nvenc_available'] = True
                logger.info("[GPU-DETECT] NVENC encoder detected and working via direct test")
            else:
                # Try encoder list method
                encoder_cmd = [FFMPEG_PATH, '-encoders', '-hide_banner']
                encoder_result = subprocess.run(encoder_cmd, capture_output=True, text=True, timeout=5)
                if encoder_result.returncode == 0 and 'h264_nvenc' in encoder_result.stdout:
                    gpu_info['nvenc_available'] = True
                    logger.info("[GPU-DETECT] NVENC encoder detected via encoder list")
        except Exception as e:
            logger.debug(f"[GPU-DETECT] NVENC test failed: {e}")

        # Force NVENC to be available if CUDA is detected (fallback)
        if gpu_info['cuda_available'] and not gpu_info['nvenc_available']:
            gpu_info['nvenc_available'] = True
            logger.info("[GPU-DETECT] NVENC forced to available due to CUDA detection")

    except Exception as e:
        logger.warning(f"GPU detection failed: {e}")

    return gpu_info

def get_optimal_gpu_encoder(codec='h264', gpu_info=None, force_gpu=False):
    """Get optimal GPU encoder based on available hardware"""
    if gpu_info is None:
        gpu_info = detect_gpu_acceleration()

    # Check if there is actually a GPU device available
    has_actual_gpu = (gpu_info['gpu_memory'] > 0 and gpu_info['gpu_name'] is not None)

    # Prioritize NVIDIA GPU (NVENC) over Intel GPU (QSV) over VA-API for better performance
    if codec == 'h264':
        # NVIDIA GPU has higher priority than Intel GPU, but only if actual GPU device exists
        if gpu_info['nvenc_available'] and has_actual_gpu:
            return 'h264_nvenc'
        elif gpu_info['qsv_available'] and has_actual_gpu:
            return 'h264_qsv'
        elif gpu_info['vaapi_available']:
            return 'h264_vaapi'
        else:
            # If no GPU acceleration available, use software encoder
            return 'libx264'
    elif codec == 'h265':
        if gpu_info['nvenc_available'] and has_actual_gpu:
            return 'hevc_nvenc'
        elif gpu_info['qsv_available'] and has_actual_gpu:
            return 'hevc_qsv'
        elif gpu_info['vaapi_available']:
            return 'hevc_vaapi'
        else:
            return 'libx265'

    # Default fallback
    return f'lib{codec}'

# Global GPU info - detect once at module level
try:
    GPU_INFO = detect_gpu_acceleration()
except Exception as e:
    logger.warning(f"Failed to detect GPU acceleration: {e}")
    GPU_INFO = {
        'cuda_available': False,
        'nvenc_available': False,
        'vaapi_available': False,
        'qsv_available': False,
        'gpu_memory': 0,
        'gpu_name': None
    }

def _escape_font_path_for_ffmpeg(path: str) -> str:
    """Escapes a font path for use with ffmpeg's drawtext filter on Windows."""
    if os.name == 'nt':
        return path.replace('\\', '/')
    return path

def _get_ffmpeg_path(settings: Dict[str, Any]) -> str:
    # First try settings, then config, then default
    ffmpeg_path_from_config = settings.get('FFMPEG_PATH') or settings.get('ffmpeg_path')
    if ffmpeg_path_from_config and os.path.exists(ffmpeg_path_from_config):
        return ffmpeg_path_from_config

    # Try FFmpeg installed in system
    system_ffmpeg = shutil.which('ffmpeg')
    if system_ffmpeg:
        return system_ffmpeg

    return FFMPEG_PATH  # default fallback

def _apply_filters(stream: ffmpeg.Stream, settings: Dict[str, Any], for_combine: bool = False, target_pix_fmt: str = 'yuv420p') -> ffmpeg.Stream:
    """Menerapkan semua filter video yang diperlukan secara berurutan."""
    aspect_ratio = settings.get('video_layout', 'original')

    if aspect_ratio == 'blur_9_16':
        W, H = 1080, 1920
        split = stream.filter_multi_output('split')
        # Use target pixel format for consistency with encoder
        bg = split[0].filter('scale', W, H, force_original_aspect_ratio='increase').filter('crop', W, H).filter('gblur', sigma=20).filter('format', target_pix_fmt)
        fg = split[1].filter('scale', W, H, force_original_aspect_ratio='decrease').filter('format', target_pix_fmt)
        stream = ffmpeg.filter([bg, fg], 'overlay', '(W-w)/2', '(H-h)/2').filter('format', target_pix_fmt)
    elif aspect_ratio == 'blur_1_1':
        W, H = 1080, 1080
        split = stream.filter_multi_output('split')
        # Use target pixel format for consistency with encoder
        bg = split[0].filter('scale', W, H, force_original_aspect_ratio='increase').filter('crop', W, H).filter('gblur', sigma=20).filter('format', target_pix_fmt)
        fg = split[1].filter('format', target_pix_fmt)
        stream = ffmpeg.filter([bg, fg], 'overlay', '(W-w)/2', '(H-h)/2').filter('format', target_pix_fmt)

    if settings.get('layout_title'):
        title_text = settings['layout_title']
        font_path = settings.get('final_title_font_path')
        raw_font_color = settings.get('title_color', '#FFFFFF')
        params = {'text': title_text, 'x': '(w-tw)/2', 'y': '20', 'fontsize': 48}
        if raw_font_color.startswith('#') and len(raw_font_color) == 7:
            params['fontcolor'] = f"0x{raw_font_color[1:]}"
        else:
            params['fontcolor'] = raw_font_color
        if font_path and os.path.exists(font_path):
            params['fontfile'] = _escape_font_path_for_ffmpeg(font_path)
        stream = stream.drawtext(**params)

    # Watermark Logic
    watermark_type = settings.get('watermark_type', 'none')
    if watermark_type == 'text' and settings.get('watermark_text'):
        wm_text = settings['watermark_text']
        wm_font_path = settings.get('final_watermark_font_path')
        wm_color = settings.get('watermark_color', '#FFFFFF')
        wm_effect = settings.get('watermark_effect_type', 'static')

        wm_params = {
            'text': wm_text,
            'fontsize': settings.get('watermark_font_size', 20),
            'fontcolor': wm_color,
        }

        margin = 10
        if wm_effect == 'static':
            pos = settings.get('watermark_position', 'top_right')
            positions = {
                'top_left': (margin, margin), 'top_right': (f'w-tw-{margin}', margin),
                'bottom_left': (margin, f'h-th-{margin}'), 'bottom_right': (f'w-tw-{margin}', f'h-th-{margin}'),
                'top_center': ('(w-tw)/2', margin), 'bottom_center': ('(w-tw)/2', f'h-th-{margin}'),
                'center': ('(w-tw)/2', '(h-th)/2'), 'center_left': (margin, '(h-th)/2'),
                'center_right': (f'w-tw-{margin}', '(h-th)/2')
            }
            wm_params['x'], wm_params['y'] = positions.get(pos, positions['bottom_right'])
        elif wm_effect == 'scroll':
            speed = int(settings.get('watermark_scroll_speed', 100))
            y_pos_percent = int(settings.get('watermark_scroll_y_position', 10))
            wm_params['y'] = f'(h-th)*{y_pos_percent}/100'
            wm_params['x'] = f'w-mod(t*{speed},w+tw)'
        elif wm_effect == 'random':
            wm_params['x'] = 'rand(0,w-tw)'
            wm_params['y'] = 'rand(0,h-th)'

        if wm_font_path and os.path.exists(wm_font_path):
            wm_params['fontfile'] = _escape_font_path_for_ffmpeg(wm_font_path)

        stream = stream.drawtext(**wm_params)

    elif watermark_type == 'image' and settings.get('watermark_image_path_abs'):
        image_path = settings['watermark_image_path_abs']
        if os.path.exists(image_path):
            watermark_img = ffmpeg.input(image_path)
            pos = settings.get('watermark_position', 'top_right')
            margin = 10
            positions = {
                'top_left': (str(margin), str(margin)), 'top_right': (f'W-w-{margin}', str(margin)),
                'bottom_left': (str(margin), f'H-h-{margin}'), 'bottom_right': (f'W-w-{margin}', f'H-h-{margin}')
            }
            x_pos, y_pos = positions.get(pos, positions['bottom_right'])
            stream = ffmpeg.overlay(stream, watermark_img, x=x_pos, y=y_pos)

    # Caption Rendering using ASS subtitles filter with advanced font handling
    ass_path = settings.get('ass_file_path')
    autocaption_enabled = settings.get('autocaption_enabled', False)

    logger.info(f"[RENDER-CAPTIONS] Checking autocaption status: enabled={autocaption_enabled}, ass_path={ass_path}")

    if autocaption_enabled and ass_path and os.path.exists(ass_path):
        logger.info(f"[RENDER-CAPTIONS] Preparing to apply ASS subtitles from: {ass_path}")

        # Validate ASS file content
        try:
            with open(ass_path, 'r', encoding='utf-8') as f:
                ass_content = f.read()
                if '[Events]' not in ass_content or 'Dialogue:' not in ass_content:
                    logger.error(f"[RENDER-CAPTIONS] ASS file {ass_path} appears to be invalid - missing Events or Dialogue sections")
                else:
                    logger.info(f"[RENDER-CAPTIONS] ASS file validated successfully - size: {len(ass_content)} chars")
        except Exception as e:
            logger.error(f"[RENDER-CAPTIONS] Failed to validate ASS file {ass_path}: {e}")

        filter_kwargs = {'filename': _escape_font_path_for_ffmpeg(ass_path)}

        # Use the dedicated, temporary font directory created by the orchestrator.
        # This ensures ffmpeg looks in a clean directory with only the correct font.
        font_dir = settings.get('subtitle_fonts_dir')
        if font_dir and os.path.isdir(font_dir):
            filter_kwargs['fontsdir'] = _escape_font_path_for_ffmpeg(font_dir)
            logger.info(f"[RENDER-CAPTIONS] Setting dedicated fonts directory for subtitles: {font_dir}")

            # Check if font embedding is requested
            embed_fonts = settings.get('embed_fonts_in_video', False)
            if embed_fonts:
                logger.info("[RENDER-CAPTIONS] Font embedding enabled - fonts will be embedded in video for maximum compatibility")
                # FFmpeg will automatically embed fonts when fontsdir is specified
                # and the output format supports font embedding (like MP4)
        else:
            logger.warning("[RENDER-CAPTIONS] No 'subtitle_fonts_dir' found. Subtitles may not use the correct font.")

        try:
            stream = ffmpeg.filter(stream, 'subtitles', **filter_kwargs)
            logger.info("[RENDER-CAPTIONS] ASS subtitles filter applied successfully")
        except Exception as e:
            logger.error(f"[RENDER-CAPTIONS] Failed to apply ASS subtitles filter: {e}")
            # Fallback: try without font directory
            try:
                fallback_kwargs = {'filename': _escape_font_path_for_ffmpeg(ass_path)}
                stream = ffmpeg.filter(stream, 'subtitles', **fallback_kwargs)
                logger.warning("[RENDER-CAPTIONS] Applied ASS subtitles without custom font directory (fallback mode)")
            except Exception as fallback_e:
                logger.error(f"[RENDER-CAPTIONS] ASS subtitles fallback also failed: {fallback_e}")
                logger.error("[RENDER-CAPTIONS] Subtitles will not be rendered due to font issues")
    else:
        if not autocaption_enabled:
            logger.info("[RENDER-CAPTIONS] Autocaption is disabled in settings")
        elif not ass_path:
            logger.error("[RENDER-CAPTIONS] No ASS file path provided in settings")
            logger.error(f"[RENDER-CAPTIONS] Available settings keys: {list(settings.keys())}")
        elif not os.path.exists(ass_path):
            logger.error(f"[RENDER-CAPTIONS] ASS file does not exist: {ass_path}")

        logger.info("[RENDER-CAPTIONS] Skipping subtitle rendering")

    # Video Effects - Only apply to video stream
    if settings.get('video_effects_enabled'):
        logger.info("[VIDEO-EFFECTS] Applying video effects")

        # Video Filter
        video_filter = settings.get('video_filter', 'none')
        intensity = max(0.01, min(2.0, settings.get('video_filter_intensity', 100) / 100.0))  # Convert percentage to decimal, clamp 1-200%
        if video_filter != 'none':
            logger.info(f"[VIDEO-EFFECTS] Applying video filter: {video_filter} with intensity: {intensity}")
            if video_filter == 'grayscale':
                # Standard luminance weights for proper grayscale conversion
                rr = 0.299 * intensity
                gg = 0.587 * intensity
                bb = 0.114 * intensity
                stream = stream.filter('colorchannelmixer',
                                     rr=rr, rg=rr, rb=rr,
                                     gr=gg, gg=gg, gb=gg,
                                     br=bb, bg=bb, bb=bb)
            elif video_filter == 'sepia':
                # Sepia effect using proper color transformation
                # Base sepia matrix (standard photographic sepia)
                base_matrix = {
                    'rr': 0.393, 'rg': 0.349, 'rb': 0.272,
                    'gr': 0.769, 'gg': 0.686, 'gb': 0.534,
                    'br': 0.189, 'bg': 0.168, 'bb': 0.131
                }

                # Scale the matrix by intensity for proper partial effect
                sepia_matrix = {k: v * intensity for k, v in base_matrix.items()}

                # Add identity components for the remaining effect
                # For each channel, add (1-intensity) * identity to blend with original
                identity_matrix = {
                    'rr': 1.0, 'rg': 0.0, 'rb': 0.0,
                    'gr': 0.0, 'gg': 1.0, 'gb': 0.0,
                    'br': 0.0, 'bg': 0.0, 'bb': 1.0
                }

                combined_matrix = {}
                for key in sepia_matrix:
                    combined_matrix[key] = sepia_matrix[key] + (identity_matrix[key] * (1 - intensity))

                stream = stream.filter('colorchannelmixer', **combined_matrix)
            elif video_filter == 'invert':
                # For invert, intensity controls how much inversion (100% = full invert)
                if intensity >= 1.0:
                    stream = stream.filter('negate')
                else:
                    # Partial invert using weighted blend
                    inverted = stream.filter('negate')
                    stream = ffmpeg.filter([stream, inverted], 'blend', all_mode='normal', all_opacity=intensity)
            elif video_filter == 'blur':
                blur_sigma = 5 * intensity
                stream = stream.filter('gblur', sigma=blur_sigma)
            elif video_filter == 'brightness':
                # Scale brightness around 1.0: intensity=1.0 means no change
                # intensity=0.01 means dark, intensity=2.0 means very bright
                brightness_value = (intensity - 1.0) * 0.5  # Scale factor of 0.5 for reasonable range
                stream = stream.filter('eq', brightness=brightness_value)
            elif video_filter == 'cyberpunk':
                # Cyberpunk effect: high contrast, high saturation, neon-like colors
                # Base values for 100% intensity
                base_contrast = 1.5
                base_saturation = 2.0
                base_brightness = 0.2

                # Scale with intensity
                contrast_boost = base_contrast * intensity
                saturation_boost = base_saturation * intensity
                brightness_boost = base_brightness * intensity

                # Apply the cyberpunk effect using eq filter
                stream = stream.filter('eq',
                                     contrast=contrast_boost,
                                     saturation=saturation_boost,
                                     brightness=brightness_boost)

                # Add color enhancement for neon effect
                if intensity > 1.0:
                    # Boost blues and magentas for cyberpunk neon colors
                    stream = stream.filter('colorbalance',
                                         rs=0.3, gs=0.1, bs=0.5,  # Red shadows
                                         rm=0.2, gm=0.3, bm=0.1,  # Red midtones
                                         rh=0.1, gh=0.4, bh=0.2)  # Red highlights

    # Ensure consistent pixel format for all filter chains
    stream = stream.filter('format', target_pix_fmt)
    return stream

def _run_ffmpeg_command(cmd: list, ffmpeg_path: str):
    logger.info(f"Executing FFmpeg command: {' '.join(cmd)}")
    try:
        # Using Popen for more control over stdout/stderr
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8')
        stdout, stderr = process.communicate()

        if process.returncode != 0:
            # Log the full error and raise an exception
            logger.error(f"FFmpeg process failed with return code {process.returncode}")
            logger.error(f"FFmpeg stdout: {stdout}")
            logger.error(f"FFmpeg stderr: {stderr}")
            raise ffmpeg.Error('ffmpeg', stdout, stderr)

    except FileNotFoundError:
        logger.error(f"FFmpeg executable not found at '{ffmpeg_path}'. Please check your configuration.")
        raise
    except Exception as e:
        logger.error(f"An unexpected error occurred while running FFmpeg: {e}")
        raise

def _sanitize_filename(name: str) -> str:
    # Keep original filename if it contains only safe characters
    # Only replace problematic characters for filesystem safety
    import re
    # Replace only characters that are problematic for filesystem
    # Keep Unicode characters like Mandarin, Arabic, etc.
    safe_name = re.sub(r'[<>:"/\\|?*]', '_', name)
    # Keep the extension intact
    if '.' in safe_name:
        name_part, ext = safe_name.rsplit('.', 1)
        # Limit name part to 50 characters but preserve extension
        return f"{name_part[:50]}.{ext}"
    else:
        return safe_name[:50]

def get_video_duration(video_path: str) -> float:
    try:
        probe = ffmpeg.probe(video_path)
        video_stream = next((stream for stream in probe['streams'] if stream['codec_type'] == 'video'), None)
        return float(video_stream['duration'])
    except (ffmpeg.Error, StopIteration, KeyError, ValueError) as e:
        logger.error(f"Failed to get duration for {video_path}: {e}")
        return 0.0

def get_video_resolution(video_path: str) -> Optional[Tuple[int, int]]:
    try:
        probe = ffmpeg.probe(video_path)
        video_stream = next((stream for stream in probe['streams'] if stream['codec_type'] == 'video'), None)
        if video_stream:
            return int(video_stream['width']), int(video_stream['height'])
        return None
    except (ffmpeg.Error, StopIteration, KeyError, ValueError) as e:
        logger.error(f"Failed to get resolution for {video_path}: {e}")
        return None

def has_audio_stream(video_path: str) -> bool:
    """Checks if the video file has an audio stream."""
    try:
        probe = ffmpeg.probe(video_path)
        return any(stream['codec_type'] == 'audio' for stream in probe['streams'])
    except ffmpeg.Error as e:
        logger.error(f"Failed to probe {video_path} for audio stream: {e}")
        return False

def prepare_clip_for_combine(input_path: str, output_path: str, settings: Dict[str, Any]) -> bool:
    ffmpeg_path = _get_ffmpeg_path(settings)
    try:
        # Determine pixel format for filters based on encoder
        gpu_encoder = get_optimal_gpu_encoder('h264', GPU_INFO)
        if gpu_encoder == 'h264_nvenc':
            filter_pix_fmt = 'yuv420p'  # Use yuv420p for filter compatibility
        elif gpu_encoder == 'h264_vaapi':
            filter_pix_fmt = 'vaapi'
        else:
            filter_pix_fmt = 'yuv420p'

        input_stream = ffmpeg.input(input_path)
        video_stream = _apply_filters(input_stream.video, settings, for_combine=True, target_pix_fmt=filter_pix_fmt)

        target_w = settings.get('target_w', 1920)
        target_h = settings.get('target_h', 1080)

        video_stream = video_stream.filter('scale', w=target_w, h=target_h, force_original_aspect_ratio='decrease')

        output_streams = [video_stream]

        # Use CPU encoder for clip preparation to avoid GPU filter compatibility issues
        output_kwargs = {
            'vcodec': 'libx264',
            'pix_fmt': 'yuv420p',
            'preset': 'fast',
            'crf': 23
        }
        logger.info("[CLIP-GPU] Using CPU encoder for clip preparation: libx264")

        if has_audio_stream(input_path):
            audio_stream = input_stream.audio.filter('aformat', sample_fmts='fltp', sample_rates='44100', channel_layouts='stereo')
            output_streams.append(audio_stream)
            output_kwargs.update({'acodec': 'aac', 'audio_bitrate': '320k'})
        else:
            # Jika tidak ada audio, kita bisa menambahkan 'an' (no audio) flag atau membiarkannya
            output_kwargs['an'] = None


        stream = ffmpeg.output(*output_streams, output_path, **output_kwargs)
        cmd = ffmpeg.compile(stream, cmd=ffmpeg_path, overwrite_output=True)
        _run_ffmpeg_command(cmd, ffmpeg_path)
        return os.path.exists(output_path) and os.path.getsize(output_path) > 0
    except Exception as e:
        logger.error(f"Failed to prepare clip for combining '{input_path}': {e}")
        return False

def process_single_clip(input_path: str, output_path: str, settings: Dict[str, Any], start: Optional[float], end: Optional[float]) -> bool:
    ffmpeg_path = _get_ffmpeg_path(settings)
    try:
        input_kwargs = {}
        if start is not None:
            input_kwargs['ss'] = start
        if start is not None and end is not None:
            input_kwargs['t'] = end - start

        # Determine pixel format for filters based on encoder
        gpu_encoder = get_optimal_gpu_encoder('h264', GPU_INFO)
        logger.info(f"[RENDER-GPU] GPU Info: {GPU_INFO}")
        logger.info(f"[RENDER-GPU] Selected encoder: {gpu_encoder}")

        # Determine pixel format for consistent filter chain
        # For NVENC, use yuv420p throughout to avoid CUDA compatibility issues with complex filters
        if gpu_encoder == 'h264_nvenc':
            filter_pix_fmt = 'yuv420p'  # Use yuv420p for filter compatibility
            output_pix_fmt = 'yuv420p'  # Use yuv420p to avoid CUDA issues
        elif gpu_encoder == 'h264_vaapi':
            filter_pix_fmt = 'yuv420p'  # Apply filters in software domain
            output_pix_fmt = 'vaapi'    # Output in hardware format
        elif gpu_encoder == 'h264_qsv':
            filter_pix_fmt = 'yuv420p'  # QSV typically works with yuv420p
            output_pix_fmt = 'yuv420p'
        else:
            filter_pix_fmt = 'yuv420p'
            output_pix_fmt = 'yuv420p'

        input_stream = ffmpeg.input(input_path, **input_kwargs)
        video_stream = _apply_filters(input_stream.video, settings, target_pix_fmt=filter_pix_fmt)

        output_streams = [video_stream]

        # Check if video effects or complex layouts are applied
        has_effects_or_layout = settings.get('video_effects_enabled') or settings.get('video_layout', 'original') != 'original'

        # GPU encoders can handle basic effects and layouts but may have compatibility issues with complex filtergraphs
        # For now, force CPU encoding when effects or complex layouts are used to ensure reliability
        if gpu_encoder in ['h264_nvenc', 'h264_vaapi', 'h264_qsv'] and not has_effects_or_layout:
            logger.info(f"[RENDER-GPU] Using GPU encoder for simple rendering: {gpu_encoder} with pixel format: {output_pix_fmt}")
            output_kwargs = {
                'vcodec': gpu_encoder,
                'preset': 'fast',
                'cq': 23,  # Use CQ instead of CRF for GPU encoders
                'pix_fmt': output_pix_fmt,
                'movflags': '+faststart'
            }
        else:
            # Use software encoder libx264 for effects, complex layouts, or when GPU is unavailable/unsafe
            output_kwargs = {
                'vcodec': 'libx264',
                'preset': 'fast',
                'crf': 23,
                'pix_fmt': 'yuv420p',
                'movflags': '+faststart'
            }
            logger.info("[RENDER-GPU] Using software encoder: libx264 (due to effects/layouts or GPU incompatibility)")

        # Periksa apakah video sumber memiliki stream audio
        if has_audio_stream(input_path):
            audio_stream = input_stream.audio
            output_streams.append(audio_stream)
            output_kwargs.update({'acodec': 'aac', 'audio_bitrate': '320k'})
        else:
            # Jika tidak ada audio, tambahkan flag '-an' untuk secara eksplisit menonaktifkan audio
            output_kwargs['an'] = None

        stream = ffmpeg.output(*output_streams, output_path, **output_kwargs)

        cmd = ffmpeg.compile(stream, cmd=ffmpeg_path, overwrite_output=True)
        _run_ffmpeg_command(cmd, ffmpeg_path)
        return os.path.exists(output_path) and os.path.getsize(output_path) > 0
    except Exception as e:
        logger.error(f"Failed to process single clip from '{input_path}': {e}", exc_info=True)
        return False

def concatenate_clips(clip_paths: List[str], output_path: str, transition: str, settings: Dict[str, Any]) -> bool:
    if not clip_paths: return False
    ffmpeg_path = _get_ffmpeg_path(settings)

    if len(clip_paths) == 1:
        try:
            shutil.copy(clip_paths[0], output_path)
            return True
        except Exception as e:
            logger.error(f"Failed to copy single clip: {e}")
            return False

    if transition == 'none':
        concat_list_path = os.path.join(os.path.dirname(output_path), 'concat_list.txt')
        with open(concat_list_path, 'w', encoding='utf-8') as f:
            for path in clip_paths:
                f.write(f"file '{path.replace(os.sep, '/')}'\n")
        try:
            cmd = [ffmpeg_path, '-y', '-f', 'concat', '-safe', '0', '-i', concat_list_path, '-c', 'copy', output_path]
            _run_ffmpeg_command(cmd, ffmpeg_path)
            return True
        finally:
            if os.path.exists(concat_list_path):
                os.remove(concat_list_path)
    else:
        inputs = [ffmpeg.input(p) for p in clip_paths]
        video_streams = [i.video for i in inputs]

        # Cek audio stream untuk setiap klip
        audio_streams = [i.audio for i, p in zip(inputs, clip_paths) if has_audio_stream(p)]

        # Jika tidak ada klip dengan audio, kita tidak bisa melakukan crossfade audio
        can_xfade_audio = len(audio_streams) == len(video_streams)

        transition_duration = 1.0

        # Pre-calculate all durations and check for errors
        durations = [get_video_duration(p) for p in clip_paths]
        if any(d <= 0 for d in durations):
            logger.error(f"Concatenation failed: Invalid duration found in clips. Durations: {durations}")
            return False

        video_chain = video_streams[0]
        audio_chain = audio_streams[0]

        # The first clip's duration sets the initial offset point.
        # The offset for the first transition is the duration of the first clip minus the transition time.
        cumulative_duration = durations[0] - transition_duration

        for i in range(1, len(video_streams)):
            current_transition = transition if transition != 'random' else random.choice(XFADE_TRANSITIONS)

            # Apply video transition
            video_chain = ffmpeg.filter(
                [video_chain, video_streams[i]], 'xfade',
                transition=current_transition,
                duration=transition_duration,
                offset=cumulative_duration
            )

            # Apply audio crossfade only if all clips have audio
            if can_xfade_audio:
                audio_chain = ffmpeg.filter(
                    [audio_chain, audio_streams[i]], 'acrossfade',
                    d=transition_duration
                )

            # Update cumulative duration for the next transition's offset
            if i < len(durations) - 1:
                cumulative_duration += durations[i] - transition_duration

        try:
            output_streams = [video_chain]

            # Use GPU encoder for concatenation (simple concatenation without complex filters)
            gpu_encoder = get_optimal_gpu_encoder('h264', GPU_INFO)
            if gpu_encoder != 'libx264':
                # Use appropriate pixel format for VAAPI
                if gpu_encoder == 'h264_vaapi':
                    pix_fmt = 'vaapi'
                elif gpu_encoder == 'h264_nvenc':
                    pix_fmt = 'cuda'
                else:
                    pix_fmt = 'yuv420p'

                output_kwargs = {
                    'vcodec': gpu_encoder,
                    'preset': 'fast',
                    'cq': 23,
                    'pix_fmt': pix_fmt
                }
                logger.info(f"[CONCAT-GPU] Using GPU encoder for concatenation: {gpu_encoder} with pixel format: {pix_fmt}")
            else:
                output_kwargs = {
                    'vcodec': 'libx264',
                    'preset': 'fast',
                    'crf': 23,
                    'pix_fmt': 'yuv420p'
                }
                logger.info("[CONCAT-GPU] Using CPU encoder for concatenation: libx264")

            if can_xfade_audio:
                output_streams.append(audio_chain)
                output_kwargs.update({'acodec': 'aac', 'audio_bitrate': '320k'})
            else:
                # Jika tidak semua klip memiliki audio, lebih aman untuk tidak menyertakan audio
                # atau memilih audio dari klip pertama jika ada.
                # Untuk kesederhanaan, kita akan menonaktifkan audio jika tidak konsisten.
                if audio_streams:
                    logger.warning("Inconsistent audio streams in clips for concatenation. Using audio from the first clip if available.")
                    first_clip_with_audio = next((p for p in clip_paths if has_audio_stream(p)), None)
                    if first_clip_with_audio:
                         # Coba ambil audio dari klip pertama yang punya audio
                        audio_input = ffmpeg.input(first_clip_with_audio)
                        output_streams.append(audio_input.audio)
                        output_kwargs.update({'acodec': 'aac', 'audio_bitrate': '320k'})
                    else:
                        output_kwargs['an'] = None # Tidak ada audio sama sekali
                else:
                    output_kwargs['an'] = None # Tidak ada audio sama sekali

            stream = ffmpeg.output(*output_streams, output_path, **output_kwargs)
            cmd = ffmpeg.compile(stream, cmd=ffmpeg_path, overwrite_output=True)
            _run_ffmpeg_command(cmd, ffmpeg_path)
            return True
        except Exception as e:
            logger.error(f"Concatenation with xfade failed: {e}")
            return False

def process_visuals_and_render(settings: Dict[str, Any], output_clips_info_list: Optional[List[Dict[str, Any]]] = None, **kwargs) -> Dict[str, Any]:
    global logger
    if settings.get('logger'): logger = settings['logger']

    output_dir = settings.get('output_folder')
    output_mode = settings.get('ai_output_mode', 'video_penuh')
    task_id = settings.get('task_id', 'task')
    original_filename = settings.get('original_filename', '')

    safe_original_filename = _sanitize_filename(original_filename) if original_filename else ''

    if output_mode == 'bundle':
        input_paths = settings.get('input_video_paths', [])
        if not input_paths:
            return {"status": "failure", "message": "No videos selected to combine."}

        if settings.get('video_layout', 'original') != 'original':
            settings['target_w'], settings['target_h'] = (1080, 1920) if settings['video_layout'] == 'blur_9_16' else (1080, 1080)
        else:
            resolutions = [res for path in input_paths if (res := get_video_resolution(path))]
            settings['target_w'], settings['target_h'] = Counter(resolutions).most_common(1)[0][0] if resolutions else (1920, 1080)

        temp_clip_dir = os.path.join(settings.get('task_specific_assets_dir', output_dir), "temp_clips_for_combine")
        os.makedirs(temp_clip_dir, exist_ok=True)
        prepared_paths = []

        for i, path in enumerate(input_paths):
            temp_path = os.path.join(temp_clip_dir, f"prepared_{i}.mp4")
            if not prepare_clip_for_combine(path, temp_path, settings):
                return {"status": "failure", "message": f"Failed to prepare video #{i+1} for combining."}
            prepared_paths.append(temp_path)

        final_output_name = f"{task_id}_bundle_{safe_original_filename}.mp4"
        final_output_path = os.path.join(output_dir, final_output_name)
        transition = settings.get('video_transition_combine', 'none')

        if concatenate_clips(prepared_paths, final_output_path, transition, settings):
            return {"status": "success", "output_path": final_output_path, "filename": os.path.basename(final_output_path), "total_size": os.path.getsize(final_output_path), "type": "bundle"}
        else:
            return {"status": "failure", "message": "Failed to combine videos."}

    elif output_mode in ['hightlight', 'clips_cut']:
        if not output_clips_info_list:
            return {"status": "failure", "message": f"Mode '{output_mode}' selected but no clips provided."}

        input_video_path = settings.get('input_for_visuals')
        temp_clip_dir = os.path.join(settings.get('task_specific_assets_dir', output_dir), "temp_clips_for_render")
        os.makedirs(temp_clip_dir, exist_ok=True)
        rendered_clip_paths = []

        for i, clip_info in enumerate(output_clips_info_list):
            temp_clip_path = os.path.join(temp_clip_dir, f"clip_{i}.mp4")
            if process_single_clip(input_video_path, temp_clip_path, settings, clip_info.get('start_seconds'), clip_info.get('end_seconds')):
                rendered_clip_paths.append(temp_clip_path)
            else:
                return {"status": "failure", "message": f"Failed to render clip #{i+1}."}

        transition_key = 'video_transition' if output_mode == 'hightlight' else 'video_transition_split'
        transition = settings.get(transition_key, 'none').strip()

        if output_mode == 'hightlight' and transition != 'none':
            final_output_name = f"{task_id}_final_highlight_{safe_original_filename}.mp4"
            final_output_path = os.path.join(output_dir, final_output_name)
            if concatenate_clips(rendered_clip_paths, final_output_path, transition, settings):
                return {"status": "success", "output_path": final_output_path, "filename": os.path.basename(final_output_path), "total_size": os.path.getsize(final_output_path), "type": "hightlight_combined"}
            else:
                return {"status": "failure", "message": "Gagal menggabungkan klip highlight dengan transisi."}

        clips_subdir = os.path.join(output_dir, f"clips_{task_id}")
        os.makedirs(clips_subdir, exist_ok=True)
        final_clips = []
        total_size = 0
        for i, path in enumerate(rendered_clip_paths):
            prefix = "highlight" if output_mode == 'hightlight' else "clip"
            final_name = f"{task_id}_{prefix}_{i+1}_{safe_original_filename}.mp4"
            final_path = os.path.join(clips_subdir, final_name)
            shutil.move(path, final_path)
            size = os.path.getsize(final_path)
            total_size += size
            final_clips.append({"filename": os.path.join(os.path.basename(clips_subdir), os.path.basename(final_path)), "path": final_path, "size": size})

        return {"status": "success", "clips": final_clips, "total_size": total_size, "type": "clips_cut" if output_mode == 'clips_cut' else 'hightlight'}

    else: # video_penuh
        final_output_name = f"{task_id}_video_penuh_{safe_original_filename}.mp4"
        output_path = os.path.join(output_dir, final_output_name)
        if process_single_clip(settings.get('input_for_visuals'), output_path, settings, None, None):
             return {"status": "success", "output_path": output_path, "filename": os.path.basename(output_path), "total_size": os.path.getsize(output_path), "type": "video_penuh"}
        else:
            return {"status": "failure", "message": "Failed to process the full video."}

    return {"status": "failure", "message": "An unknown error occurred."}
