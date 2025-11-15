# editor_app/tts_services.py
import os
import uuid
import sys
import torch
import torchaudio
import numpy as np
from flask import current_app, flash
import soundfile as sf
from .models import db, SharedMedia
import subprocess
try:
    from g2p_id import G2P
    from g2p_id.g2p import Predictor
    # Monkey patch Predictor to fix ONNX input dtype issue
    _original_predict = Predictor.predict
except ImportError:
    G2P = None
    Predictor = None

if Predictor is not None:
    def _patched_predict(self, word: str) -> str:
        """
        Patched predict method to ensure ONNX input dtype issue.
        """
        text = [self.vocab.index(c) if c != "e" else self.mask_token_id for c in word]
        text.extend([0] * (32 - len(text)))  # Pad to 32 tokens
        input_1 = np.array([text], dtype=np.int64)
        (predictions,) = self.session.run(None, {"input_1": input_1})

        # find masked idx token
        _, masked_index = np.where(input_1 == self.mask_token_id)

        # get prediction at those masked index only
        mask_prediction = predictions[0][masked_index]
        predicted_ids = np.argmax(mask_prediction, axis=1)

        # replace mask with predicted token
        for i, idx in enumerate(masked_index):
            text[idx] = predicted_ids[i]

        return "".join([self.vocab[i] for i in text if i != 0])

    Predictor.predict = _patched_predict

try:
    from TTS.api import TTS
    # Monkey patch TTS _check_arguments to handle missing attributes
    original_check_arguments = TTS._check_arguments
    def patched_check_arguments(self, speaker=None, language=None, speaker_wav=None, emotion=None, speed=None, **kwargs):
        """Check if the arguments are valid for the model."""
        # check for the coqui tts models
        is_multi_speaker = getattr(self, 'is_multi_speaker', True)  # Default to True for our model
        is_multi_lingual = getattr(self, 'is_multi_lingual', False)  # Default to False for our model

        if is_multi_speaker and (speaker is None and speaker_wav is None):
            raise ValueError("Model is multi-speaker but no `speaker` is provided.")
        if is_multi_lingual and language is None:
            raise ValueError("Model is multi-lingual but no `language` is provided.")
        if not is_multi_speaker and speaker is not None and "voice_dir" not in kwargs:
            raise ValueError("Model is not multi-speaker but `speaker` is provided.")
        if not is_multi_lingual and language is not None:
            raise ValueError("Model is not multi-lingual but `language` is provided.")
        if not emotion is None and not speed is None:
            raise ValueError("Emotion and speed can only be used with Coqui Studio models. Which is discontinued.")

    TTS._check_arguments = patched_check_arguments
except ImportError:
    TTS = None

# --- TTS Model Loading ---
tts_model = None
g2p = None
supported_languages = {
    "id": "Indonesian",
    "eng": "English",
    "jpn": "Japanese",
    "kor": "Korean",
}

def initialize_tts_model(language_code: str = "id"):
    """Initializes the TTS model and G2P for a given language."""
    global tts_model, g2p

    # Initialize G2P
    if g2p is None and G2P is not None:
        try:
            g2p = G2P()
            current_app.logger.info("G2P initialized successfully.")
        except Exception as e:
            current_app.logger.error(f"Failed to initialize G2P: {e}", exc_info=True)
            g2p = None

    # Initialize TTS if available
    if tts_model is None and TTS is not None:
        try:
            # Path to model files
            model_dir = os.path.join(current_app.static_folder, 'tts_models')
            model_path = os.path.join(model_dir, 'checkpoint_1260000-inference.pth')
            config_path = os.path.join(model_dir, 'config.json')

            if not os.path.exists(model_path) or not os.path.exists(config_path):
                current_app.logger.warning(f"TTS model files not found in {model_dir}, falling back to subprocess method")
                tts_model = "subprocess"  # Use subprocess fallback
            else:
                current_app.logger.info(f"Initializing TTS model from: {model_path}")
                tts_model = TTS(model_path=model_path, config_path=config_path)
                current_app.logger.info("TTS model initialized successfully.")
        except Exception as e:
            current_app.logger.error(f"Failed to initialize TTS model: {e}, falling back to subprocess method", exc_info=True)
            tts_model = "subprocess"  # Use subprocess fallback

# --- Language and Voice Functions ---
def get_supported_languages():
    """Returns a list of supported languages."""
    return [{'code': code, 'name': name} for code, name in supported_languages.items()]

def list_available_voices(language_code: str):
    """Returns available voices for the selected language."""
    if language_code not in supported_languages:
        return []

    base_sample_rate = 16000  # Default sample rate for TTS model

    # Special handling for Indonesian - use actual speaker IDs from TTS model
    if language_code == "id":
        return [
            {
                'name': 'id-wibowo',
                'display_name': 'Wibowo - Suara Jantan Berwibawa',
                'gender': 'Male',
                'sample_rate': base_sample_rate,
                'description': 'Suara pria yang kuat dan berwibawa',
                'speaker_idx': 'wibowo'
            },
            {
                'name': 'id-ardi',
                'display_name': 'Ardi - Suara Lembut dan Hangat',
                'gender': 'Male',
                'sample_rate': base_sample_rate,
                'description': 'Suara pria yang lembut dan approachable',
                'speaker_idx': 'ardi'
            },
            {
                'name': 'id-gadis',
                'display_name': 'Gadis - Suara Perempuan Merdu',
                'gender': 'Female',
                'sample_rate': base_sample_rate,
                'description': 'Suara wanita yang merdu dan menarik',
                'speaker_idx': 'gadis'
            },
            {
                'name': 'id-juminten',
                'display_name': 'Juminten - Suara Perempuan Jawa',
                'gender': 'Female',
                'sample_rate': base_sample_rate,
                'description': 'Suara wanita khas Jawa (bahasa Jawa)',
                'speaker_idx': 'JV-00264'
            },
            {
                'name': 'id-asep',
                'display_name': 'Asep - Suara Lelaki Sunda',
                'gender': 'Male',
                'sample_rate': base_sample_rate,
                'description': 'Suara pria khas Sunda (bahasa Sunda)',
                'speaker_idx': 'SU-00060'
            }
        ]

    # Default single voice for other languages (fallback to basic TTS)
    return [{
        'name': f'{language_code}-default',
        'display_name': f'Default Voice ({supported_languages[language_code]})',
        'gender': 'Neutral',
        'sample_rate': base_sample_rate,
    }]

# --- Speech Synthesis Functions ---
def synthesize_speech(text: str, voice_name: str, language_code: str) -> str | None:
    """
    Synthesizes text to speech using the TTS system and saves it as a WAV file.
    Uses different speaker IDs for Indonesian voices.
    Returns the path to the generated audio file, or None on failure.
    """
    global tts_model, g2p

    if g2p is None and tts_model is None:
        initialize_tts_model(language_code)
        if g2p is None and tts_model is None:
            flash(f"TTS service for {supported_languages.get(language_code, language_code)} is not initialized.", "error")
            return None

    try:
        # Get speaker_idx from voice options
        voices = list_available_voices(language_code)
        voice_info = next((v for v in voices if v['name'] == voice_name), None)

        if not voice_info:
            flash(f"Voice {voice_name} not found.", "error")
            return None

        speaker_idx = voice_info.get('speaker_idx', 'ardi')  # Default to ardi

        temp_audio_dir = os.path.join(current_app.instance_path, 'temp_tts_audio')
        os.makedirs(temp_audio_dir, exist_ok=True)

        # Convert text using G2P for Indonesian
        if language_code == "id" and g2p is not None:
            text_to_synthesize = g2p(text)
        else:
            text_to_synthesize = text

        # Generate TTS audio
        output_filename = f"tts_{uuid.uuid4().hex}.wav"
        output_path = os.path.join(temp_audio_dir, output_filename)

        current_app.logger.info(f"Generating TTS with speaker: {speaker_idx}")

        # Try TTS API first, fallback to subprocess
        if tts_model is not None and tts_model != "subprocess":
            # Debug TTS object attributes
            current_app.logger.info(f"TTS object attributes: is_multi_speaker={getattr(tts_model, 'is_multi_speaker', 'NOT_SET')}, is_multi_lingual={getattr(tts_model, 'is_multi_lingual', 'NOT_SET')}")
            # Use TTS API
            try:
                tts_model.tts_to_file(text=text_to_synthesize, speaker=speaker_idx, file_path=output_path)
                current_app.logger.info(f"Generated TTS audio file via API: {output_path}")
                return output_path
            except Exception as api_error:
                current_app.logger.warning(f"TTS API failed, trying subprocess: {api_error}")
                tts_model = "subprocess"  # Fallback to subprocess

        # Fallback to subprocess method using a custom TTS script
        model_dir = os.path.join(current_app.static_folder, 'tts_models')
        model_path = os.path.join(model_dir, 'checkpoint_1260000-inference.pth')
        config_path = os.path.join(model_dir, 'config.json')

        if not os.path.exists(model_path) or not os.path.exists(config_path):
            current_app.logger.error(f"TTS model files not found in {model_dir}")
            flash("TTS model files not found.", "error")
            return None

        # Create a temporary Python script for TTS
        tts_script_path = os.path.join(temp_audio_dir, f"tts_script_{uuid.uuid4().hex}.py")

        # Create TTS script content
        script_imports = "import sys\nimport os\n"
        script_setup = f"sys.path.insert(0, r'{current_app.root_path}')\n"
        script_debug = "print(f'DEBUG: sys.executable in subprocess: {sys.executable}')\n" \
                       "print(f'DEBUG: sys.path in subprocess: {sys.path}')\n"
        script_try = """
try:
    import sys
    import io

    # Redirect stdout to avoid encoding issues with Unicode characters in TTS output
    sys.stdout = io.StringIO()

    from TTS.api import TTS

    # Monkey patch TTS _check_arguments to handle missing attributes
    original_check_arguments = TTS._check_arguments
    def patched_check_arguments(self, speaker=None, language=None, speaker_wav=None, emotion=None, speed=None, **kwargs):
        \"\"\"Check if the arguments are valid for the model.\"\"\"
        # check for the coqui tts models
        is_multi_speaker = getattr(self, 'is_multi_speaker', True)  # Default to True for our model
        is_multi_lingual = getattr(self, 'is_multi_lingual', False)  # Default to False for our model

        if is_multi_speaker and (speaker is None and speaker_wav is None):
            raise ValueError("Model is multi-speaker but no `speaker` is provided.")
        if is_multi_lingual and language is None:
            raise ValueError("Model is multi-lingual but no `language` is provided.")
        if not is_multi_speaker and speaker is not None and "voice_dir" not in kwargs:
            raise ValueError("Model is not multi-speaker but `speaker` is provided.")
        if not is_multi_lingual and language is not None:
            raise ValueError("Model is not multi-lingual but `language` is provided.")
        if emotion is not None and speed is not None:
            raise ValueError("Emotion and speed can only be used with Coqui Studio models. Which is discontinued.")

    TTS._check_arguments = patched_check_arguments

    model_path = r'""" + model_path + """'
    config_path = r'""" + config_path + """'
    text = r'''""" + text_to_synthesize.replace("'", "\\'") + """'''
    speaker_idx = '""" + speaker_idx + """'
    output_path = r'""" + output_path + """'

    # Initialize TTS
    tts = TTS(model_path=model_path, config_path=config_path)

    # Generate audio
    tts.tts_to_file(text=text, speaker=speaker_idx, file_path=output_path)

    print("SUCCESS")

except Exception as e:
    print(f"ERROR: {e}")
    import traceback
    traceback.print_exc()
    exit(1)
"""

        tts_script_content = script_imports + script_setup + script_try

        try:
            with open(tts_script_path, 'w', encoding='utf-8') as f:
                f.write(tts_script_content)

            # Run the TTS script
            venv_activate_script = os.path.join(os.path.dirname(current_app.config['PYTHON_EXECUTABLE']), 'activate')
            if os.name == 'nt': # For Windows
                command = f'"{venv_activate_script}" && "{current_app.config["PYTHON_EXECUTABLE"]}" "{tts_script_path}"'
                result = subprocess.run(command, capture_output=True, text=True, shell=True, cwd=os.getcwd())
            else: # For Linux/macOS
                command = f'. "{venv_activate_script}" && "{current_app.config["PYTHON_EXECUTABLE"]}" "{tts_script_path}"'
                result = subprocess.run(command, capture_output=True, text=True, shell=True, executable='/bin/bash', cwd=os.getcwd())

            if result.returncode != 0 or "ERROR:" in result.stdout:
                current_app.logger.error(f"TTS script failed: {result.stdout} {result.stderr}")
                flash("Failed to generate speech.", "error")
                return None

            current_app.logger.info(f"Generated TTS audio file via subprocess script: {output_path}")
            return output_path

        except Exception as e:
            current_app.logger.error(f"Failed to create/run TTS script: {e}")
            flash("Failed to generate speech.", "error")
            return None
        finally:
            # Clean up the temporary script in all cases
            if os.path.exists(tts_script_path):
                try:
                    os.remove(tts_script_path)
                except OSError as e:
                    current_app.logger.error(f"Error cleaning up TTS script {tts_script_path}: {e}")

    except Exception as e:
        current_app.logger.error(f"Failed to synthesize speech: {e}", exc_info=True)
        return None

def synthesize_and_combine_speech(texts: list, voice_name: str, language_code: str) -> dict:
    """
    Generates multiple TTS files and combines them into a single file using ffmpeg.
    Returns a dictionary with the final file details or an error.
    """
    logger = current_app.logger
    temp_files = []
    
    try:
        ffmpeg_path = current_app.config.get('FFMPEG_PATH')
        if not ffmpeg_path or not os.path.exists(ffmpeg_path):
            logger.error(f"FFmpeg executable not found at {ffmpeg_path}. Please ensure it's correctly configured.")
            return {'error': 'FFmpeg executable not found. Cannot combine audio files.'}

        logger.info(f"Starting TTS combination process for {len(texts)} text chunks.")
        for i, text_chunk in enumerate(texts):
            logger.info(f"Synthesizing chunk {i+1}/{len(texts)}...")
            temp_path = synthesize_speech(text=text_chunk, voice_name=voice_name, language_code=language_code)
            if not temp_path:
                raise Exception(f"Failed to synthesize chunk {i+1}.")
            temp_files.append(temp_path)

        if not temp_files:
            logger.error("TTS combination failed: No individual audio files were generated.")
            return {'error': 'No audio files were generated.'}

        logger.info("All audio chunks synthesized successfully. Preparing to combine.")
        temp_dir = os.path.dirname(temp_files[0])
        list_path = os.path.join(temp_dir, f"concat_{uuid.uuid4().hex}.txt")
        with open(list_path, 'w') as f:
            for temp_file in temp_files:
                safe_path = os.path.abspath(temp_file).replace('\\', '/')
                f.write(f"file '{safe_path}'\n")
        
        shared_audio_folder = os.path.join(current_app.config['SHARED_MEDIA_FOLDER'], 'audio')
        os.makedirs(shared_audio_folder, exist_ok=True)
        combined_filename = f"tts_combined_{uuid.uuid4().hex[:12]}.mp3"
        combined_filepath = os.path.join(shared_audio_folder, combined_filename)
        
        # Gunakan ffmpeg_path yang sudah diverifikasi dari config
        command = [
            ffmpeg_path, # Sudah diambil dari config dan diverifikasi di awal fungsi
            '-f', 'concat',
            '-safe', '0',
            '-i', list_path,
            '-c:a', 'libmp3lame',
            '-q:a', '2',
            combined_filepath
        ]
        
        logger.info("--- FFMPEG COMMAND ---")
        logger.info(' '.join(command))
        logger.info("----------------------")
        
        result = subprocess.run(command, capture_output=True, text=True, check=True)
        
        logger.info("ffmpeg process completed successfully.")
        if result.stdout:
            logger.info(f"ffmpeg stdout: {result.stdout}")
        if result.stderr:
            logger.info(f"ffmpeg stderr: {result.stderr}")

        display_name = f"TTS Gabungan: \"{texts[0][:25]}...\" ({len(texts)} bagian)"
        new_media = SharedMedia(
            media_type='audio',
            display_name=display_name,
            filename=combined_filename,
            is_verified=True,
            is_manual_entry=True,
            description=f"Generated via combined TTS with voice: {voice_name}"
        )
        db.session.add(new_media)
        db.session.commit()

        return {
            'id': new_media.id,
            'filename': combined_filename,
            'display_name': display_name
        }

    except subprocess.CalledProcessError as e:
        logger.error(f"ffmpeg concatenation failed. Return code: {e.returncode}")
        logger.error(f"ffmpeg stderr: {e.stderr}")
        return {'error': 'Failed to combine audio files.'}
    except Exception as e:
        logger.error(f"An error occurred during TTS combination: {e}", exc_info=True)
        db.session.rollback()
        return {'error': 'An unexpected error occurred.'}
    finally:
        for temp_file in temp_files:
            try:
                os.remove(temp_file)
            except OSError:
                pass
        if 'list_path' in locals() and os.path.exists(list_path):
            try:
                os.remove(list_path)
            except OSError:
                pass
