# editor_app/autocaption_services.py
import os
import torch
import warnings
# Try to import whisper libraries - fallback if not available
# Note: whisper_timestamped disabled due to recurring compatibility issues
WHISPER_TIMESTAMPED_AVAILABLE = False

try:
    import whisper
    WHISPER_AVAILABLE = True
    print("OpenAI Whisper berhasil diimpor")
except ImportError as e:
    WHISPER_AVAILABLE = False
    print(f"Gagal mengimpor OpenAI Whisper: {e}")

from typing import Dict, Any, Optional
from .video_processor import detect_gpu_acceleration  # Import GPU detection

# Suppress PyTorch FutureWarning about weights_only in whisper library
warnings.filterwarnings("ignore", message=".*You are using `torch.load` with `weights_only=False`.*", category=FutureWarning)

def _format_time(seconds: float) -> str:
    """Converts seconds to ASS time format (H:MM:SS.cs)"""
    centiseconds = int((seconds - int(seconds)) * 100)
    seconds = int(seconds)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:d}:{minutes:02d}:{seconds:02d}.{centiseconds:02d}"

def _html_to_ass_color(html_color_str: str) -> str:
    """Converts #RRGGBB to &HBBGGRR for ASS styling."""
    if not html_color_str.startswith('#') or len(html_color_str) != 7:
        return '&H00FFFFFF'  # Default to white
    rgb = html_color_str.lstrip('#')
    r, g, b = rgb[0:2], rgb[2:4], rgb[4:6]
    return f"&H00{b.upper()}{g.upper()}{r.upper()}"

def generate_ass_file(
    video_path: str,
    settings: Dict[str, Any],
    task_specific_assets_dir: str,
    logger: Any
) -> Optional[str]:
    """
    Generates an ASS subtitle file from the video's audio, with embedded styling.
    """
    # Handle logger
    if logger is None:
        import logging
        logger = logging.getLogger("autocaption_test")
        logger.setLevel(logging.INFO)
        if not logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
            handler.setFormatter(formatter)
            logger.addHandler(handler)

    if not os.path.exists(video_path):
        logger.error("Autocaption Service: Video file not found.")
        return None

    logger.info("Autocaption Service: Loading audio...")
    try:
        audio = whisper.load_audio(video_path)
        logger.info(f"Autocaption Service: Audio loaded successfully, duration: {len(audio)/16000:.2f} seconds")
    except Exception as e:
        logger.error(f"Autocaption Service: Failed to load audio from {video_path}. Error: {e}")
        logger.error(f"Autocaption Service: File exists: {os.path.exists(video_path)}, size: {os.path.getsize(video_path) if os.path.exists(video_path) else 'N/A'}")
        return None

    logger.info("Autocaption Service: Loading transcription model...")
    try:
        # Detect available GPU acceleration
        gpu_info = detect_gpu_acceleration()
        logger.info(f"Autocaption Service: GPU info: {gpu_info}")

        if gpu_info['cuda_available']:
            device = "cuda"
            logger.info("Autocaption Service: Using CUDA GPU for transcription")
        elif gpu_info['nvenc_available']:
            device = "cuda"  # NVENC indicates CUDA support
            logger.info("Autocaption Service: Using NVENC-compatible GPU for transcription")
        else:
            device = "cpu"
            logger.info("Autocaption Service: Using CPU for transcription (no GPU available)")

        logger.info(f"Autocaption Service: Loading Whisper model 'medium' on {device}...")
        model = whisper.load_model("medium", device=device)
        logger.info("Autocaption Service: Model loaded successfully")
    except Exception as e:
        logger.error(f"Autocaption Service: Failed to load model on {device}. Error: {e}", exc_info=True)

        # Jika CUDA gagal, coba lagi dengan CPU
        if device == "cuda":
            logger.info("Autocaption Service: Retrying model load with CPU due to CUDA error...")
            try:
                model = whisper.load_model("medium", device="cpu")
                logger.info("Autocaption Service: Model loaded successfully on CPU")
            except Exception as cpu_e:
                logger.error(f"Autocaption Service: CPU model load also failed. Error: {cpu_e}", exc_info=True)
                logger.error("Autocaption Service: Attempting fallback to base model on CPU...")
                try:
                    model = whisper.load_model("base", device="cpu")
                    logger.info("Autocaption Service: Base model loaded successfully on CPU")
                except Exception as base_e:
                    logger.error(f"Autocaption Service: Base model also failed. Error: {base_e}", exc_info=True)
                    return None
        else:
            logger.error("Autocaption Service: Attempting fallback to base model...")
            try:
                model = whisper.load_model("base", device=device)
                logger.info(f"Autocaption Service: Base model loaded successfully on {device}")
            except Exception as fallback_e:
                logger.error(f"Autocaption Service: Fallback model also failed. Error: {fallback_e}", exc_info=True)
                return None

    logger.info("Autocaption Service: Starting transcription...")
    try:
        # Use standard whisper only for maximum stability
        logger.info("Autocaption Service: Using standard whisper for maximum stability")
        result = model.transcribe(audio, language="id")
        logger.info(f"Autocaption Service: Standard whisper transcription completed with {len(result.get('segments', []))} segments")

        logger.info(f"Autocaption Service: Transcription result - segments: {len(result.get('segments', []))}")

    except Exception as e:
        logger.error(f"Autocaption Service: Transcription failed with {device}. Error: {e}", exc_info=True)
        logger.error(f"Autocaption Service: Audio length: {len(audio)}, device: {device}")

        # Jika CUDA gagal, coba lagi dengan CPU
        if device == "cuda":
            logger.info("Autocaption Service: Retrying transcription with CPU due to CUDA error...")
            try:
                cpu_model = whisper.load_model("medium", device="cpu")
                result = cpu_model.transcribe(audio, language="id")
                logger.info("Autocaption Service: CPU transcription successful as fallback")
                logger.info(f"Autocaption Service: CPU transcription result - segments: {len(result.get('segments', []))}")
            except Exception as cpu_e:
                logger.error(f"Autocaption Service: CPU fallback also failed. Error: {cpu_e}", exc_info=True)
                logger.error("Autocaption Service: Cannot perform transcription. Check audio file and Whisper installation.")
                return None
        else:
            logger.error("Autocaption Service: Cannot perform transcription. Check audio file and Whisper installation.")
            return None

    logger.info("Autocaption Service: Processing transcription results...")

    all_words = [word for segment in result.get('segments', []) for word in segment.get('words', [])]
    logger.info(f"Autocaption Service: Extracted {len(all_words)} words from transcription")

    if not all_words:
        logger.warning("Autocaption Service: No words transcribed. Checking if result has text...")
        # Try to get text directly from segments if words are not available
        segments = result.get('segments', [])
        if segments:
            logger.info(f"Autocaption Service: Found {len(segments)} segments, but no words. This might be normal for some whisper versions.")
            # Create dummy word entries from segments for compatibility
            all_words = []
            for segment in segments:
                all_words.append({
                    'text': segment.get('text', '').strip(),
                    'start': segment.get('start', 0),
                    'end': segment.get('end', 0)
                })
            logger.info(f"Autocaption Service: Created {len(all_words)} word entries from segments")
        else:
            logger.warning("Autocaption Service: No segments found either. Cannot generate ASS file.")
            return None

    # --- Build ASS Style Header ---
    # Prioritas: font yang dipilih user > default Arial
    user_selected_font = settings.get('caption_font_family', 'Arial')

    # Selalu gunakan font yang dipilih user, fallback ke Arial jika kosong
    if user_selected_font and user_selected_font.strip():
        font_name = user_selected_font.strip()
        logger.info(f"Using user-selected font for ASS: '{font_name}'")
    else:
        font_name = 'Arial'
        logger.info("Using default Arial font for ASS (no user selection)")

    logger.info(f"Building ASS file with font - User selected: '{user_selected_font}', Final font: '{font_name}'")
    font_size = settings.get('caption_font_size', 24)
    primary_color = _html_to_ass_color(settings.get('caption_color', '#FFFFFF'))
    secondary_color = "&H000000FF"  # Biasanya untuk karaoke, tidak digunakan di sini
    outline_color = "&H00000000"  # Warna garis luar default (hitam)
    back_color = "&H00000000"     # Warna latar belakang default (transparan)
    
    alignment = {'bottom': 2, 'center': 5, 'top': 8}.get(settings.get('caption_position', 'bottom'), 2)
    effect = settings.get('caption_effect', 'none')

    # Default style
    border_style = 1  # 1 = Outline + drop shadow
    outline = 2
    shadow = 1

    if effect == 'highlight':
        border_style = 3  # Opaque box for background
        outline = 0
        shadow = 0
        back_color = _html_to_ass_color(settings.get('caption_highlight_color', '#FFFF00'))
    elif effect == 'outline':
        border_style = 1  # Outline + drop shadow
        outline = settings.get('caption_outline_width', 2)
        shadow = 0 # No shadow for a clean outline
        outline_color = _html_to_ass_color(settings.get('caption_outline_color', '#000000'))
        back_color = "&H80000000" # Keep background transparent
    elif effect == 'shadow':
        border_style = 1 # Outline + drop shadow
        shadow = settings.get('caption_shadow_distance', 2)
        outline = 0 # No outline, just shadow
        outline_color = _html_to_ass_color(settings.get('caption_shadow_color', '#000000'))
        back_color = "&H80000000" # Keep background transparent
    else: # none or default
        border_style = 1
        outline = 1
        shadow = 1
        back_color = "&H80000000" # Default semi-transparent background
        outline_color = "&H00000000"

    style_header = f"""
[Script Info]
Title: Generated by Flask Video Editor
ScriptType: v4.00+
WrapStyle: 0
PlayResX: 1920
PlayResY: 1080
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},{primary_color},{secondary_color},{outline_color},{back_color},0,0,0,0,100,100,0,0,{border_style},{outline},{shadow},{alignment},10,10,25,1
"""

    # --- Build Dialogue Events ---
    dialogue_lines = []
    words_per_group = int(settings.get('caption_words_per_group', 3))
    silence_threshold = float(settings.get('caption_silence_threshold', 0.5)) # seconds
    
    if not all_words:
        logger.warning("No words returned from transcription.")
    else:
        current_line_words = []
        line_start_time = all_words[0]['start']

        for i, word in enumerate(all_words):
            is_new_line = False
            if not current_line_words:
                line_start_time = word['start']

            current_line_words.append(word)

            # 1. Group by word count
            if len(current_line_words) >= words_per_group:
                is_new_line = True

            # 2. Group by silence
            if i + 1 < len(all_words):
                next_word = all_words[i+1]
                silence_duration = next_word['start'] - word['end']
                if silence_duration > silence_threshold:
                    is_new_line = True
            else: # Last word
                is_new_line = True

            if is_new_line:
                # Introduce a small, adjustable offset to correct potential sync issues.
                # A negative value makes subtitles appear earlier.
                time_offset_seconds = -0.1 
                
                start_time_adjusted = max(0, line_start_time + time_offset_seconds)
                end_time_adjusted = max(0, word['end'] + time_offset_seconds)

                start_time = _format_time(start_time_adjusted)
                end_time = _format_time(end_time_adjusted)
                text = " ".join([w['text'].strip() for w in current_line_words])
                text = text.replace('\n', ' ').strip()
                
                dialogue_line = f"Dialogue: 0,{start_time},{end_time},Default,,0,0,0,,{text}"
                dialogue_lines.append(dialogue_line)
                current_line_words = []

    if not dialogue_lines:
        logger.warning("No dialogue lines generated.")
        return None

    logger.info(f"Autocaption Service: Generated {len(dialogue_lines)} dialogue lines")

    if not dialogue_lines:
        logger.warning("Autocaption Service: No dialogue lines generated. Creating minimal ASS file...")
        # Create minimal ASS file to prevent errors
        dialogue_lines = ["Dialogue: 0,0:00:00.00,0:00:05.00,Default,,0,0,0,,No speech detected"]

    ass_content = style_header.strip() + "\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n" + "\n".join(dialogue_lines)

    logger.info(f"Autocaption Service: Final ASS content length: {len(ass_content)} characters")

    ass_filename = f"autocaption_{os.path.basename(video_path)}.ass"
    ass_path = os.path.join(task_specific_assets_dir, ass_filename)

    logger.info(f"Autocaption Service: Writing ASS file to: {ass_path}")

    try:
        # Ensure directory exists
        os.makedirs(task_specific_assets_dir, exist_ok=True)

        with open(ass_path, 'w', encoding='utf-8') as f:
            f.write(ass_content)

        # Verify file was written correctly
        if os.path.exists(ass_path):
            file_size = os.path.getsize(ass_path)
            logger.info(f"Autocaption Service: ASS file written successfully - size: {file_size} bytes")

            # Validate ASS file content
            with open(ass_path, 'r', encoding='utf-8') as f:
                content = f.read()
                if len(content) == len(ass_content):
                    logger.info("Autocaption Service: ASS file content verified successfully")
                else:
                    logger.error(f"Autocaption Service: ASS file content mismatch - expected {len(ass_content)}, got {len(content)}")

            return ass_path
        else:
            logger.error("Autocaption Service: ASS file was not created")
            return None

    except IOError as e:
        logger.error(f"Autocaption Service: Failed to write ASS file to {ass_path}. Error: {e}")
        return None
    except Exception as e:
        logger.error(f"Autocaption Service: Unexpected error writing ASS file: {e}")
        return None


def transcribe_audio_to_text(
    video_path: str,
    logger: Any
) -> Optional[str]:
    """
    Transcribes audio from video file to plain text using Whisper.
    Returns the full transcribed text, or None if transcription failed.
    """
    # Handle logger
    if logger is None:
        import logging
        logger = logging.getLogger("transcribe_test")
        logger.setLevel(logging.INFO)
        if not logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
            handler.setFormatter(formatter)
            logger.addHandler(handler)

    if not os.path.exists(video_path):
        logger.error("Transcribe Service: Video file not found.")
        return None

    logger.info("Transcribe Service: Loading audio...")
    try:
        audio = whisper.load_audio(video_path)
    except Exception as e:
        logger.error(f"Transcribe Service: Failed to load audio. Error: {e}")
        return None

    # Detect available GPU acceleration
    gpu_info = detect_gpu_acceleration()
    if gpu_info['cuda_available'] and torch.cuda.is_available():
        device = "cuda"
        logger.info("Transcribe Service: Using CUDA GPU for transcription")
    else:
        device = "cpu"
        logger.info("Transcribe Service: Using CPU for transcription (CUDA not available)")

    # Use standard whisper directly for maximum stability
    logger.info("Transcribe Service: Using standard whisper for maximum stability")

    full_text = None

    # Check if whisper is available first
    if not WHISPER_AVAILABLE:
        logger.error("Transcribe Service: OpenAI Whisper tidak tersedia. Pastikan sudah menginstall dengan: pip install openai-whisper")
        return None

    # Method 1: Try medium model first
    try:
        logger.info("Transcribe Service: Trying whisper with medium model...")
        model_medium = whisper.load_model("medium", device=device)
        result_medium = model_medium.transcribe(audio, language="id")
        full_text = result_medium.get('text', '').strip()
        logger.info("Transcribe Service: medium whisper model succeeded")
    except Exception as e:
        logger.warning(f"Transcribe Service: medium whisper model failed: {e}")

    # Method 2: Try base model if medium failed
    if (full_text is None or not full_text.strip()):
        try:
            logger.info("Transcribe Service: Trying whisper with base model...")
            model_base = whisper.load_model("base", device=device)
            result_base = model_base.transcribe(audio, language="id")
            full_text = result_base.get('text', '').strip()
            logger.info("Transcribe Service: base whisper model succeeded")
        except Exception as e:
            logger.error(f"Transcribe Service: All transcription methods failed. Last error: {e}")
            logger.error("Transcribe Service: Pastikan file audio valid dan Whisper sudah terinstall dengan benar.")
            return None

    if not full_text or not full_text.strip():
        logger.warning("No text transcribed from audio.")
        return None

    logger.info(f"Transcribe Service: Successfully extracted {len(full_text)} characters of text.")
    return full_text


def translate_ass_file(
    ass_path: str,
    target_language: str,
    task_specific_assets_dir: str,
    logger
) -> Optional[str]:
    """
    Translates the text content of an ASS subtitle file to the target language.

    Args:
        ass_path: Path to the input ASS file
        target_language: Target language code (e.g., 'en' for English)
        task_specific_assets_dir: Directory to save the translated ASS file
        logger: Logger instance

    Returns:
        Path to the translated ASS file, or None if translation failed
    """
    if not os.path.exists(ass_path):
        logger.error(f"Translate ASS Service: ASS file not found: {ass_path}")
        return None

    logger.info(f"Translate ASS Service: Reading ASS file: {ass_path}")

    try:
        # Read the ASS file
        with open(ass_path, 'r', encoding='utf-8') as f:
            ass_content = f.read()

        # Extract dialogue lines
        lines = ass_content.split('\n')
        dialogue_lines = []
        header_lines = []

        in_events_section = False
        for line in lines:
            if line.startswith('[Events]'):
                in_events_section = True
                header_lines.append(line)
            elif in_events_section and line.startswith('Dialogue:'):
                dialogue_lines.append(line)
            elif not in_events_section:
                header_lines.append(line)

        if not dialogue_lines:
            logger.warning("No dialogue lines found in ASS file.")
            return None

        # Extract text from dialogue lines
        original_texts = []
        dialogue_parts = []
        for line in dialogue_lines:
            # Format: Dialogue: 0,start,end,Style,Name,MarginL,MarginR,MarginV,Effect,Text
            parts = line.split(',', 9)
            if len(parts) >= 10:
                text = parts[9].strip()
                original_texts.append(text)
                dialogue_parts.append(parts)

        if not original_texts:
            logger.warning("No text extracted from dialogue lines.")
            return None

        logger.info(f"Translate ASS Service: Found {len(original_texts)} text segments to translate")

        # Use Gemini to translate the texts
        full_text = '\n'.join(original_texts)
        logger.info("Translate ASS Service: Sending text to Gemini for translation...")

        # Get Gemini model
        from .gemini_services import get_gemini_model
        model = get_gemini_model()
        if not model:
            logger.error("Translate ASS Service: Gemini API not configured")
            return None

        # Create translation prompt
        language_names = {
            'en': 'English',
            'es': 'Spanish',
            'fr': 'French',
            'de': 'German',
            'ja': 'Japanese',
            'ko': 'Korean',
            'zh': 'Chinese',
            'ar': 'Arabic',
            'pt': 'Portuguese',
            'ru': 'Russian',
            'hi': 'Hindi'
        }

        target_lang_name = language_names.get(target_language, target_language)

        prompt = f"""
        Translate the following Indonesian subtitle text to {target_lang_name}.
        Maintain the natural flow and timing of the subtitles.
        Keep the translation concise and appropriate for subtitles.
        Return only the translated text, with each subtitle line separated by a newline.

        Original text:
        {full_text}
        """

        response = model.generate_content(prompt)

        if not response.parts:
            logger.error("Translate ASS Service: No response from Gemini API")
            return None

        translated_text = response.text.strip()
        translated_lines = translated_text.split('\n')

        # Ensure we have the same number of translated lines
        if len(translated_lines) != len(original_texts):
            logger.warning(f"Translate ASS Service: Number of translated lines ({len(translated_lines)}) doesn't match original ({len(original_texts)})")
            # Try to match by splitting differently or use original if needed
            if len(translated_lines) < len(original_texts):
                translated_lines.extend([''] * (len(original_texts) - len(translated_lines)))
            else:
                translated_lines = translated_lines[:len(original_texts)]

        logger.info("Translate ASS Service: Translation completed. Creating translated ASS file...")

        # Create translated ASS file
        translated_dialogue_lines = []
        for i, parts in enumerate(dialogue_parts):
            if i < len(translated_lines):
                # Replace the text part with translated text
                parts[9] = translated_lines[i]
                translated_line = ','.join(parts)
                translated_dialogue_lines.append(translated_line)

        # Build new ASS content
        translated_ass_content = '\n'.join(header_lines) + '\n' + '\n'.join(translated_dialogue_lines)

        # Save translated ASS file
        base_filename = os.path.basename(ass_path)
        name_without_ext = os.path.splitext(base_filename)[0]
        translated_filename = f"{name_without_ext}_translated_{target_language}.ass"
        translated_ass_path = os.path.join(task_specific_assets_dir, translated_filename)

        with open(translated_ass_path, 'w', encoding='utf-8') as f:
            f.write(translated_ass_content)

        logger.info(f"Translate ASS Service: Successfully created translated ASS file: {translated_ass_path}")
        return translated_ass_path

    except Exception as e:
        logger.error(f"Translate ASS Service: Translation failed. Error: {e}", exc_info=True)
        return None
