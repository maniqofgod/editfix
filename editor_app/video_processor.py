# editor_app/video_processor.py
import ffmpeg
import os
import uuid
import subprocess
import shutil
import math
from typing import List, Dict, Any, Optional, Tuple
import logging
import torch

# Tentukan path lengkap ke ffmpeg.exe
# Gunakan path absolut untuk memastikan ffmpeg.exe selalu ditemukan
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FFMPEG_PATH = os.path.join(project_root, "ffmpeg.exe")
FFPROBE_PATH = os.path.join(project_root, "ffprobe.exe")

# Verifikasi keberadaan file
if not os.path.exists(FFMPEG_PATH):
    # Coba cari di direktori kerja saat ini
    current_dir_ffmpeg = os.path.join(os.getcwd(), "ffmpeg.exe")
    if os.path.exists(current_dir_ffmpeg):
        FFMPEG_PATH = current_dir_ffmpeg
    else:
        FFMPEG_PATH = "ffmpeg"  # Fallback ke nama program saja jika file tidak ditemukan

if not os.path.exists(FFPROBE_PATH):
    # Coba cari di direktori kerja saat ini
    current_dir_ffprobe = os.path.join(os.getcwd(), "ffprobe.exe")
    if os.path.exists(current_dir_ffprobe):
        FFPROBE_PATH = current_dir_ffprobe
    else:
        FFPROBE_PATH = "ffprobe"  # Fallback ke nama program saja jika file tidak ditemukan

# GPU Detection and Configuration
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
        # Check PyTorch CUDA availability - primary check for Whisper
        cuda_available = torch.cuda.is_available()
        logging.info(f"[GPU-DETECT] PyTorch CUDA available: {cuda_available}")

        if cuda_available:
            gpu_info['cuda_available'] = True
            try:
                gpu_info['gpu_memory'] = torch.cuda.get_device_properties(0).total_memory / (1024**3)  # GB
                gpu_info['gpu_name'] = torch.cuda.get_device_name(0)
                logging.info(f"[GPU-DETECT] CUDA GPU detected: {gpu_info['gpu_name']} ({gpu_info['gpu_memory']:.1f}GB)")
            except Exception as e:
                logging.warning(f"[GPU-DETECT] Could not get CUDA device properties: {e}")
                # Still mark CUDA as available even if properties fail
                gpu_info['gpu_memory'] = 0
                gpu_info['gpu_name'] = 'Unknown CUDA GPU'

        # Test ffmpeg hardware acceleration support
        test_cmd = [FFMPEG_PATH, '-hide_banner', '-hwaccels']
        result = subprocess.run(test_cmd, capture_output=True, text=True, timeout=10)

        if result.returncode == 0:
            hwaccels = result.stdout.lower()
            if 'cuda' in hwaccels:
                logging.info("[GPU-DETECT] FFmpeg CUDA hwaccel available")
                # Don't override PyTorch CUDA detection
                if not gpu_info['cuda_available']:
                    gpu_info['cuda_available'] = True
                    logging.info("[GPU-DETECT] CUDA enabled via FFmpeg hwaccel")
            if 'vaapi' in hwaccels:
                gpu_info['vaapi_available'] = True
                logging.info("[GPU-DETECT] VAAPI hwaccel available")
            if 'qsv' in hwaccels or 'intel' in hwaccels:
                gpu_info['qsv_available'] = True
                logging.info("[GPU-DETECT] Intel QSV hwaccel available")

        # Additional NVENC detection by checking for NVENC encoders directly
        if cuda_available:  # Only check NVENC if CUDA is available
            try:
                # Try multiple approaches to detect NVENC
                # First try encoder list method (more reliable)
                encoder_cmd = [FFMPEG_PATH, '-encoders', '-hide_banner']
                encoder_result = subprocess.run(encoder_cmd, capture_output=True, text=True, timeout=5)
                if encoder_result.returncode == 0 and 'h264_nvenc' in encoder_result.stdout:
                    gpu_info['nvenc_available'] = True
                    logging.info("[GPU-DETECT] NVENC encoder detected via encoder list")
                else:
                    # Try direct test with simpler command
                    try:
                        nvenc_test_cmd = [FFMPEG_PATH, '-f', 'lavfi', '-i', 'nullsrc', '-c:v', 'h264_nvenc', '-frames:v', '1', '-f', 'null', 'NUL', '-hide_banner', '-loglevel', 'error']
                        nvenc_result = subprocess.run(nvenc_test_cmd, capture_output=True, text=True, timeout=10)
                        if nvenc_result.returncode == 0:
                            gpu_info['nvenc_available'] = True
                            logging.info("[GPU-DETECT] NVENC encoder detected and working via direct test")
                        else:
                            logging.debug(f"[GPU-DETECT] NVENC direct test failed: {nvenc_result.stderr}")
                    except Exception as e:
                        logging.debug(f"[GPU-DETECT] NVENC direct test exception: {e}")
            except Exception as e:
                logging.debug(f"[GPU-DETECT] NVENC test failed: {e}")
        else:
            logging.info("[GPU-DETECT] Skipping NVENC detection as CUDA not available")

        # Force NVENC to be available if CUDA is detected (fallback)
        if gpu_info['cuda_available'] and not gpu_info['nvenc_available']:
            gpu_info['nvenc_available'] = True
            logging.info("[GPU-DETECT] NVENC forced to available due to CUDA detection")

        # If both CUDA/NVENC and Intel QSV are available, prefer NVIDIA
        if gpu_info['nvenc_available'] and gpu_info['qsv_available']:
            gpu_info['qsv_available'] = False
            logging.info("[GPU-DETECT] Disabled Intel QSV due to NVIDIA GPU availability")

    except Exception as e:
        logging.warning(f"GPU detection failed: {e}")

    # Log final GPU info
    logging.info(f"[GPU-DETECT] Final GPU info: CUDA={gpu_info['cuda_available']}, NVENC={gpu_info['nvenc_available']}, VAAPI={gpu_info['vaapi_available']}, QSV={gpu_info['qsv_available']}")

    # Log GPU priority selection
    if gpu_info['nvenc_available']:
        logging.info("[GPU-DETECT] NVIDIA GPU (NVENC) will be prioritized for encoding")
    elif gpu_info['qsv_available']:
        logging.info("[GPU-DETECT] Intel GPU (QSV) will be used for encoding")
    elif gpu_info['vaapi_available']:
        logging.info("[GPU-DETECT] VAAPI will be used for encoding")
    else:
        logging.info("[GPU-DETECT] CPU encoding will be used (no GPU acceleration)")

    return gpu_info

def get_optimal_gpu_encoder(codec='h264', gpu_info=None):
    """Get optimal GPU encoder based on available hardware"""
    if gpu_info is None:
        gpu_info = detect_gpu_acceleration()

    # Only return GPU encoders if CUDA is actually available and there's GPU memory
    has_actual_gpu = gpu_info.get('cuda_available', False) and gpu_info.get('gpu_memory', 0) > 0

    if codec == 'h264':
        # NVIDIA GPU has higher priority than Intel GPU, but only if actual GPU device exists
        if has_actual_gpu and gpu_info.get('nvenc_available', False):
            return 'h264_nvenc'
        elif has_actual_gpu and gpu_info.get('qsv_available', False):
            return 'h264_qsv'
        elif has_actual_gpu and gpu_info.get('vaapi_available', False):
            return 'h264_vaapi'
        else:
            # If no GPU acceleration available, use software encoder
            return 'libx264'
    elif codec == 'h265':
        if has_actual_gpu and gpu_info.get('nvenc_available', False):
            return 'hevc_nvenc'
        elif has_actual_gpu and gpu_info.get('qsv_available', False):
            return 'hevc_qsv'
        elif gpu_info.get('vaapi_available', False):
            return 'hevc_vaapi'
        else:
            return 'libx265'

    return f'lib{codec}'  # Fallback to software encoding

# Global GPU info
GPU_INFO = detect_gpu_acceleration()

def optimize_gpu_settings():
    """Optimize GPU settings for better performance"""
    if GPU_INFO['cuda_available']:
        try:
            # Set GPU memory fraction if needed
            if GPU_INFO['gpu_memory'] < 4:  # Less than 4GB GPU memory
                print(f"[GPU-OPT] Low GPU memory detected ({GPU_INFO['gpu_memory']:.1f}GB), optimizing settings")
                # Could add memory optimization settings here
            else:
                print(f"[GPU-OPT] Good GPU memory available ({GPU_INFO['gpu_memory']:.1f}GB)")

            print(f"[GPU-OPT] GPU detected: {GPU_INFO['gpu_name']}")
            print(f"[GPU-OPT] CUDA available: {GPU_INFO['cuda_available']}")
            print(f"[GPU-OPT] NVENC available: {GPU_INFO['nvenc_available']}")

        except Exception as e:
            print(f"[GPU-OPT] Failed to optimize GPU settings: {e}")

# Initialize GPU optimization
optimize_gpu_settings()

def benchmark_gpu_performance(sample_video_path=None, logger=None):
    """Benchmark GPU vs CPU performance for video processing"""
    if logger is None:
        logger = logging.getLogger("gpu_benchmark")

    if not GPU_INFO['cuda_available'] and not GPU_INFO['nvenc_available']:
        logger.info("[BENCHMARK] No GPU acceleration available for benchmarking")
        return None
    
    if not sample_video_path or not os.path.exists(sample_video_path):
        logger.warning("[BENCHMARK] Sample video not found, skipping benchmark")
        return None

    try:
        import time

        logger.info("[BENCHMARK] Starting GPU vs CPU performance benchmark")

        # Test GPU encoding
        gpu_start = time.time()
        gpu_encoder = get_optimal_gpu_encoder('h264', GPU_INFO)

        # Simple GPU test
        input_node = ffmpeg.input(sample_video_path, t=5)  # 5 second clip
        if gpu_encoder != 'libx264':
            output_node = input_node.output(
                os.path.join(os.path.dirname(sample_video_path), 'gpu_test.mp4'),
                vcodec=gpu_encoder, preset='fast', cq=25, acodec='aac'
            )
        else:
            output_node = input_node.output(
                os.path.join(os.path.dirname(sample_video_path), 'gpu_test.mp4'),
                vcodec='libx264', preset='fast', crf=25, acodec='aac'
            )

        output_node.global_args('-y', '-hide_banner').run(cmd=FFMPEG_PATH, capture_stdout=True, capture_stderr=True)
        gpu_time = time.time() - gpu_start

        # Test CPU encoding
        cpu_start = time.time()
        input_node = ffmpeg.input(sample_video_path, t=5)
        output_node = input_node.output(
            os.path.join(os.path.dirname(sample_video_path), 'cpu_test.mp4'),
            vcodec='libx264', preset='fast', crf=25, acodec='aac'
        )
        output_node.global_args('-y', '-hide_banner').run(cmd=FFMPEG_PATH, capture_stdout=True, capture_stderr=True)
        cpu_time = time.time() - cpu_start

        speedup = cpu_time / gpu_time if gpu_time > 0 else 1.0

        logger.info(f"[BENCHMARK] GPU encoding time: {gpu_time:.2f}s")
        logger.info(f"[BENCHMARK] CPU encoding time: {cpu_time:.2f}s")
        logger.info(f"[BENCHMARK] Performance speedup: {speedup:.1f}x")
        # Cleanup test files
        for test_file in ['gpu_test.mp4', 'cpu_test.mp4']:
            test_path = os.path.join(os.path.dirname(sample_video_path), test_file)
            if os.path.exists(test_path):
                os.remove(test_path)

        return {
            'gpu_time': gpu_time,
            'cpu_time': cpu_time,
            'speedup': speedup,
            'gpu_encoder': gpu_encoder
        }

    except Exception as e:
        logger.error(f"[BENCHMARK] Benchmark failed: {e}")
        return None

# Hapus import process_visuals_and_render function karena sudah diimpor langsung di task_orchestrator.py
# Ini menghindari duplikasi impor yang tidak perlu

def get_video_duration(video_path: str) -> float:
    # Fungsi ini sekarang membuat logger-nya sendiri karena merupakan utilitas mandiri.
    logger = logging.getLogger("video_duration_checker")
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter('%(asctime)s - DURATION - %(levelname)s - %(message)s')
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)

    if not os.path.exists(video_path):
        logger.error(f"File '{os.path.basename(video_path)}' not found (get_duration).")
        return 0.0
    try:
        probe = ffmpeg.probe(video_path)
        duration_str = probe.get('format', {}).get('duration')
        if duration_str: 
            return float(duration_str)
        for stream in probe.get('streams', []):
            if stream.get('codec_type') == 'video' and 'duration' in stream:
                return float(stream['duration'])
        logger.warning(f"Could not find duration info for '{os.path.basename(video_path)}' from format or video stream.")
        return 0.0
    except ffmpeg.Error as e:
        logger.error(f"FFprobe error during get_duration for '{os.path.basename(video_path)}': {e.stderr.decode('utf8', 'ignore') if e.stderr else str(e)}")
        return 0.0
    except Exception as e_gen:
        logger.error(f"General error during get_duration for '{os.path.basename(video_path)}': {e_gen}", exc_info=True)
        return 0.0

def _parse_time_to_seconds(time_str: Optional[str], logger) -> Optional[float]:
    
    if not time_str or not isinstance(time_str, str) or not time_str.strip():
        logger.debug(f"[TIME-PARSE] Empty or invalid time string: '{time_str}'")
        return None
        
    try:
        time_str = time_str.strip()
        logger.info(f"[TIME-PARSE] Parsing time string: '{time_str}'")
        
        if ':' in time_str:
            parts = [float(p) for p in time_str.split(':')]
            if len(parts) == 3:
                result = parts[0] * 3600 + parts[1] * 60 + parts[2]
                logger.info(f"[TIME-PARSE] Parsed HH:MM:SS format: {parts[0]}h {parts[1]}m {parts[2]}s = {result}s")
                return result
            if len(parts) == 2:
                result = parts[0] * 60 + parts[1]
                logger.info(f"[TIME-PARSE] Parsed MM:SS format: {parts[0]}m {parts[1]}s = {result}s")
                return result
                
        # Handle simple number format (seconds)
        result = float(time_str)
        logger.info(f"[TIME-PARSE] Parsed seconds format: {result}s")
        return result
        
    except (ValueError, TypeError) as e:
        logger.warning(f"[TIME-PARSE] Invalid time format '{time_str}'. Error: {str(e)}. Ignoring.")
        return None

def trim_video(input_path: str, settings: Dict[str, Any], logger) -> str:
    # Detailed input validation and logging
    logger.info(f"[VP-TRIM-DEBUG] Starting video trim function with input: '{input_path}'")
    logger.info(f"[VP-TRIM-DEBUG] Input file exists: {os.path.exists(input_path)}")
    
    if os.path.exists(input_path):
        try:
            file_size = os.path.getsize(input_path)
            logger.info(f"[VP-TRIM-DEBUG] Input file size: {file_size} bytes ({file_size/1024/1024:.2f} MB)")
        except Exception as e:
            logger.warning(f"[VP-TRIM-DEBUG] Could not get file size: {str(e)}")
    
    # Log all trim-related settings
    trim_settings = {k: v for k, v in settings.items() if 'trim' in k}
    logger.info(f"[VP-TRIM-DEBUG] All trim settings: {trim_settings}")
    
    # Parse time values
    start_sec = _parse_time_to_seconds(settings.get('video_trim_start'), logger)
    end_sec = _parse_time_to_seconds(settings.get('video_trim_end'), logger)
    
    # Enhanced logging for debugging
    logger.info(f"[VP-TRIM-DEBUG] Trim request with start={settings.get('video_trim_start')} ({start_sec}s), end={settings.get('video_trim_end')} ({end_sec}s)")
    
    if start_sec is None and end_sec is None:
        logger.info("[VP-TRIM-DEBUG] No trim times provided, returning original video")
        return input_path
    
    # Verify output directory
    output_dir = settings.get('task_specific_assets_dir')
    if not output_dir:
        logger.error("[VP-TRIM-DEBUG] `task_specific_assets_dir` not provided.")
        return input_path
    
    logger.info(f"[VP-TRIM-DEBUG] Output directory: '{output_dir}'")
    logger.info(f"[VP-TRIM-DEBUG] Output directory exists: {os.path.exists(output_dir)}")
    
    # Create output directory if it doesn't exist
    if not os.path.exists(output_dir):
        try:
            os.makedirs(output_dir, exist_ok=True)
            logger.info(f"[VP-TRIM-DEBUG] Created output directory: '{output_dir}'")
        except Exception as e:
            logger.error(f"[VP-TRIM-DEBUG] Failed to create output directory: {str(e)}")
            return input_path
    
    # Build ffmpeg options
    ffmpeg_opts = {}
    if start_sec is not None: ffmpeg_opts['ss'] = start_sec
    duration = None
    if end_sec is not None:
        effective_start = start_sec or 0.0
        if end_sec > effective_start:
            duration = end_sec - effective_start
            logger.info(f"[VP-TRIM-DEBUG] Calculated duration: {duration}s")
        else:
            logger.warning(f"[VP-TRIM-DEBUG] Invalid duration: end ({end_sec}) <= start ({effective_start})")
    if duration is not None: ffmpeg_opts['t'] = duration

    # GPU optimization for input
    if GPU_INFO['cuda_available'] or GPU_INFO['nvenc_available']:
        ffmpeg_opts['hwaccel'] = 'cuda' if GPU_INFO['cuda_available'] else 'auto'
        logger.info(f"[VP-TRIM-GPU] Using hardware acceleration: {ffmpeg_opts['hwaccel']}")

    if not ffmpeg_opts:
        logger.warning("[VP-TRIM-DEBUG] No valid ffmpeg options generated, returning original video")
        return input_path
    
    # Get video information before trimming
    try:
        probe = ffmpeg.probe(input_path)
        video_duration = float(probe.get('format', {}).get('duration', 0))
        logger.info(f"[VP-TRIM-DEBUG] Original video duration: {video_duration}s")
        
        # Check if trim times are within video duration
        if start_sec is not None and start_sec > video_duration:
            logger.warning(f"[VP-TRIM-DEBUG] Start time ({start_sec}s) exceeds video duration ({video_duration}s)")
        if end_sec is not None and end_sec > video_duration:
            logger.warning(f"[VP-TRIM-DEBUG] End time ({end_sec}s) exceeds video duration ({video_duration}s)")
    except Exception as e:
        logger.warning(f"[VP-TRIM-DEBUG] Failed to probe video info: {str(e)}")
        
    # Generate output filename and path
    output_filename = f"trimmed_{settings.get('task_id', 'task')}_{uuid.uuid4().hex[:8]}.mp4"
    output_path = os.path.join(output_dir, output_filename)
    logger.info(f"[VP-TRIM-DEBUG] Trimming '{os.path.basename(input_path)}' to '{output_filename}' with opts: {ffmpeg_opts}")
    
    # First attempt: stream copy (fast)
    try:
        # Build the ffmpeg command for logging
        input_node = ffmpeg.input(input_path, **ffmpeg_opts)
        output_node = input_node.output(output_path, vcodec='copy', acodec='copy', format='mp4', movflags='+faststart')
        global_node = output_node.global_args('-hide_banner', '-loglevel', 'error', '-y')
        
        # Log the ffmpeg command
        cmd = ffmpeg.compile(global_node)
        logger.info(f"[VP-TRIM-DEBUG] Stream copy ffmpeg command: {' '.join(cmd)}")
        
        # Run the command
        # Gunakan path absolut untuk ffmpeg
        logger.info(f"[VP-TRIM-DEBUG] Using FFmpeg path: {FFMPEG_PATH}")
        logger.info(f"[VP-TRIM-DEBUG] FFmpeg exists: {os.path.exists(FFMPEG_PATH)}")
        global_node.run(cmd=FFMPEG_PATH, capture_stdout=True, capture_stderr=True)
        
        # Verify the output file was created
        if os.path.exists(output_path):
            file_size = os.path.getsize(output_path)
            logger.info(f"[VP-TRIM-DEBUG] Trim with stream copy succeeded. Output file size: {file_size} bytes ({file_size/1024/1024:.2f} MB)")
            
            # Verify the output file duration
            try:
                probe = ffmpeg.probe(output_path)
                trimmed_duration = float(probe.get('format', {}).get('duration', 0))
                logger.info(f"[VP-TRIM-DEBUG] Trimmed video duration: {trimmed_duration}s (expected: {duration if duration is not None else 'N/A'}s)")
                
                # Check if the trimmed duration is close to the expected duration
                if duration is not None and abs(trimmed_duration - duration) > 1.0:
                    logger.warning(f"[VP-TRIM-DEBUG] Trimmed duration ({trimmed_duration}s) differs from expected ({duration}s)")
            except Exception as e:
                logger.warning(f"[VP-TRIM-DEBUG] Failed to probe trimmed video info: {str(e)}")
            
            return output_path
        else:
            logger.warning(f"[VP-TRIM-DEBUG] Output file not found after stream copy: '{output_path}'")
            
        return input_path
    except ffmpeg.Error as e_copy:
        stderr = e_copy.stderr.decode('utf8','ignore') if e_copy.stderr else "No error message"
        logger.warning(f"[VP-TRIM-DEBUG] Stream copy trim failed, trying with re-encoding. Error: {stderr}")
        
        # Second attempt: re-encode (slower but more compatible)
        try:
            # Build the ffmpeg command for logging
            input_node = ffmpeg.input(input_path, **ffmpeg_opts)

            # Use GPU encoder if available for better performance
            gpu_encoder = get_optimal_gpu_encoder('h264', GPU_INFO)
            encoder_params = {}

            if gpu_encoder != 'libx264':
                encoder_params = {
                    'vcodec': gpu_encoder,
                    'preset': 'fast',
                    'cq': 23,  # Use CQ instead of CRF for NVENC
                    'acodec': 'aac',
                    'strict': '-2',
                    'movflags': '+faststart'
                }
                logger.info(f"[VP-TRIM-GPU] Using GPU encoder: {gpu_encoder}")
            else:
                encoder_params = {
                    'vcodec': 'libx264',
                    'preset': 'fast',
                    'crf': 23,
                    'acodec': 'aac',
                    'strict': '-2',
                    'movflags': '+faststart'
                }
                logger.info("[VP-TRIM-GPU] Using CPU encoder: libx264")

            output_node = input_node.output(output_path, **encoder_params)
            global_node = output_node.global_args('-hide_banner', '-loglevel', 'error', '-y')
            
            # Log the ffmpeg command
            cmd = ffmpeg.compile(global_node)
            logger.info(f"[VP-TRIM-DEBUG] Re-encode ffmpeg command: {' '.join(cmd)}")
            
            # Run the command
            # Gunakan path absolut untuk ffmpeg
            logger.info(f"[VP-TRIM-DEBUG] Using FFmpeg path for re-encode: {FFMPEG_PATH}")
            global_node.run(cmd=FFMPEG_PATH, capture_stdout=True, capture_stderr=True)
            
            # Verify the output file was created
            if os.path.exists(output_path):
                file_size = os.path.getsize(output_path)
                logger.info(f"[VP-TRIM-DEBUG] Trim with re-encoding succeeded. Output file size: {file_size} bytes ({file_size/1024/1024:.2f} MB)")
                
                # Verify the output file duration
                try:
                    probe = ffmpeg.probe(output_path)
                    trimmed_duration = float(probe.get('format', {}).get('duration', 0))
                    logger.info(f"[VP-TRIM-DEBUG] Trimmed video duration: {trimmed_duration}s (expected: {duration if duration is not None else 'N/A'}s)")
                except Exception as e:
                    logger.warning(f"[VP-TRIM-DEBUG] Failed to probe trimmed video info: {str(e)}")
            else:
                logger.warning(f"[VP-TRIM-DEBUG] Output file not found after re-encoding: '{output_path}'")
                
            return output_path
        except ffmpeg.Error as e_recode:
            stderr = e_recode.stderr.decode('utf8','ignore') if e_recode.stderr else "No error message"
            logger.error(f"[VP-TRIM-DEBUG] Total trim failure (re-encode): {stderr}")
            return input_path
    except Exception as e:
        logger.error(f"[VP-TRIM-DEBUG] Unexpected error in trim_video: {str(e)}", exc_info=True)
        return input_path

# Hapus import duplikat yang tidak diperlukan

def process_regular_audio_trimming(input_video_path: str, settings: Dict[str, Any], logger) -> str:
    """
    Process regular audio by trimming it to start from a specific point.
    This function takes the audio from the specified start time until the end,
    and combines it with the full video.
    
    Args:
        input_video_path: Path to the input video file
        settings: Dictionary containing processing settings
        logger: Logger instance
        
    Returns:
        Path to the processed video file with trimmed audio
    """
    # Check for audio trimming settings
    audio_trim_start_raw = settings.get('audio_trim_start')
    audio_trim_end_raw = settings.get('audio_trim_end')
    
    # Log the raw values from settings for debugging
    logger.info(f"[VP-AUDIO-DEBUG] Raw audio trim values from settings: start='{audio_trim_start_raw}', end='{audio_trim_end_raw}'")
    
    # Parse time values using the existing function
    audio_trim_start = _parse_time_to_seconds(audio_trim_start_raw, logger)
    audio_trim_end = _parse_time_to_seconds(audio_trim_end_raw, logger)
    
    # Log the parsed values for debugging
    logger.info(f"[VP-AUDIO-DEBUG] Parsed audio trim values: start={audio_trim_start}, end={audio_trim_end}")
    
    # Determine the audio mode
    audio_mode = settings.get('audio_mode', 'original')
    logger.info(f"[VP-AUDIO-DEBUG] Audio mode: {audio_mode}")
    
    # Create output paths
    output_dir = settings.get('task_specific_assets_dir')
    if not output_dir:
        logger.error("[VP-AUDIO] `task_specific_assets_dir` not provided for audio trimming.")
        return input_video_path
        
    # Generate output filename
    output_filename = f"audio_trimmed_{settings.get('task_id', 'task')}_{uuid.uuid4().hex[:8]}.mp4"
    output_path = os.path.join(output_dir, output_filename)
    
    try:
        # SPECIAL HANDLING FOR REPLACE MODE
        if audio_mode == 'replace':
            # Check if BGM path exists
            bgm_path = settings.get('bgm_path')
            if not bgm_path or not os.path.exists(bgm_path):
                logger.error(f"[VP-AUDIO] BGM path is missing or invalid in replace mode: {bgm_path}")
                logger.info("[VP-AUDIO] Falling back to original audio mode")
                audio_mode = 'original'
            else:
                logger.info(f"[VP-AUDIO] Using BGM file for replacement: {os.path.basename(bgm_path)}")
                
                # Create a direct replacement command that completely replaces the audio
                replace_cmd = [
                    FFMPEG_PATH, '-y', '-hide_banner', '-loglevel', 'error',
                    '-i', input_video_path,  # Input 0: Original video
                    '-i', bgm_path,  # Input 1: BGM audio
                ]
                
                # Add trim parameters for BGM if needed
                if audio_trim_start is not None:
                    replace_cmd.extend(['-ss', str(audio_trim_start), '-i', bgm_path])
                    # Update the input index for BGM
                    bgm_input_idx = 2
                else:
                    bgm_input_idx = 1
                
                # Add duration parameter if both start and end are specified
                if audio_trim_start is not None and audio_trim_end is not None:
                    duration = audio_trim_end - audio_trim_start
                    if duration > 0:
                        replace_cmd.extend(['-t', str(duration)])
                
                # Get volume setting
                audio_volume = float(settings.get('bgm_volume_mix_percent', 100.0)) / 100.0
                
                # Complete the command with mapping and encoding options
                replace_cmd.extend([
                    '-map', '0:v',  # Take video from input 0
                    '-map', f'{bgm_input_idx}:a',  # Take audio from BGM input
                    '-c:v', 'copy',  # Copy video without re-encoding
                    '-c:a', 'aac',  # Encode audio to AAC
                    '-af', f'volume={audio_volume}',  # Apply volume adjustment
                    '-shortest',  # End when shortest input ends
                    '-avoid_negative_ts', 'make_zero',
                    output_path
                ])
                
                # Log the command
                logger.info(f"[VP-AUDIO-DEBUG] Audio replacement command: {' '.join(replace_cmd)}")
                
                # Run the command
                result = subprocess.run(replace_cmd, capture_output=True, text=True)
                
                # Check if replacement was successful
                if result.returncode != 0:
                    logger.error(f"[VP-AUDIO] Failed to replace audio: {result.stderr}")
                    return input_video_path
                
                # Verify the output file was created
                if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
                    logger.error(f"[VP-AUDIO] Output file is empty or missing: {output_path}")
                    return input_video_path
                
                # Get detailed information about the final output file
                output_size = os.path.getsize(output_path)
                logger.info(f"[VP-AUDIO] Successfully replaced audio: {output_size/1024/1024:.2f} MB")
                
                return output_path
        
        # HANDLING FOR ORIGINAL AUDIO MODE (TRIMMING)
        # If no trimming is needed in original mode, return the original path
        if audio_mode == 'original' and audio_trim_start is None and audio_trim_end is None:
            logger.info("[VP-AUDIO-DEBUG] No audio trimming needed in original mode, returning original path")
            return input_video_path
        
        # Validate trim values
        if audio_trim_start is not None and audio_trim_start < 0:
            logger.warning(f"[VP-AUDIO-DEBUG] Invalid negative start time: {audio_trim_start}, setting to 0")
            audio_trim_start = 0
            
        # Get video duration for validation
        video_duration = 0
        try:
            probe = ffmpeg.probe(input_video_path)
            video_duration = float(probe.get('format', {}).get('duration', 0))
            logger.info(f"[VP-AUDIO-DEBUG] Video duration for validation: {video_duration:.2f}s")
        except Exception as e:
            logger.warning(f"[VP-AUDIO-DEBUG] Could not get video duration for validation: {str(e)}")
        
        # Check if trim times are within video duration
        if video_duration > 0:
            if audio_trim_start is not None and audio_trim_start >= video_duration:
                logger.warning(f"[VP-AUDIO-DEBUG] Start time {audio_trim_start:.2f}s exceeds video duration {video_duration:.2f}s, returning original path")
                return input_video_path
                
            if audio_trim_end is not None:
                if audio_trim_end > video_duration:
                    logger.warning(f"[VP-AUDIO-DEBUG] End time {audio_trim_end:.2f}s exceeds video duration {video_duration:.2f}s, capping to video duration")
                    audio_trim_end = video_duration
                    
                # Ensure end time is greater than start time
                if audio_trim_start is not None and audio_trim_end <= audio_trim_start:
                    logger.warning(f"[VP-AUDIO-DEBUG] End time {audio_trim_end:.2f}s is not greater than start time {audio_trim_start:.2f}s, returning original path")
                    return input_video_path
        
        logger.info(f"[VP-AUDIO] Audio trimming requested: start={audio_trim_start}, end={audio_trim_end}")
        
        # Extract the audio from the specified start time
        temp_trimmed_audio_path = os.path.join(output_dir, f"temp_trimmed_audio_{uuid.uuid4().hex[:8]}.wav")
        logger.info(f"[VP-AUDIO] Extracting trimmed audio from {os.path.basename(input_video_path)} to: {temp_trimmed_audio_path}")
        
        # Build command for audio extraction
        extract_cmd = [FFMPEG_PATH, '-y', '-hide_banner', '-loglevel', 'error']
        
        # Add start time if specified
        if audio_trim_start is not None:
            extract_cmd.extend(['-ss', str(audio_trim_start)])
        
        # Add input file
        extract_cmd.extend(['-i', input_video_path])
        
        # Add duration if specified
        if audio_trim_end is not None and audio_trim_start is not None:
            duration = audio_trim_end - audio_trim_start
            extract_cmd.extend(['-t', str(duration)])
        
        # Add output options
        extract_cmd.extend(['-vn', '-acodec', 'pcm_s16le', temp_trimmed_audio_path])
        
        # Log the command
        logger.info(f"[VP-AUDIO-DEBUG] Audio extraction command: {' '.join(extract_cmd)}")
        
        # Run the command
        result = subprocess.run(extract_cmd, capture_output=True, text=True)
        
        # Check if extraction was successful
        if result.returncode != 0:
            logger.error(f"[VP-AUDIO] Failed to extract trimmed audio: {result.stderr}")
            return input_video_path
        
        # Verify the output file was created and has content
        if not os.path.exists(temp_trimmed_audio_path) or os.path.getsize(temp_trimmed_audio_path) == 0:
            logger.error(f"[VP-AUDIO] Audio extraction produced empty or missing file: {temp_trimmed_audio_path}")
            return input_video_path
        
        # Get more detailed information about the extracted audio
        file_size = os.path.getsize(temp_trimmed_audio_path)
        logger.info(f"[VP-AUDIO] Successfully extracted trimmed audio: {file_size} bytes ({file_size/1024/1024:.2f} MB)")
        
        # Apply volume adjustment to the trimmed audio
        temp_volume_adjusted_audio = os.path.join(output_dir, f"temp_volume_adjusted_{uuid.uuid4().hex[:8]}.wav")
        
        # Get volume setting
        audio_volume = float(settings.get('bgm_volume_mix_percent', 100.0)) / 100.0
        audio_volume = max(0.01, audio_volume)
        logger.info(f"[VP-AUDIO-DEBUG] Applying volume adjustment {audio_volume * 100:.0f}% to trimmed audio")
        
        # Build command for volume adjustment
        volume_cmd = [
            FFMPEG_PATH, '-y', '-hide_banner', '-loglevel', 'error',
            '-i', temp_trimmed_audio_path,
            '-filter:a', f'volume={audio_volume}',
            '-acodec', 'pcm_s16le',
            temp_volume_adjusted_audio
        ]
        
        # Log the command
        logger.info(f"[VP-AUDIO-DEBUG] Volume adjustment command: {' '.join(volume_cmd)}")
        
        # Run the command
        result = subprocess.run(volume_cmd, capture_output=True, text=True)
        
        # Check if volume adjustment was successful
        if result.returncode != 0:
            logger.error(f"[VP-AUDIO] Failed to adjust volume: {result.stderr}")
            # Continue with the original trimmed audio
            temp_volume_adjusted_audio = temp_trimmed_audio_path
        
        # Combine original video with the trimmed and volume-adjusted audio
        logger.info(f"[VP-AUDIO] Combining original video with trimmed audio to: {output_path}")
        
        # Build command for combining video and audio
        combine_cmd = [
            FFMPEG_PATH, '-y', '-hide_banner', '-loglevel', 'error',
            '-i', input_video_path,  # Input 0: Original video
            '-i', temp_volume_adjusted_audio,  # Input 1: Trimmed and volume-adjusted audio
            '-map', '0:v',  # Take video stream from input 0
            '-map', '1:a',  # Take audio stream from input 1
            '-c:v', 'copy',  # Copy video stream without re-encoding
            '-c:a', 'aac',  # Encode audio to AAC
            '-strict', '-2',
            '-map_metadata', '-1',  # Exclude metadata
            '-movflags', '+faststart',
            output_path
        ]
        
        # Log the command
        logger.info(f"[VP-AUDIO-DEBUG] Combining command: {' '.join(combine_cmd)}")
        
        # Run the command
        result = subprocess.run(combine_cmd, capture_output=True, text=True)
        
        # Check if combining was successful
        if result.returncode != 0:
            logger.error(f"[VP-AUDIO] Failed to combine video with trimmed audio: {result.stderr}")
            return input_video_path
        
        # Verify the output file was created
        if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
            logger.error(f"[VP-AUDIO] Output file is empty or missing: {output_path}")
            return input_video_path
        
        # Get detailed information about the final output file
        output_size = os.path.getsize(output_path)
        logger.info(f"[VP-AUDIO] Successfully combined video with trimmed audio: {output_size/1024/1024:.2f} MB")
        
        # Clean up temporary files
        try:
            for temp_file in [temp_trimmed_audio_path, temp_volume_adjusted_audio]:
                if os.path.exists(temp_file):
                    os.remove(temp_file)
            logger.info("[VP-AUDIO-DEBUG] Removed temporary audio files")
        except Exception as e_cleanup:
            logger.warning(f"[VP-AUDIO] Failed to clean up temporary files: {str(e_cleanup)}")
        
        return output_path
    except Exception as e_gen:
        logger.error(f"[VP-AUDIO] Error in audio trimming: {str(e_gen)}", exc_info=True)
        return input_video_path
def process_audio_with_voice(input_video_path: str, settings: Dict[str, Any], logger) -> str:
    """
    Memproses audio dengan efek suara tertentu.
    """
    logger.info(f"[VP-VOICE] Starting voice processing for '{os.path.basename(input_video_path)}'")
    
    # Dapatkan jenis efek suara dari settings
    voice_effect = settings.get('voice_effect', 'normal')
    
    # Jika tidak ada efek suara yang ditentukan, kembalikan video asli
    if voice_effect == 'normal':
        logger.info("[VP-VOICE] No voice effect specified, returning original video")
        return input_video_path
    
    # Verifikasi direktori output
    output_dir = settings.get('task_specific_assets_dir')
    if not output_dir:
        logger.error("[VP-VOICE] `task_specific_assets_dir` not provided.")
        return input_video_path
    
    # Buat direktori output jika belum ada
    if not os.path.exists(output_dir):
        try:
            os.makedirs(output_dir, exist_ok=True)
            logger.info(f"[VP-VOICE] Created output directory: '{output_dir}'")
        except Exception as e:
            logger.error(f"[VP-VOICE] Failed to create output directory: {str(e)}")
            return input_video_path
    
    # Generate nama file output
    output_filename = f"voice_processed_{settings.get('task_id', 'task')}_{uuid.uuid4().hex[:8]}.mp4"
    output_path = os.path.join(output_dir, output_filename)
    
    try:
        # Dapatkan stream video dan audio
        video_stream = ffmpeg.input(input_video_path).video
        audio_input = ffmpeg.input(input_video_path)
        
        # Terapkan filter berdasarkan jenis efek suara
        if voice_effect == 'deep':
            # Efek suara dalam (pitch rendah)
            audio_stream = audio_input.audio.filter('asetrate', 44100*0.9).filter('aresample', 44100)
            logger.info("[VP-VOICE] Applying deep voice effect")
        elif voice_effect == 'high':
            # Efek suara tinggi (pitch tinggi)
            audio_stream = audio_input.audio.filter('asetrate', 44100*1.1).filter('aresample', 44100)
            logger.info("[VP-VOICE] Applying high voice effect")
        elif voice_effect == 'robot':
            # Efek suara robot
            audio_stream = audio_input.audio.filter('afftfilt', real='hypot(re,im)*sin(0)', imag='hypot(re,im)*cos(0)')
            logger.info("[VP-VOICE] Applying robot voice effect")
        elif voice_effect == 'echo':
            # Efek gema
            audio_stream = audio_input.audio.filter('aecho', 0.8, 0.9, 1000, 0.3)
            logger.info("[VP-VOICE] Applying echo voice effect")
        else:
            # Jika efek tidak dikenali, kembalikan audio asli
            logger.warning(f"[VP-VOICE] Unrecognized voice effect: {voice_effect}, using original audio")
            audio_stream = audio_input.audio
        
        # Output video dengan audio yang sudah diproses menggunakan GPU acceleration
        gpu_encoder = get_optimal_gpu_encoder('h264', GPU_INFO)
        if gpu_encoder != 'libx264':
            output_params = {
                'vcodec': gpu_encoder,
                'preset': 'fast',
                'cq': 23,
                'acodec': 'aac',
                'strict': '-2',
                'movflags': '+faststart'
            }
            logger.info(f"[VP-VOICE-GPU] Using GPU encoder: {gpu_encoder}")
        else:
            output_params = {
                'vcodec': 'copy',
                'acodec': 'aac',
                'strict': '-2',
                'movflags': '+faststart'
            }
            logger.info("[VP-VOICE-GPU] Using CPU encoder: libx264")

        (ffmpeg.output(video_stream, audio_stream, output_path, **output_params)
               .global_args('-hide_banner', '-loglevel', 'error', '-y')
               .run(cmd=FFMPEG_PATH, capture_stdout=True, capture_stderr=True))
        
        logger.info(f"[VP-VOICE] Successfully processed voice to '{output_filename}'")
        return output_path
    except ffmpeg.Error as e:
        stderr = e.stderr.decode('utf8','ignore') if e.stderr else "No error message"
        logger.error(f"[VP-VOICE] Failed to process voice: {stderr}")
        return input_video_path
    except Exception as e:
        logger.error(f"[VP-VOICE] Unexpected error in process_audio_with_voice: {str(e)}", exc_info=True)
        return input_video_path

def preprocess_audio(input_video_path: str, settings: Dict[str, Any], logger) -> str:
    audio_mode = settings.get('audio_mode', 'original')
    
    # Log all audio-related settings for debugging
    audio_settings = {k: v for k, v in settings.items() if 'audio' in k}
    logger.info(f"[VP-AUDIO-DEBUG] All audio settings: {audio_settings}")
    logger.info(f"[VP-AUDIO-DEBUG] BGM path: {settings.get('bgm_path', 'Not set')}")
    logger.info(f"[VP-AUDIO-DEBUG] Audio mode: {audio_mode}")
    
    # DIRECT AUDIO REPLACEMENT FOR 'REPLACE' MODE
    replaced_video_path = input_video_path
    if audio_mode == 'replace':
        logger.info("[VP-AUDIO] Using REPLACE mode for audio processing")
        bgm_path = settings.get('bgm_path')
        
        if not bgm_path or not os.path.exists(bgm_path):
            logger.error(f"[VP-AUDIO] BGM path is missing or invalid in replace mode: {bgm_path}")
            logger.info("[VP-AUDIO] Falling back to original audio mode")
            audio_mode = 'original'
            settings['audio_mode'] = 'original'  # Update the mode in settings
        else:
            # Create a direct replacement using ffmpeg subprocess
            logger.info(f"[VP-AUDIO] Directly replacing audio with BGM: {os.path.basename(bgm_path)}")
            
            # Create output paths
            output_dir = settings.get('task_specific_assets_dir')
            if not output_dir:
                logger.error("[VP-AUDIO] `task_specific_assets_dir` not provided for audio replacement.")
                return input_video_path
                
            # Generate output filename
            output_filename = f"audio_replaced_{settings.get('task_id', 'task')}_{uuid.uuid4().hex[:8]}.mp4"
            output_path = os.path.join(output_dir, output_filename)
            
            try:
                # Get audio trim settings
                audio_trim_start_raw = settings.get('audio_trim_start')
                audio_trim_end_raw = settings.get('audio_trim_end')
                
                logger.info(f"[VP-AUDIO-DEBUG] Raw audio trim values for BGM: start='{audio_trim_start_raw}', end='{audio_trim_end_raw}'")
                
                audio_trim_start = _parse_time_to_seconds(audio_trim_start_raw, logger)
                audio_trim_end = _parse_time_to_seconds(audio_trim_end_raw, logger)
                
                logger.info(f"[VP-AUDIO-DEBUG] Parsed audio trim values for BGM: start={audio_trim_start}, end={audio_trim_end}")
                
                # Get volume setting
                audio_volume = float(settings.get('bgm_volume_mix_percent', 100.0)) / 100.0
                
                # Create a temporary trimmed audio file first if trimming is needed
                temp_trimmed_bgm = None
                if audio_trim_start is not None or audio_trim_end is not None:
                    temp_trimmed_bgm = os.path.join(output_dir, f"temp_trimmed_bgm_{uuid.uuid4().hex[:8]}.wav")
                    # Use a different approach for trimming that's more reliable
                    trim_cmd = [FFMPEG_PATH, '-y', '-hide_banner', '-loglevel', 'warning']
                    
                    # Always add input file first
                    trim_cmd.extend(['-i', bgm_path])
                    
                    # Build filter complex for trimming
                    filter_complex = []
                    
                    if audio_trim_start is not None and audio_trim_end is not None:
                        # Both start and end specified - use atrim filter
                        duration = audio_trim_end - audio_trim_start
                        if duration > 0:
                            filter_complex.append(f"atrim=start={audio_trim_start}:end={audio_trim_end}")
                            logger.info(f"[VP-AUDIO-DEBUG] Using atrim filter with start={audio_trim_start}, end={audio_trim_end}")
                    elif audio_trim_start is not None:
                        # Only start specified - use atrim with start only
                        filter_complex.append(f"atrim=start={audio_trim_start}")
                        logger.info(f"[VP-AUDIO-DEBUG] Using atrim filter with start={audio_trim_start} only")
                    elif audio_trim_end is not None:
                        # Only end specified - use atrim with end only
                        filter_complex.append(f"atrim=end={audio_trim_end}")
                        logger.info(f"[VP-AUDIO-DEBUG] Using atrim filter with end={audio_trim_end} only")
                    
                    # Add asetpts filter to correct timestamps after trimming
                    if filter_complex:
                        filter_complex.append("asetpts=PTS-STARTPTS")
                        
                        # Add the filter complex to the command
                        filter_str = ','.join(filter_complex)
                        trim_cmd.extend(['-filter:a', filter_str])
                        logger.info(f"[VP-AUDIO-DEBUG] Using filter complex: {filter_str}")
                    
                    # Add output options
                    trim_cmd.extend(['-acodec', 'pcm_s16le', temp_trimmed_bgm])
                    
                    # Log the command
                    logger.info(f"[VP-AUDIO-DEBUG] BGM trimming command: {' '.join(trim_cmd)}")
                    
                    # Run the command
                    trim_result = subprocess.run(trim_cmd, capture_output=True, text=True)
                    
                    # Check if trimming was successful
                    if trim_result.returncode != 0:
                        logger.error(f"[VP-AUDIO] Failed to trim BGM: {trim_result.stderr}")
                        logger.info("[VP-AUDIO] Using original BGM without trimming")
                        temp_trimmed_bgm = None
                    else:
                        # Verify the trimmed file exists and has content
                        if os.path.exists(temp_trimmed_bgm) and os.path.getsize(temp_trimmed_bgm) > 0:
                            file_size = os.path.getsize(temp_trimmed_bgm)
                            logger.info(f"[VP-AUDIO] Successfully trimmed BGM to: {temp_trimmed_bgm} ({file_size/1024/1024:.2f} MB)")
                            
                            # Try to get duration of trimmed audio for verification
                            try:
                                probe_cmd = [FFPROBE_PATH, '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', temp_trimmed_bgm]
                                duration_result = subprocess.run(probe_cmd, capture_output=True, text=True)
                                if duration_result.returncode == 0:
                                    trimmed_duration = float(duration_result.stdout.strip())
                                    logger.info(f"[VP-AUDIO] Trimmed BGM duration: {trimmed_duration:.2f}s")
                                    
                                    # Calculate expected duration
                                    expected_duration = None
                                    if audio_trim_start is not None and audio_trim_end is not None:
                                        expected_duration = audio_trim_end - audio_trim_start
                                        logger.info(f"[VP-AUDIO] Expected trimmed duration: {expected_duration:.2f}s")
                                        
                                        # Check if duration is close to expected
                                        if abs(trimmed_duration - expected_duration) > 1.0:
                                            logger.warning(f"[VP-AUDIO] Trimmed duration ({trimmed_duration:.2f}s) differs from expected ({expected_duration:.2f}s)")
                            except Exception as e_probe:
                                logger.warning(f"[VP-AUDIO] Failed to probe trimmed BGM duration: {str(e_probe)}")
                        else:
                            logger.error(f"[VP-AUDIO] Trimmed BGM file is missing or empty: {temp_trimmed_bgm}")
                            temp_trimmed_bgm = None
                
                # Build the direct replacement command
                replace_cmd = [
                    FFMPEG_PATH, '-y', '-hide_banner', '-loglevel', 'warning',  # Use warning level for more info
                    '-i', input_video_path,  # Input 0: Original video
                ]
                
                # Use trimmed BGM if available, otherwise use original
                if temp_trimmed_bgm and os.path.exists(temp_trimmed_bgm):
                    replace_cmd.extend(['-i', temp_trimmed_bgm])  # Input 1: Trimmed BGM audio
                    logger.info(f"[VP-AUDIO-DEBUG] Using trimmed BGM for replacement: {temp_trimmed_bgm}")
                else:
                    replace_cmd.extend(['-i', bgm_path])  # Input 1: Original BGM audio
                    logger.info(f"[VP-AUDIO-DEBUG] Using original BGM for replacement: {bgm_path}")
                
                # Complete the command with mapping and encoding options
                replace_cmd.extend([
                    '-c:v', 'copy',  # Copy video without re-encoding
                    '-c:a', 'aac',  # Encode audio to AAC
                    '-map', '0:v',  # Take video from input 0
                    '-map', '1:a',  # Take audio from input 1
                    '-af', f'volume={audio_volume}',  # Apply volume adjustment
                    '-shortest',  # End when shortest input ends
                    output_path
                ])
                
                # Log the command
                logger.info(f"[VP-AUDIO-DEBUG] Direct audio replacement command: {' '.join(replace_cmd)}")
                
                # Run the command
                result = subprocess.run(replace_cmd, capture_output=True, text=True)
                
                # Log the output for debugging
                logger.info(f"[VP-AUDIO-DEBUG] ffmpeg stdout: {result.stdout}")
                logger.info(f"[VP-AUDIO-DEBUG] ffmpeg stderr: {result.stderr}")
                
                # Check if replacement was successful
                if result.returncode != 0:
                    logger.error(f"[VP-AUDIO] Failed to replace audio: {result.stderr}")
                    return input_video_path
                
                # Verify the output file was created
                if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
                    logger.error(f"[VP-AUDIO] Output file is empty or missing: {output_path}")
                    return input_video_path
                
                # Get detailed information about the final output file
                output_size = os.path.getsize(output_path)
                logger.info(f"[VP-AUDIO] Successfully replaced audio: {output_size/1024/1024:.2f} MB")
                
                # Verify the audio streams in the output file
                try:
                    probe = ffmpeg.probe(output_path)
                    audio_streams = [s for s in probe.get('streams', []) if s.get('codec_type') == 'audio']
                    logger.info(f"[VP-AUDIO-DEBUG] Output file has {len(audio_streams)} audio streams")
                    for i, stream in enumerate(audio_streams):
                        logger.info(f"[VP-AUDIO-DEBUG] Audio stream {i}: {stream.get('codec_name', 'unknown')}, {stream.get('channels', 0)} channels")
                except Exception as e:
                    logger.warning(f"[VP-AUDIO-DEBUG] Failed to probe output file: {str(e)}")
                
                # Clean up temporary files
                if temp_trimmed_bgm and os.path.exists(temp_trimmed_bgm):
                    try:
                        os.remove(temp_trimmed_bgm)
                        logger.info(f"[VP-AUDIO-DEBUG] Removed temporary trimmed BGM file: {temp_trimmed_bgm}")
                    except Exception as e_cleanup:
                        logger.warning(f"[VP-AUDIO-DEBUG] Failed to remove temporary file: {str(e_cleanup)}")
                
                replaced_video_path = output_path
            except Exception as e:
                logger.error(f"[VP-AUDIO] Error in direct audio replacement: {str(e)}", exc_info=True)
                # Clean up temporary files in case of error
                if temp_trimmed_bgm and os.path.exists(temp_trimmed_bgm):
                    try:
                        os.remove(temp_trimmed_bgm)
                        logger.info(f"[VP-AUDIO-DEBUG] Removed temporary trimmed BGM file after error: {temp_trimmed_bgm}")
                    except Exception as e_cleanup:
                        logger.warning(f"[VP-AUDIO-DEBUG] Failed to remove temporary file after error: {str(e_cleanup)}")
                return input_video_path
    
    # CONTINUE WITH REGULAR AUDIO PROCESSING FOR ALL MODES
    # Use the replaced video path if we're in replace mode, otherwise use the original input path
    input_video_path = replaced_video_path
    
    # For replace mode, we've already handled the trimming in the replacement step
    if audio_mode != 'replace':
        # Check for regular audio trimming settings
        audio_trim_start_raw = settings.get('audio_trim_start')
        audio_trim_end_raw = settings.get('audio_trim_end')
        
        logger.info(f"[VP-AUDIO-DEBUG] Raw audio trim values: start='{audio_trim_start_raw}', end='{audio_trim_end_raw}'")
        
        audio_trim_start = _parse_time_to_seconds(audio_trim_start_raw, logger)
        audio_trim_end = _parse_time_to_seconds(audio_trim_end_raw, logger)
        
        logger.info(f"[VP-AUDIO-DEBUG] Parsed audio trim values: start={audio_trim_start}, end={audio_trim_end}")
        
        # Process regular audio trimming if needed
        if audio_trim_start is not None or audio_trim_end is not None:
            logger.info(f"[VP-AUDIO] Regular audio trimming requested: start={audio_trim_start}, end={audio_trim_end}")
            
            # Make sure the settings dictionary has the parsed values
            if audio_trim_start is not None:
                settings['audio_trim_start_seconds'] = audio_trim_start
            if audio_trim_end is not None:
                settings['audio_trim_end_seconds'] = audio_trim_end
                
            # Process the audio trimming
            logger.info("[VP-AUDIO-DEBUG] Calling process_regular_audio_trimming")
            original_path = input_video_path
            
            # Process audio trimming for original mode
            input_video_path = process_regular_audio_trimming(input_video_path, settings, logger)
                
            # Check if the path changed (indicating successful processing)
            if original_path == input_video_path:
                logger.warning("[VP-AUDIO-DEBUG] Audio trimming did not change the video path - possible processing failure")
            else:
                logger.info(f"[VP-AUDIO-DEBUG] Audio trimming successful, new path: {input_video_path}")
    
    if audio_mode == 'original':
        # Check if we need to apply voice processing to original audio
        if settings.get('apply_voice_to_all_audio', False):
            logger.info("[VP-AUDIO] Applying voice processing to original audio")
            voice_processed_path = process_audio_with_voice(input_video_path, settings, logger)
            
            # Jika voice processing berhasil, gunakan path hasil untuk langkah selanjutnya
            # Jika gagal, voice_processed_path akan sama dengan input_video_path
            if voice_processed_path != input_video_path:
                logger.info("[VP-AUDIO] Voice processing successful, using processed audio path")
                input_video_path = voice_processed_path
            else:
                logger.warning("[VP-AUDIO] Voice processing failed or returned original path")
        
        # Check if using preset volume
        volume_mode = settings.get('volume_mode', 'manual')
        
        # Apply volume adjustment to original audio if needed
        if volume_mode == 'auto':
            # Parse preset value
            preset = settings.get('volume_preset', 'original_100_bgm_0')
            parts = preset.split('_')
            if len(parts) >= 4 and parts[0] == 'original' and parts[2] == 'bgm':
                try:
                    original_volume_percent = float(parts[1])
                    bgm_volume_percent = float(parts[3])
                    
                    # Set the values in settings for later use
                    settings['original_audio_volume'] = original_volume_percent
                    settings['bgm_volume_percent'] = bgm_volume_percent
                    
                    logger.info(f"[VP-AUDIO] Using preset volume: Original={original_volume_percent}%, BGM={bgm_volume_percent}%")
                except (ValueError, IndexError) as e:
                    logger.warning(f"[VP-AUDIO] Invalid preset format: {preset}. Error: {str(e)}")
            else:
                logger.warning(f"[VP-AUDIO] Unrecognized preset format: {preset}")
        
        # Simpan nilai original_audio_volume dalam settings untuk digunakan nanti
        original_audio_volume = float(settings.get('original_audio_volume', 100.0)) / 100.0
        
        # PERBAIKAN UTAMA: Pastikan nilai volume disimpan dalam settings
        settings['original_audio_volume_actual'] = original_audio_volume
        logger.info(f"[VP-AUDIO] Saved original audio volume in settings: {original_audio_volume * 100:.0f}%")
        logger.info(f"[VP-AUDIO-DEBUG] Original audio volume source: {settings.get('original_audio_volume', 'Not set')}")
        logger.info(f"[VP-AUDIO-DEBUG] Original audio volume actual set to: {settings['original_audio_volume_actual'] * 100:.0f}%")
        
        # PERBAIKAN: Tambahkan log untuk memverifikasi penyimpanan nilai volume
        logger.info(f"[VP-AUDIO-DEBUG] VERIFIKASI PENYIMPANAN VOLUME: original_audio_volume_actual={settings.get('original_audio_volume_actual', 'Not set')}")
        logger.info(f"[VP-AUDIO-DEBUG] VERIFIKASI NILAI VOLUME: original_audio_volume={original_audio_volume * 100:.0f}%, dari settings={settings.get('original_audio_volume', 'Not set')}")
        
        if original_audio_volume != 1.0:
            logger.info(f"[VP-AUDIO] Adjusting original audio volume to {original_audio_volume * 100:.0f}%")
            task_id = settings.get('task_id', 'audio_vol')
            output_dir = settings.get('task_specific_assets_dir')
            if not output_dir:
                logger.error("[VP-AUDIO] `task_specific_assets_dir` not provided for volume adjustment.")
                return input_video_path
            
            output_filename = f"volume_adjusted_{task_id}_{uuid.uuid4().hex[:6]}.mp4"
            output_path = os.path.join(output_dir, output_filename)
            
            try:
                # Check if the video has audio
                has_audio = True
                try:
                    probe = ffmpeg.probe(input_video_path)
                    has_audio = any(stream['codec_type'] == 'audio' for stream in probe.get('streams', []))
                    logger.info(f"[VP-AUDIO] Video has audio stream: {has_audio}")
                except Exception as e:
                    logger.warning(f"[VP-AUDIO] Failed to probe video for audio streams: {str(e)}")
                
                if not has_audio:
                    logger.warning(f"[VP-AUDIO] Video has no audio stream, skipping volume adjustment")
                    return input_video_path
                
                # Perbaikan: Memastikan volume bisa dikecilkan hingga 0 (silent)
                # Menghapus batas minimum 0.01 dan menggunakan nilai volume langsung
                video_stream = ffmpeg.input(input_video_path).video
                audio_stream = ffmpeg.input(input_video_path).audio.filter('volume', volume=original_audio_volume)
                logger.info(f"[VP-AUDIO] Applied volume filter with exact value: {original_audio_volume}")
                
                (ffmpeg.output(video_stream, audio_stream, output_path,
                               vcodec='copy', acodec='aac', strict='-2', movflags='+faststart')
                       .global_args('-hide_banner', '-loglevel', 'error', '-y')
                       .run(cmd=FFMPEG_PATH, capture_stdout=True, capture_stderr=True))
                
                if os.path.exists(output_path):
                    logger.info(f"[VP-AUDIO] Volume adjustment successful. Output file: {output_filename}")
                    return output_path
                else:
                    logger.error(f"[VP-AUDIO] Output file not found after volume adjustment: '{output_path}'")
                    return input_video_path
            except ffmpeg.Error as e:
                stderr = e.stderr.decode('utf8','ignore') if e.stderr else "No error message"
                logger.error(f"[VP-AUDIO] Failed to adjust volume: {stderr}")
                return input_video_path
            except Exception as e:
                logger.error(f"[VP-AUDIO] Unexpected error in volume adjustment: {str(e)}", exc_info=True)
                return input_video_path
    
    return input_video_path

def merge_videos(video1_path: str, video2_path: str, output_path: str, output_aspect_ratio: str, settings: Dict[str, Any], logger, video2_id: str = None) -> bool:
    """
    Menggabungkan dua video menjadi satu dengan positioning berdasarkan rasio aspek output.

    Args:
        video1_path: Path ke video pertama
        video2_path: Path ke video kedua
        output_path: Path untuk output video hasil merge
        output_aspect_ratio: Rasio aspek output ('9:16' atau '16:9')
        settings: Dictionary pengaturan pemrosesan
        logger: Logger instance

    Returns:
        bool: True jika berhasil, False jika gagal
    """
    try:
        # Handle video2_id from database if provided
        if video2_id:
            try:
                from .models import SharedMedia
                video2_media = SharedMedia.query.get(int(video2_id))
                if video2_media and video2_media.filename:
                    # Get the full path to the video file based on media_type
                    # os is already imported globally at the top of the file

                    # Determine the correct subfolder based on media_type
                    if video2_media.media_type == 'merge_video':
                        subfolder = 'merge_video'
                    else:
                        subfolder = 'video'  # fallback for regular videos

                    # Use absolute path for consistency - cari di project root folder
                    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                    video2_path = os.path.join(project_root, 'instance', 'shared_media', subfolder, video2_media.filename)

                    # Debug logging untuk memastikan path benar
                    logger.info(f"[MERGE-DEBUG] mencari video2 di: {video2_path}")
                    logger.info(f"[MERGE-DEBUG] file exists: {os.path.exists(video2_path)}")
                    logger.info(f"[MERGE] Using video from database: {video2_media.display_name} (ID: {video2_id}, Type: {video2_media.media_type})")
                else:
                    logger.error(f"[MERGE] Video with ID {video2_id} not found in database")
                    return False
            except Exception as e:
                logger.error(f"[MERGE] Error getting video from database: {e}")
                return False

        # Ensure video2_path is set
        if not video2_path:
            logger.error("[MERGE] video2_path is None after video2_id handling")
            return False

        # Validate video2_path exists
        if not os.path.exists(video2_path):
            logger.error(f"[MERGE] Video2 path does not exist: {video2_path}")
            return False

        logger.info(f"[MERGE] Starting video merge: {os.path.basename(video1_path)} + {os.path.basename(video2_path)} -> {os.path.basename(output_path)}")
        logger.info(f"[MERGE] Output aspect ratio: {output_aspect_ratio}")

        # Tentukan dimensi output berdasarkan rasio aspek
        if output_aspect_ratio == '9:16':
            # Portrait: atas-bawah
            output_width, output_height = 1080, 1920
            layout = 'vertical'  # atas-bawah
        elif output_aspect_ratio == '16:9':
            # Landscape: kiri-kanan
            output_width, output_height = 1920, 1080
            layout = 'horizontal'  # kiri-kanan
        else:
            logger.error(f"[MERGE] Unsupported aspect ratio: {output_aspect_ratio}")
            return False

        logger.info(f"[MERGE] Output dimensions: {output_width}x{output_height}, layout: {layout}")

        # Check if video1 should be positioned at bottom/right instead of top/left
        video1_position = settings.get('merge_video1_position', 'top')  # 'top' or 'bottom'
        logger.info(f"[MERGE] Video1 position setting: {video1_position}")

        # If video1 should be at bottom/right, swap the video paths and positions
        if video1_position == 'bottom':
            logger.info("[MERGE] Swapping video positions - Video1 will be at bottom/right")
            video1_path, video2_path = video2_path, video1_path
            # Also swap the original input paths for logging
            original_video1 = video1_path
            original_video2 = video2_path

        # Check if videos have audio before creating inputs
        try:
            probe1 = ffmpeg.probe(video1_path)
            has_audio1 = any(stream.get('codec_type') == 'audio' for stream in probe1.get('streams', []))
        except:
            has_audio1 = False

        try:
            probe2 = ffmpeg.probe(video2_path)
            has_audio2 = any(stream.get('codec_type') == 'audio' for stream in probe2.get('streams', []))
        except:
            has_audio2 = False

        logger.info(f"[MERGE] Audio detection: Video1 has audio: {has_audio1}, Video2 has audio: {has_audio2}")

        # Get video durations for looping logic
        duration1 = get_video_duration(video1_path)
        duration2 = get_video_duration(video2_path)
        max_duration = max(duration1, duration2)

        logger.info(f"[MERGE] Video durations: Video1={duration1:.2f}s, Video2={duration2:.2f}s, Target={max_duration:.2f}s")

        # Create separate inputs for each video, even if they reference the same file
        # This ensures completely separate streams to avoid FFmpeg graph conflicts
        if video1_path == video2_path:
            # Same video file - create completely separate inputs with unique parameters to avoid FFmpeg graph conflicts
            input1 = ffmpeg.input(video1_path, f='mp4', **{'avoid_negative_ts': 'make_zero'})
            input2 = ffmpeg.input(video1_path, f='mp4', **{'avoid_negative_ts': 'make_non_negative'})
            logger.info("[MERGE] Using separate inputs with format parameter for same video file")
        else:
            input1 = ffmpeg.input(video1_path)
            input2 = ffmpeg.input(video2_path)

        # Helper function to create video and audio streams with proper handling
        def create_video_audio_streams(input_node, video_path, duration, max_duration, has_audio, is_video1=True):
            """Create video and audio streams with proper looping and timing adjustments"""
            offset = 0.0 if is_video1 else 0.001

            if duration < (max_duration - 0.001):
                logger.info(f"[MERGE] Video{'1' if is_video1 else '2'} shorter ({duration:.2f}s) than max ({max_duration:.2f}s), applying loop")
                loop_count = int(max_duration / duration) + 1
                logger.info(f"[MERGE] Video{'1' if is_video1 else '2'} will loop {loop_count} times to reach {max_duration:.2f}s")

                looped_input = ffmpeg.input(video_path, stream_loop=loop_count-1)
                video_stream = looped_input.video.filter('trim', duration=max_duration).filter('setpts', f'PTS-STARTPTS+{offset}')
                audio_stream = looped_input.audio.filter('atrim', duration=max_duration).filter('asetpts', f'PTS-STARTPTS+{offset}') if has_audio else None
            else:
                # Handle different input types (split vs regular)
                if video1_path == video2_path:
                    # For same video file, use split to create completely separate streams
                    split_input = input_node.filter_multi_output('split', 2)
                    video_input = split_input[0] if is_video1 else split_input[1]
                    audio_input = split_input[0] if is_video1 else split_input[1]

                    # Apply trim and setpts to avoid conflicts
                    video_stream = video_input.filter('trim', duration=max_duration, start=offset).filter('setpts', f'PTS-STARTPTS+{offset}')
                    audio_stream = audio_input.filter('atrim', duration=max_duration).filter('asetpts', f'PTS-STARTPTS+{offset}') if has_audio else None
                else:
                    video_stream = input_node.video.filter('trim', duration=max_duration, start=offset).filter('setpts', f'PTS-STARTPTS+{offset}')
                    audio_stream = input_node.audio.filter('atrim', duration=max_duration).filter('asetpts', f'PTS-STARTPTS+{offset}') if has_audio else None

            return video_stream, audio_stream

        # Create streams for both videos using the helper function
        video1_stream, audio1_stream = create_video_audio_streams(input1, video1_path, duration1, max_duration, has_audio1, is_video1=True)
        video2_stream, audio2_stream = create_video_audio_streams(input2, video2_path, duration2, max_duration, has_audio2, is_video1=False)

        # Get video size ratio settings
        video1_ratio = int(settings.get('merge_video1_size_ratio', 50))
        video2_ratio = int(settings.get('merge_video2_size_ratio', 50))

        logger.info(f"[MERGE] Using video size ratios - Video1: {video1_ratio}%, Video2: {video2_ratio}%")

        # Resize kedua video berdasarkan rasio ukuran relatif dengan auto-crop
        if layout == 'vertical':
            # Atas-bawah: tinggi berdasarkan rasio, lebar penuh
            video1_height = int(output_height * video1_ratio / 100)
            video2_height = int(output_height * video2_ratio / 100)

            logger.info(f"[MERGE] Vertical layout - Video1 height: {video1_height}px, Video2 height: {video2_height}px")

            # Scale and crop - use different flags to make scale filters unique
            video1_scaled = video1_stream.filter('scale', width=output_width, height=video1_height, force_original_aspect_ratio='increase', flags='lanczos')
            video2_scaled = video2_stream.filter('scale', width=output_width, height=video2_height, force_original_aspect_ratio='increase', flags='bicubic')

            # Apply crop - ensure unique crop expressions to prevent multiple outgoing edges
            crop_offset_1 = 0.15
            crop_offset_2 = -0.15
            video1_final = video1_scaled.filter('crop', w=output_width, h=video1_height, x='(iw-ow)/2', y=f'(ih-oh)/2 - (ih-oh)*{crop_offset_1}')
            video2_final = video2_scaled.filter('crop', w=output_width, h=video2_height, x='(iw-ow)/2', y=f'(ih-oh)/2 - (ih-oh)*{crop_offset_2}')

            # Stack vertically
            merged_video = ffmpeg.filter([video1_final, video2_final], 'vstack')
        else:
            # Kiri-kanan: lebar berdasarkan rasio, tinggi penuh
            video1_width = int(output_width * video1_ratio / 100)
            video2_width = int(output_width * video2_ratio / 100)

            logger.info(f"[MERGE] Horizontal layout - Video1 width: {video1_width}px, Video2 width: {video2_width}px")

            # Scale and crop - use different flags to make scale filters unique
            video1_scaled = video1_stream.filter('scale', width=video1_width, height=output_height, force_original_aspect_ratio='increase', flags='lanczos')
            video2_scaled = video2_stream.filter('scale', width=video2_width, height=output_height, force_original_aspect_ratio='increase', flags='bicubic')

            # Apply crop - ensure unique crop expressions to prevent multiple outgoing edges
            crop_offset_1 = 0.15
            crop_offset_2 = -0.15
            video1_final = video1_scaled.filter('crop', w=video1_width, h=output_height, x='(iw-ow)/2', y=f'(ih-oh)/2 - (ih-oh)*{crop_offset_1}')
            video2_final = video2_scaled.filter('crop', w=video2_width, h=output_height, x='(iw-ow)/2', y=f'(ih-oh)/2 - (ih-oh)*{crop_offset_2}')

            # Stack horizontally
            merged_video = ffmpeg.filter([video1_final, video2_final], 'hstack')


        # Handle audio - process audio settings and ensure duration follows max_duration
        audio_streams = []

        # Check audio mode settings
        audio_mode = settings.get('audio_mode', 'original')
        logger.info(f"[MERGE] Audio mode: {audio_mode}")

        # Helper function to create audio streams with proper handling
        def create_audio_stream(input_node, video_path, duration, max_duration, has_audio, volume, is_video1=True):
            """Create audio stream with proper looping and timing adjustments"""
            if not has_audio:
                return None

            offset = 0.0 if is_video1 else 0.001

            if duration < (max_duration - 0.001):
                # Create new input for looped audio to avoid conflicts
                loop_count = int(max_duration / duration) + 1
                looped_audio_input = ffmpeg.input(video_path, stream_loop=loop_count-1)
                audio_stream = looped_audio_input.audio.filter('atrim', duration=max_duration).filter('asetpts', f'PTS-STARTPTS+{offset}')
            else:
                # Handle different input types (split vs regular)
                if video1_path == video2_path:
                    audio_stream = input_node.filter('atrim', duration=max_duration, start=offset).filter('asetpts', f'PTS-STARTPTS+{offset}')
                else:
                    audio_stream = input_node.audio.filter('atrim', duration=max_duration, start=offset).filter('asetpts', f'PTS-STARTPTS+{offset}')

            # Apply volume and format
            audio_stream = audio_stream.filter('volume', volume=volume)
            audio_stream = audio_stream.filter('aformat', sample_fmts='fltp', sample_rates='44100', channel_layouts='stereo')
            return audio_stream

        # Handle BGM replacement mode
        if audio_mode == 'replace' and settings.get('bgm_path') and os.path.exists(settings.get('bgm_path')):
            logger.info("[MERGE] Processing BGM replacement for merge")
            bgm_path = settings.get('bgm_path')

            # Parse BGM settings
            bgm_volume = float(settings.get('bgm_volume_mix_percent', 100.0)) / 100.0

            # Handle BGM trimming
            bgm_trim_start = _parse_time_to_seconds(settings.get('audio_trim_start'), logger)
            bgm_trim_end = _parse_time_to_seconds(settings.get('audio_trim_end'), logger)

            # Calculate BGM duration needed
            bgm_duration = max_duration
            if bgm_trim_end is not None and bgm_trim_end > (bgm_trim_start or 0):
                bgm_duration = min(bgm_trim_end - (bgm_trim_start or 0), max_duration)

            # Create BGM input
            bgm_input = ffmpeg.input(bgm_path)
            bgm_audio = bgm_input.audio

            # Apply trimming if specified
            if bgm_trim_start is not None:
                bgm_audio = bgm_audio.filter('atrim', start=bgm_trim_start).filter('asetpts', 'PTS-STARTPTS')
                logger.info(f"[MERGE] Applied BGM start trim: {bgm_trim_start}s")

            # Loop BGM to match max_duration
            bgm_audio = bgm_audio.filter('aloop', loop=-1, size=2e9)
            bgm_audio = bgm_audio.filter('atrim', duration=bgm_duration).filter('asetpts', 'PTS-STARTPTS')

            # Apply volume and format
            bgm_audio = bgm_audio.filter('volume', volume=bgm_volume)
            bgm_audio = bgm_audio.filter('aformat', sample_fmts='fltp', sample_rates='44100', channel_layouts='stereo')
            audio_streams.append(bgm_audio)
            logger.info(f"[MERGE] Using BGM audio for {bgm_duration:.2f}s duration")

        # Handle mix mode (original + BGM)
        elif audio_mode == 'mix' and settings.get('bgm_path') and os.path.exists(settings.get('bgm_path')):
            logger.info("[MERGE] Processing audio mix (original + BGM) for merge")
            bgm_path = settings.get('bgm_path')

            # Get volume settings
            original_volume = float(settings.get('original_video_volume_mix', 70.0)) / 100.0
            bgm_volume = float(settings.get('bgm_volume_mix_percent', 30.0)) / 100.0

            # Prepare BGM
            bgm_input = ffmpeg.input(bgm_path)
            bgm_audio = bgm_input.audio

            # Handle BGM trimming
            bgm_trim_start = _parse_time_to_seconds(settings.get('audio_trim_start'), logger)
            bgm_trim_end = _parse_time_to_seconds(settings.get('audio_trim_end'), logger)

            if bgm_trim_start is not None:
                bgm_audio = bgm_audio.filter('atrim', start=bgm_trim_start).filter('asetpts', 'PTS-STARTPTS')

            # Loop BGM to match max_duration
            bgm_audio = bgm_audio.filter('aloop', loop=-1, size=2e9)
            bgm_audio = bgm_audio.filter('atrim', duration=max_duration).filter('asetpts', 'PTS-STARTPTS')
            bgm_audio = bgm_audio.filter('volume', volume=bgm_volume)
            bgm_audio = bgm_audio.filter('aformat', sample_fmts='fltp', sample_rates='44100', channel_layouts='stereo')

            # Prepare original audio mix using helper function
            original_audio_streams = []

            if has_audio1:
                audio1 = create_audio_stream(input1, video1_path, duration1, max_duration, has_audio1, original_volume, is_video1=True)
                if audio1:
                    original_audio_streams.append(audio1)

            if has_audio2:
                audio2 = create_audio_stream(input2, video2_path, duration2, max_duration, has_audio2, original_volume, is_video1=False)
                if audio2:
                    original_audio_streams.append(audio2)

            # Mix all original audio streams
            if original_audio_streams:
                if len(original_audio_streams) > 1:
                    original_mixed = ffmpeg.filter(original_audio_streams, 'amix', inputs=len(original_audio_streams),
                                                  duration='longest', normalize=False)
                else:
                    original_mixed = original_audio_streams[0]

                # Mix original with BGM
                final_audio = ffmpeg.filter([original_mixed, bgm_audio], 'amix', inputs=2,
                                           duration='longest', normalize=False)
                final_audio = final_audio.filter('aformat', sample_fmts='fltp', sample_rates='44100', channel_layouts='stereo')
                audio_streams.append(final_audio)
                logger.info(f"[MERGE] Mixed original audio ({len(original_audio_streams)} streams) with BGM")
            else:
                # No original audio, just use BGM
                audio_streams.append(bgm_audio)
                logger.info("[MERGE] No original audio found, using BGM only")

        # Handle original audio mode (no BGM)
        elif (has_audio1 or has_audio2):
            logger.info("[MERGE] Processing original audio mode for merge")

            # Get volume setting
            original_volume = float(settings.get('original_audio_volume', 100.0)) / 100.0

            original_audio_streams = []

            # Create audio streams using helper function
            if has_audio1:
                audio1 = create_audio_stream(input1, video1_path, duration1, max_duration, has_audio1, original_volume, is_video1=True)
                if audio1:
                    original_audio_streams.append(audio1)

            if has_audio2:
                audio2 = create_audio_stream(input2, video2_path, duration2, max_duration, has_audio2, original_volume, is_video1=False)
                if audio2:
                    original_audio_streams.append(audio2)

            # Mix audio streams if multiple
            if len(original_audio_streams) > 1:
                merged_audio = ffmpeg.filter(original_audio_streams, 'amix', inputs=len(original_audio_streams),
                                            duration='longest', normalize=False)
                merged_audio = merged_audio.filter('aformat', sample_fmts='fltp', sample_rates='44100', channel_layouts='stereo')
                audio_streams.append(merged_audio)
                logger.info(f"[MERGE] Mixed {len(original_audio_streams)} original audio streams")
            elif len(original_audio_streams) == 1:
                # Ensure single audio stream is also properly formatted
                single_audio = original_audio_streams[0]
                single_audio = single_audio.filter('aformat', sample_fmts='fltp', sample_rates='44100', channel_layouts='stereo')
                audio_streams.append(single_audio)
                logger.info("[MERGE] Using single original audio stream")

        # Handle remove audio mode
        elif audio_mode == 'remove':
            logger.info("[MERGE] Audio removed per user settings")
            # No audio streams added

        else:
            logger.info("[MERGE] No audio streams found or audio disabled")

        # Build output streams
        output_streams = [merged_video]
        if audio_streams:
            output_streams.extend(audio_streams)

        # Use GPU encoder if available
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
            logger.info(f"[MERGE-GPU] Using GPU encoder: {gpu_encoder}")
        else:
            output_kwargs = {
                'vcodec': 'libx264',
                'preset': 'fast',
                'crf': 23,
                'acodec': 'aac',
                'strict': '-2',
                'movflags': '+faststart'
            }
            logger.info("[MERGE-GPU] Using CPU encoder: libx264")

        # Create output
        output = ffmpeg.output(*output_streams, output_path, **output_kwargs)

        # Compile and run the command
        cmd = ffmpeg.compile(output, overwrite_output=True)
        logger.info(f"[MERGE] FFmpeg command: {' '.join(cmd)}")

        # Run the command
        process = subprocess.run(cmd, capture_output=True, text=True)
        if process.returncode != 0:
            logger.error(f"[MERGE] FFmpeg failed: {process.stderr}")
            return False

        # Verify output
        if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
            logger.error(f"[MERGE] Output file is missing or empty: {output_path}")
            return False

        file_size = os.path.getsize(output_path)
        logger.info(f"[MERGE] Successfully merged videos. Output size: {file_size} bytes ({file_size/1024/1024:.2f} MB)")

        # Cleanup temporary looped video files
        temp_files = settings.get('temp_files', [])
        for temp_file in temp_files:
            try:
                if os.path.exists(temp_file):
                    os.remove(temp_file)
                    logger.info(f"[MERGE] Cleaned up temporary file: {os.path.basename(temp_file)}")
            except Exception as e:
                logger.warning(f"[MERGE] Failed to cleanup temp file {temp_file}: {str(e)}")

        return True

    except Exception as e:
        # Cleanup temporary files on error
        temp_files = settings.get('temp_files', [])
        for temp_file in temp_files:
            try:
                if os.path.exists(temp_file):
                    os.remove(temp_file)
                    logger.info(f"[MERGE] Cleaned up temporary file after error: {os.path.basename(temp_file)}")
            except Exception as cleanup_e:
                logger.warning(f"[MERGE] Failed to cleanup temp file after error {temp_file}: {str(cleanup_e)}")

        if isinstance(e, ffmpeg.Error):
            stderr = e.stderr.decode('utf8','ignore') if e.stderr else "No error message"
            logger.error(f"[MERGE] FFmpeg error: {stderr}")
        else:
            logger.error(f"[MERGE] Unexpected error in merge_videos: {str(e)}", exc_info=True)
            return False

def picture_in_picture_videos(video1_path: str, video2_path: str, output_path: str, settings: Dict[str, Any], logger) -> bool:
    """
    Membuat efek Picture-in-Picture dengan menempatkan video kedua sebagai inset di dalam video pertama.

    Args:
        video1_path: Path ke video utama (background)
        video2_path: Path ke video inset
        output_path: Path untuk output video hasil
        settings: Dictionary pengaturan pemrosesan
        logger: Logger instance

    Returns:
        bool: True jika berhasil, False jika gagal
    """
    try:
        logger.info(f"[PIP] Starting Picture-in-Picture: {os.path.basename(video2_path)} inset in {os.path.basename(video1_path)}")

        # Get PIP settings
        pip_position = settings.get('pip_position', 'top-left')
        pip_size_percent = int(settings.get('pip_size_percent', 25))
        pip_margin = int(settings.get('pip_margin', 20))

        # Video role settings
        pip_video_role = settings.get('pip_video_role', 'video1_main')  # 'video1_main' or 'video2_main'

        # Swap videos if video2 should be the main background
        if pip_video_role == 'video2_main':
            logger.info("[PIP] Swapping video roles - Video2 will be background")
            video1_path, video2_path = video2_path, video1_path

        # Get video durations
        duration1 = get_video_duration(video1_path)
        duration2 = get_video_duration(video2_path)
        target_duration = max(duration1, duration2)  # Use the longer duration

        logger.info(f"[PIP] Video durations: Main={duration1:.2f}s, Inset={duration2:.2f}s, Target={target_duration:.2f}s")

        # Check audio availability for both videos
        try:
            probe1 = ffmpeg.probe(video1_path)
            has_audio1 = any(stream.get('codec_type') == 'audio' for stream in probe1.get('streams', []))
        except:
            has_audio1 = False

        try:
            probe2 = ffmpeg.probe(video2_path)
            has_audio2 = any(stream.get('codec_type') == 'audio' for stream in probe2.get('streams', []))
        except:
            has_audio2 = False

        logger.info(f"[PIP] Audio detection: Video1 has audio: {has_audio1}, Video2 has audio: {has_audio2}")

        # Create input streams
        main_video = ffmpeg.input(video1_path)
        inset_video = ffmpeg.input(video2_path)

        # Calculate inset dimensions (25% of main video by default)
        # Get main video dimensions
        try:
            probe = ffmpeg.probe(video1_path)
            main_width = int(probe['streams'][0]['width'])
            main_height = int(probe['streams'][0]['height'])
        except:
            # Default to 1080p if we can't get dimensions
            main_width, main_height = 1920, 1080

        # Calculate inset dimensions based on percentage but ensure minimum usable size
        inset_width = max(160, int(main_width * pip_size_percent / 100))  # Minimum 160px width
        inset_height = max(90, int(main_height * pip_size_percent / 100))   # Minimum 90px height

        # Ensure inset doesn't exceed main video dimensions
        inset_width = min(inset_width, main_width // 2)  # Max half of main video width
        inset_height = min(inset_height, main_height // 2)  # Max half of main video height

        # Calculate position based on pip_position setting with boundary validation
        if pip_position == 'top-left':
            x_pos = max(0, pip_margin)
            y_pos = max(0, pip_margin)
        elif pip_position == 'top-right':
            x_pos = max(0, min(main_width - inset_width, main_width - inset_width - pip_margin))
            y_pos = max(0, pip_margin)
        elif pip_position == 'bottom-left':
            x_pos = max(0, pip_margin)
            y_pos = max(0, min(main_height - inset_height, main_height - inset_height - pip_margin))
        elif pip_position == 'bottom-right':
            x_pos = max(0, min(main_width - inset_width, main_width - inset_width - pip_margin))
            y_pos = max(0, min(main_height - inset_height, main_height - inset_height - pip_margin))
        else:  # center
            x_pos = max(0, (main_width - inset_width) // 2)
            y_pos = max(0, (main_height - inset_height) // 2)

        # Final boundary check to ensure inset is always within main video frame
        x_pos = min(x_pos, main_width - inset_width)
        y_pos = min(y_pos, main_height - inset_height)
        x_pos = max(0, x_pos)
        y_pos = max(0, y_pos)

        logger.info(f"[PIP] Inset dimensions: {inset_width}x{inset_height}, Final Position: ({x_pos}, {y_pos}), Main frame: {main_width}x{main_height}")

        # Handle video looping for different durations
        # Determine which video is main (longer) and which is inset (shorter)
        if duration1 >= duration2:
            # Video1 is longer or equal, use as main background
            main_input = ffmpeg.input(video1_path)
            inset_input = ffmpeg.input(video2_path)

            # For video that's slightly shorter, use setpts to stretch it slightly
            if duration2 < target_duration and (target_duration - duration2) < 1.0:
                # If difference is less than 1 second, stretch the inset video slightly
                logger.info(f"[PIP] Stretching inset video slightly to match duration")
                inset_video_stream = inset_input.video.filter('setpts', expr=f'PTS*{target_duration/duration2}').filter('trim', duration=target_duration)
            else:
                # Loop the inset video to match main video duration
                loop_count = int(target_duration / duration2) + 1
                looped_inset = ffmpeg.input(video2_path, stream_loop=loop_count-1)
                inset_video_stream = looped_inset.video.filter('trim', duration=target_duration).filter('setpts', 'PTS-STARTPTS')

            main_video_stream = main_input.video.filter('trim', duration=target_duration).filter('setpts', 'PTS-STARTPTS')

            # Handle audio looping
            main_audio = None
            inset_audio_looped = None

            if has_audio1:
                main_audio = main_input.audio.filter('atrim', duration=target_duration).filter('asetpts', 'PTS-STARTPTS')
            if has_audio2:
                if duration2 < target_duration and (target_duration - duration2) < 1.0:
                    # Stretch audio slightly for small differences
                    if inset_input is not None:
                        inset_audio_looped = inset_input.audio.filter('atempo', tempo=target_duration/duration2).filter('atrim', duration=target_duration).filter('asetpts', 'PTS-STARTPTS')
                else:
                    # Loop audio for larger differences
                    loop_count = int(target_duration / duration2) + 1
                    inset_audio_looped = ffmpeg.input(video2_path, stream_loop=loop_count-1).audio.filter('atrim', duration=target_duration).filter('asetpts', 'PTS-STARTPTS')
        else:
            # Video2 is longer, swap roles
            main_input = ffmpeg.input(video2_path)
            inset_input = ffmpeg.input(video1_path)

            # For video that's slightly shorter, use setpts to stretch it slightly
            if duration1 < target_duration and (target_duration - duration1) < 1.0:
                # If difference is less than 1 second, stretch the inset video slightly
                logger.info(f"[PIP] Stretching inset video slightly to match duration")
                inset_video_stream = inset_input.video.filter('setpts', expr=f'PTS*{target_duration/duration1}').filter('trim', duration=target_duration)
            else:
                # Loop the inset video (video1) to match main video (video2) duration
                loop_count = int(target_duration / duration1) + 1
                looped_inset = ffmpeg.input(video1_path, stream_loop=loop_count-1)
                inset_video_stream = looped_inset.video.filter('trim', duration=target_duration).setpts('PTS-STARTPTS')

            main_video_stream = main_input.video.filter('trim', duration=target_duration).filter('setpts', 'PTS-STARTPTS')

            # Handle audio looping
            main_audio = None
            inset_audio_looped = None

            if has_audio2:
                main_audio = main_input.audio.filter('atrim', duration=target_duration).filter('asetpts', 'PTS-STARTPTS')
            if has_audio1:
                if duration1 < target_duration and (target_duration - duration1) < 1.0:
                    # Stretch audio slightly for small differences
                    if inset_input is not None:
                        inset_audio_looped = inset_input.audio.filter('atempo', tempo=target_duration/duration1).filter('atrim', duration=target_duration).filter('asetpts', 'PTS-STARTPTS')
                else:
                    # Loop audio for larger differences
                    loop_count = int(target_duration / duration1) + 1
                    inset_audio_looped = ffmpeg.input(video1_path, stream_loop=loop_count-1).audio.filter('atrim', duration=target_duration).filter('asetpts', 'PTS-STARTPTS')

        # Scale inset video while preserving aspect ratio and resolution
        # Use a simpler scale approach for better compatibility
        scaled_inset = inset_video_stream.filter('scale',
            width=inset_width,
            height=inset_height,
            force_original_aspect_ratio='decrease'
        ).filter('pad',
            width=inset_width,
            height=inset_height,
            x='(ow-iw)/2',
            y='(oh-ih)/2 - (oh-ih)*0.15'  # Center-biased dengan offset ke atas untuk menghindari pemotongan muka
        )

        logger.info(f"[PIP] Applied proper aspect ratio scaling for inset video")

        # Create overlay with position
        overlaid = ffmpeg.filter(
            [main_video_stream, scaled_inset],
            'overlay',
            x=x_pos,
            y=y_pos
        )

        # Handle final audio streams - combine main and inset audio if both exist
        final_audio = None

        # Process main video audio
        if 'main_audio' in locals() and main_audio is not None:
            final_audio = main_audio

        # Process inset video audio if it exists and different from main
        if ('inset_audio_looped' in locals() and inset_audio_looped is not None and
            final_audio is not None and 'main_audio' in locals()):
            # Mix main and inset audio
            final_audio = ffmpeg.filter([main_audio, inset_audio_looped], 'amix', inputs=2,
                                      duration='longest', normalize=False)
            logger.info("[PIP] Mixed main and inset audio streams")
        elif ('inset_audio_looped' in locals() and inset_audio_looped is not None):
            final_audio = inset_audio_looped
            logger.info("[PIP] Using only inset audio stream")

        # Build output streams
        output_streams = [overlaid]
        if final_audio is not None:
            output_streams.append(final_audio)
            logger.info("[PIP] Added audio stream to output")

        # Use GPU encoder if available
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
            logger.info(f"[PIP-GPU] Using GPU encoder: {gpu_encoder}")
        else:
            output_kwargs = {
                'vcodec': 'libx264',
                'preset': 'fast',
                'crf': 23,
                'acodec': 'aac',
                'strict': '-2',
                'movflags': '+faststart'
            }
            logger.info("[PIP-GPU] Using CPU encoder: libx264")

        if not (has_audio1 or has_audio2):
            output_kwargs['an'] = None

        # Create output
        output = ffmpeg.output(*output_streams, output_path, **output_kwargs)

        # Compile and run the command
        cmd = ffmpeg.compile(output, overwrite_output=True)
        logger.info(f"[PIP] FFmpeg command: {' '.join(cmd)}")

        # Run the command
        process = subprocess.run(cmd, capture_output=True, text=True)
        if process.returncode != 0:
            logger.error(f"[PIP] FFmpeg failed: {process.stderr}")
            return False

        # Verify output
        if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
            logger.error(f"[PIP] Output file is missing or empty: {output_path}")
            return False

        file_size = os.path.getsize(output_path)
        logger.info(f"[PIP] Successfully created Picture-in-Picture video. Output size: {file_size} bytes ({file_size/1024/1024:.2f} MB)")

        return True

    except Exception as e:
        logger.error(f"[PIP] Error in picture_in_picture_videos: {str(e)}", exc_info=True)
        return False


# Fungsi extract_audio_from_video telah dihapus karena tidak digunakan di tempat lain
