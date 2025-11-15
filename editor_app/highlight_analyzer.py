# editor_app/highlight_analyzer.py
import os
import cv2
import librosa
import numpy as np
from typing import List, Dict, Any, Optional, Tuple 
import math

# --- Impor Pustaka Opsional & Penanganan Error ---
try:
    from sentence_transformers import SentenceTransformer, util as sentence_util
    SENTENCE_TRANSFORMERS_AVAILABLE = True
except ImportError:
    SentenceTransformer, sentence_util = None, None
    SENTENCE_TRANSFORMERS_AVAILABLE = False

try:
    import face_recognition
    # Dlib adalah dependensi dari face_recognition
    import dlib
    FACE_RECOGNITION_AVAILABLE = True
    DLIB_HAS_CUDA = hasattr(dlib, 'DLIB_USE_CUDA') and dlib.DLIB_USE_CUDA
except ImportError:
    face_recognition, dlib = None, None
    FACE_RECOGNITION_AVAILABLE = False
    DLIB_HAS_CUDA = False

try:
    import yake
    YAKE_AVAILABLE = True
except ImportError:
    yake = None
    YAKE_AVAILABLE = False

# --- Konfigurasi Model ---
TEXT_SIMILARITY_MODEL_NAME = os.environ.get('SENTENCE_TRANSFORMER_MODEL', 'all-MiniLM-L6-v2')


class HighlightAnalyzer:
    def __init__(self, video_path: str, transcript_segments: Optional[List[Dict[str, Any]]] = None, logger=None):
        self.logger = logger or self._get_dummy_logger()
        self.logger.info(f"--- [HighlightAnalyzer INIT] For video: {os.path.basename(video_path)} ---")

        if not os.path.exists(video_path):
            raise FileNotFoundError(f"Video file not found for HighlightAnalyzer: {video_path}")
        self.video_path = video_path
        
        self.transcript_segments = transcript_segments if transcript_segments else []
        if not self.transcript_segments:
            self.logger.info("No transcript segments provided. Text-based highlight analysis will be skipped.")
        
        self.video_duration_seconds = self._get_video_duration()
        if self.video_duration_seconds <= 0:
            self.logger.warning("Video duration is zero or negative. Highlight scores will not be calculated.")
            self.frame_scores = np.array([])
        else:
            # Array untuk menyimpan skor "ketertarikan" per detik video
            self.frame_scores = np.zeros(int(math.ceil(self.video_duration_seconds))) 

        self.text_similarity_model = self._load_text_model()
        self._log_dependencies_status()

    def _get_dummy_logger(self):
        class DummyLogger:
            def info(self, msg): print(f"INFO: {msg}")
            def warning(self, msg): print(f"WARNING: {msg}")
            def error(self, msg, **kwargs): print(f"ERROR: {msg}")
            def debug(self, msg): print(f"DEBUG: {msg}")
        return DummyLogger()

    def _log_dependencies_status(self):
        self.logger.info(f"SentenceTransformers status: {'AVAILABLE' if SENTENCE_TRANSFORMERS_AVAILABLE else 'NOT AVAILABLE'}")
        self.logger.info(f"face_recognition/dlib status: {'AVAILABLE' if FACE_RECOGNITION_AVAILABLE else 'NOT AVAILABLE'}")
        if FACE_RECOGNITION_AVAILABLE:
            self.logger.info(f"dlib CUDA support: {'ENABLED' if DLIB_HAS_CUDA else 'DISABLED'}")
        self.logger.info(f"YAKE (keyword extraction) status: {'AVAILABLE' if YAKE_AVAILABLE else 'NOT AVAILABLE'}")

    def _load_text_model(self):
        if not SENTENCE_TRANSFORMERS_AVAILABLE: return None
        try:
            self.logger.info(f"Loading SentenceTransformer model: '{TEXT_SIMILARITY_MODEL_NAME}'...")
            return SentenceTransformer(TEXT_SIMILARITY_MODEL_NAME)
        except Exception as e:
            self.logger.error(f"Failed to load SentenceTransformer model: {e}. Text analysis will be skipped.", exc_info=True)
            return None

    def _get_video_duration(self) -> float:
        try:
            cap = cv2.VideoCapture(self.video_path)
            if not cap.isOpened():
                self.logger.error(f"OpenCV could not open video '{os.path.basename(self.video_path)}' to get duration.")
                return 0.0
            fps = cap.get(cv2.CAP_PROP_FPS)
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            cap.release()
            return (frame_count / fps) if fps > 0 else 0.0
        except Exception as e:
            self.logger.error(f"Error getting video duration via OpenCV: {e}", exc_info=True)
            return 0.0

    def _analyze_audio_features(self, weight: float = 0.7):
        if self.video_duration_seconds <= 0: return
        self.logger.info(f"Analyzing audio features with weight: {weight}...")
        try:
            # Ekstrak audio dari video menggunakan ffmpeg terlebih dahulu
            import tempfile
            import subprocess
            import os
            import sys
            import gc  # Untuk garbage collection
            
            # Batasi durasi audio yang diproses
            max_audio_duration = min(120, self.video_duration_seconds)  # Maksimal 2 menit
            self.logger.info(f"Limiting audio analysis to first {max_audio_duration} seconds")
            
            # Tentukan path lengkap ke ffmpeg.exe
            project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
            ffmpeg_path = os.path.join(project_root, "ffmpeg.exe")
            if not os.path.exists(ffmpeg_path):
                # Coba cari di direktori kerja saat ini
                current_dir_ffmpeg = os.path.join(os.getcwd(), "ffmpeg.exe")
                if os.path.exists(current_dir_ffmpeg):
                    ffmpeg_path = current_dir_ffmpeg
                else:
                    ffmpeg_path = "ffmpeg"  # Fallback ke nama program saja jika file tidak ditemukan
            
            self.logger.info(f"Using ffmpeg path: {ffmpeg_path}")
            
            # Buat file temporary untuk audio
            temp_dir = tempfile.gettempdir()
            temp_audio_path = os.path.join(temp_dir, f"temp_audio_{os.getpid()}_{id(self)}.wav")
            self.logger.info(f"Temporary audio file path: {temp_audio_path}")
            
            audio_extracted = False
            y, sr = None, None
            
            try:
                # Gunakan ffmpeg untuk mengekstrak audio dari video dengan downsampling
                ffmpeg_cmd = [
                    ffmpeg_path, '-y', '-i', self.video_path,
                    '-vn', '-acodec', 'pcm_s16le',
                    '-ar', '22050',  # Turunkan sample rate
                    '-ac', '1',      # Mono audio
                    '-t', str(max_audio_duration),
                    temp_audio_path
                ]
                
                self.logger.info(f"Extracting audio using ffmpeg: {' '.join(ffmpeg_cmd)}")
                result = subprocess.run(ffmpeg_cmd, capture_output=True, text=True)
                
                if result.returncode != 0:
                    self.logger.error(f"FFmpeg extraction failed: {result.stderr}")
                    raise Exception(f"FFmpeg extraction failed: {result.stderr}")
                
                if os.path.exists(temp_audio_path) and os.path.getsize(temp_audio_path) > 0:
                    # Sekarang load audio dari file temporary menggunakan soundfile
                    import soundfile as sf
                    self.logger.info(f"Loading audio from temporary file using soundfile")
                    y, sr = sf.read(temp_audio_path)
                    audio_extracted = True
                else:
                    self.logger.error(f"Temporary audio file not created or empty: {temp_audio_path}")
                    raise Exception("Temporary audio file not created or empty")
            except Exception as e:
                self.logger.error(f"Failed to extract audio using ffmpeg: {e}", exc_info=True)
                # Jika gagal, coba metode alternatif
                try:
                    if os.path.exists(temp_audio_path):
                        os.remove(temp_audio_path)
                        self.logger.info(f"Removed failed temporary audio file")
                except:
                    pass
                
                self.logger.warning("Trying alternative audio extraction method...")
                try:
                    # Gunakan librosa dengan parameter yang lebih efisien
                    self.logger.info("Using librosa with optimized parameters")
                    y, sr = librosa.load(
                        self.video_path,
                        sr=22050,  # Sample rate lebih rendah
                        mono=True,  # Mono audio
                        duration=max_audio_duration,
                        res_type='kaiser_fast'  # Algoritma resampling yang lebih cepat
                    )
                    audio_extracted = True
                except Exception as e2:
                    self.logger.error(f"Alternative method also failed: {e2}", exc_info=True)
                    # Jika masih gagal, gunakan pendekatan yang sangat minimal
                    self.logger.warning("Using minimal audio analysis approach...")
                    try:
                        # Coba dengan durasi yang sangat pendek
                        y, sr = librosa.load(
                            self.video_path,
                            sr=22050,
                            mono=True,
                            duration=min(30, self.video_duration_seconds),  # Hanya 30 detik
                            res_type='kaiser_fast'
                        )
                    except Exception as e3:
                        self.logger.error(f"All audio extraction methods failed: {e3}", exc_info=True)
                        self.logger.warning("Skipping audio analysis completely")
                        return
            finally:
                # Pastikan file temporary dihapus
                try:
                    if os.path.exists(temp_audio_path):
                        os.remove(temp_audio_path)
                        self.logger.info(f"Removed temporary audio file")
                except Exception as cleanup_error:
                    self.logger.warning(f"Failed to remove temporary file: {cleanup_error}")
            
            # Jika tidak ada audio yang berhasil diekstrak, keluar
            if y is None or len(y) == 0:
                self.logger.warning("No audio data extracted. Skipping audio analysis.")
                return
                
            # Verifikasi panjang audio
            if len(y) < 1024:
                self.logger.warning(f"Audio too short ({len(y)} samples). Using simplified analysis.")
                # Gunakan pendekatan yang sangat sederhana untuk audio pendek
                try:
                    # Hanya analisis volume dasar
                    self.logger.info("Using basic volume analysis for short audio...")
                    
                    # Bagi audio menjadi segmen
                    segment_length = max(1, len(y) // 100)
                    for i in range(0, len(y), segment_length):
                        segment = y[i:i+segment_length]
                        if len(segment) > 0:
                            # Hitung volume sederhana (nilai absolut rata-rata)
                            volume = np.mean(np.abs(segment))
                            # Konversi ke waktu
                            time_sec = int((i / len(y)) * min(self.video_duration_seconds, max_audio_duration))
                            if time_sec < len(self.frame_scores):
                                self.frame_scores[time_sec] += volume * weight
                    
                    self.logger.info("Basic audio analysis completed.")
                    return
                except Exception as simple_error:
                    self.logger.error(f"Even simplified audio analysis failed: {simple_error}")
                    return
            
            # Downsampling audio jika terlalu panjang
            if len(y) > 1000000:  # Jika lebih dari 1 juta sampel
                self.logger.info(f"Audio too large ({len(y)} samples), downsampling...")
                # Downsampling dengan faktor yang sesuai
                factor = int(len(y) / 500000) + 1
                y = y[::factor]
                self.logger.info(f"Downsampled to {len(y)} samples (factor {factor})")
            
            try:
                # Gunakan pendekatan yang lebih sederhana dan aman untuk analisis audio
                self.logger.info("Using simplified audio analysis approach...")
                
                # Bagi audio menjadi segmen
                segment_length = sr // 10  # Segmen 100ms
                hop_length = segment_length // 2  # 50% overlap
                
                # Analisis RMS (volume) saja, yang jauh lebih ringan
                self.logger.info("Calculating RMS (volume)...")
                
                for i in range(0, len(y) - segment_length, hop_length):
                    segment = y[i:i+segment_length]
                    # Hitung RMS
                    rms = np.sqrt(np.mean(segment**2))
                    # Konversi ke waktu
                    time_sec = int(i / sr)
                    if time_sec < len(self.frame_scores):
                        self.frame_scores[time_sec] += rms * weight
                
                self.logger.info("Simplified audio analysis completed.")
            except Exception as feature_error:
                self.logger.error(f"Error during audio feature extraction: {feature_error}", exc_info=True)
                self.logger.warning("Audio analysis failed but continuing with other features")
        except Exception as e:
            self.logger.error(f"Failed to analyze audio features: {e}", exc_info=True)

    def _analyze_text_relevance(self, custom_keywords: List[str], weight: float = 1.2):
        if not self.text_similarity_model or not self.transcript_segments: return
        
        keywords_to_use = custom_keywords or []
        if not keywords_to_use and YAKE_AVAILABLE and len(self.transcript_segments) > 3:
            full_transcript = " ".join([s['text'] for s in self.transcript_segments])[:50000]
            if len(full_transcript.split()) > 10:
                try:
                    kw_extractor = yake.KeywordExtractor(lan="id", n=1, top=5)
                    extracted = kw_extractor.extract_keywords(full_transcript)
                    keywords_to_use = [kw[0] for kw in extracted]
                    self.logger.info(f"No custom keywords, using auto-extracted keywords: {keywords_to_use}")
                except Exception as e:
                    self.logger.warning(f"YAKE keyword extraction failed: {e}")
        
        if not keywords_to_use:
            self.logger.info("No keywords to analyze for text relevance.")
            return

        self.logger.info(f"Analyzing text relevance for keywords: {keywords_to_use} with weight: {weight}...")
        try:
            topic_embedding = self.text_similarity_model.encode(" ".join(keywords_to_use), convert_to_tensor=True)
            for seg in self.transcript_segments:
                if not seg.get('text'): continue
                seg_embedding = self.text_similarity_model.encode(seg['text'], convert_to_tensor=True)
                sim_score = sentence_util.pytorch_cos_sim(topic_embedding, seg_embedding).item()
                if sim_score > 0.2: # Threshold relevansi
                    start_sec, end_sec = int(seg['start']), min(int(seg['end']) + 1, len(self.frame_scores))
                    self.frame_scores[start_sec:end_sec] += sim_score * weight
            self.logger.info("Text relevance analysis completed.")
        except Exception as e:
            self.logger.error(f"Failed to analyze text relevance: {e}", exc_info=True)

    def _analyze_video_faces(self, frame_sampling_hz: float = 0.1, weight: float = 1.0):
        """
        Menganalisis video untuk mendeteksi wajah dengan sampling rate yang lebih rendah
        dan penanganan memori yang lebih baik untuk mencegah crash.
        """
        if not FACE_RECOGNITION_AVAILABLE:
            self.logger.warning("Face recognition library not available. Skipping face analysis.")
            return
        
        # Selalu gunakan model HOG yang lebih ringan untuk mencegah crash
        face_detect_model = "hog"  # Tidak menggunakan CNN meskipun CUDA tersedia
        self.logger.info(f"Analyzing video for faces (Model: {face_detect_model}, Sampling: {frame_sampling_hz}Hz, Weight: {weight})...")
        
        # Batasi durasi analisis untuk mencegah crash
        max_duration_to_analyze = min(30, self.video_duration_seconds)  # Maksimal 30 detik
        self.logger.info(f"Limiting face analysis to first {max_duration_to_analyze} seconds of video")
        
        try:
            # Import gc untuk garbage collection
            import gc
            
            # Kurangi sampling rate untuk semua video
            frame_sampling_hz = min(frame_sampling_hz, 0.1)  # Maksimal 1 frame per 10 detik
            self.logger.info(f"Using reduced sampling rate: {frame_sampling_hz}Hz")
            
            # Ukuran maksimum frame untuk diproses (untuk menghemat memori)
            max_width = 640  # Diubah dari 320 ke 640 sesuai permintaan
            
            # Buat fungsi deteksi wajah yang aman
            def safe_detect_faces(image):
                try:
                    # Batasi ukuran gambar untuk deteksi
                    h, w = image.shape[:2]
                    if max(h, w) > 640:
                        scale = 640 / max(h, w)
                        new_w, new_h = int(w * scale), int(h * scale)
                        image = cv2.resize(image, (new_w, new_h))
                    
                    # Deteksi wajah dengan model HOG yang lebih cepat dan ringan
                    locations = face_recognition.face_locations(image, model="hog")
                    return locations
                except Exception as e:
                    self.logger.warning(f"Face detection error: {e}")
                    return []
            
            # Buka video
            cap = cv2.VideoCapture(self.video_path)
            if not cap.isOpened():
                self.logger.error("Failed to open video for face analysis.")
                return
            
            fps = cap.get(cv2.CAP_PROP_FPS)
            if not fps or fps <= 0:
                self.logger.warning(f"Invalid FPS ({fps}) for video. Skipping face analysis.")
                cap.release()
                return
            
            # Hitung interval frame
            frame_interval = max(1, int(fps / frame_sampling_hz))
            frame_count = 0
            processed_count = 0
            max_frames_to_process = int(fps * max_duration_to_analyze)
            max_faces_to_process = 10  # Batasi jumlah frame dengan wajah yang diproses
            
            # Proses video
            while cap.isOpened() and frame_count < max_frames_to_process and processed_count < max_faces_to_process:
                try:
                    ret, frame = cap.read()
                    if not ret: 
                        break
                    
                    if frame_count % frame_interval == 0:
                        time_sec = int(frame_count / fps)
                        if time_sec < len(self.frame_scores) and time_sec < max_duration_to_analyze:
                            # Resize frame jika terlalu besar
                            try:
                                h, w = frame.shape[:2]
                                if w > max_width:
                                    scale = max_width / w
                                    new_w, new_h = int(w * scale), int(h * scale)
                                    frame = cv2.resize(frame, (new_w, new_h))
                                    self.logger.info(f"Resized frame from {w}x{h} to {new_w}x{new_h}")
                                
                                # Konversi BGR ke RGB
                                rgb_frame = frame[:, :, ::-1]
                                
                                # Deteksi wajah dengan fungsi aman
                                face_locations = safe_detect_faces(rgb_frame)
                                
                                if face_locations:
                                    self.frame_scores[time_sec] += weight * len(face_locations)
                                    processed_count += 1
                                    self.logger.debug(f"Found {len(face_locations)} faces at {time_sec}s")
                            except Exception as frame_error:
                                self.logger.warning(f"Error processing frame {frame_count}: {frame_error}")
                                continue
                    
                    frame_count += 1
                    
                    # Bebaskan memori secara eksplisit
                    if frame_count % 5 == 0:  # Lebih sering dari sebelumnya
                        frame = None
                        rgb_frame = None
                        gc.collect()  # Paksa garbage collection
                        
                except Exception as loop_error:
                    self.logger.warning(f"Error in face detection loop: {loop_error}")
                    frame_count += 1
                    continue
            
            # Pastikan video capture dilepas
            try:
                if cap.isOpened():
                    cap.release()
            except:
                pass
                
            self.logger.info(f"Face analysis completed safely. Processed {processed_count} frames with faces out of {frame_count} sampled frames.")
        except Exception as e:
            self.logger.error(f"Error in face analysis: {e}", exc_info=True)
            # Pastikan video capture dilepas jika terjadi error
            try:
                if 'cap' in locals() and cap is not None and cap.isOpened():
                    cap.release()
            except:
                pass
            
        # Pastikan untuk mengembalikan nilai meskipun terjadi error
        self.logger.info("Face analysis function completed (with or without errors)")

    def get_highlights(self, num_highlights_desired: int, clip_duration_target_seconds: int, custom_text_keywords: List[str]) -> Tuple[List[Dict[str, Any]], np.ndarray]:
        # Jalankan semua analisis dengan penanganan error yang lebih baik
        try:
            self._analyze_audio_features()
        except Exception as e:
            self.logger.error(f"Error in audio analysis: {e}", exc_info=True)
            
        try:
            self._analyze_text_relevance(custom_keywords=custom_text_keywords)
        except Exception as e:
            self.logger.error(f"Error in text relevance analysis: {e}", exc_info=True)
        
        # Pisahkan analisis wajah ke dalam blok try-except terpisah
        # untuk memastikan kegagalan di sini tidak menghentikan seluruh proses
        try:
            # Panggil dengan parameter eksplisit untuk memastikan nilai yang benar digunakan
            self._analyze_video_faces(frame_sampling_hz=0.1)
        except Exception as e:
            self.logger.error(f"Error in face analysis: {e}", exc_info=True)
            self.logger.warning("Face analysis failed but continuing with other features for highlight detection")
        
        if np.sum(self.frame_scores) < 1e-5:
            self.logger.warning("Total highlight score is near zero. No significant highlights found.")
            return [], self.frame_scores

        # Gunakan convolution untuk menghaluskan skor dan menemukan area menarik yang berkelanjutan
        window_size = int(clip_duration_target_seconds)
        smoothed_scores = np.convolve(self.frame_scores, np.ones(window_size)/window_size, mode='same')
        
        # Urutkan detik video berdasarkan skor yang sudah dihaluskan
        sorted_indices = np.argsort(smoothed_scores)[::-1]
        
        found_clips: List[Dict[str, float]] = []
        min_gap_sec = int(clip_duration_target_seconds * 0.5) # Jarak antar klip minimal setengah durasi klip

        for peak_idx in sorted_indices:
            if len(found_clips) >= num_highlights_desired:
                break
            
            # Tentukan rentang klip di sekitar puncak skor
            start_sec = max(0, peak_idx - (window_size // 2))
            end_sec = min(len(self.frame_scores), start_sec + window_size)
            if (end_sec - start_sec) < (window_size * 0.75): continue # Lewati jika klip terlalu pendek

            # Cek tumpang tindih atau terlalu dekat dengan klip yang sudah ditemukan
            is_overlapping = False
            for clip in found_clips:
                if (start_sec < clip['end_seconds'] + min_gap_sec) and (end_sec > clip['start_seconds'] - min_gap_sec):
                    is_overlapping = True
                    break
            
            if not is_overlapping:
                found_clips.append({'start_seconds': start_sec, 'end_seconds': end_sec, 'score': smoothed_scores[peak_idx]})

        # Urutkan klip yang ditemukan berdasarkan waktu mulai
        found_clips.sort(key=lambda x: x['start_seconds'])
        
        self.logger.info(f"Highlight analysis identified {len(found_clips)} potential clips.")
        return found_clips, self.frame_scores