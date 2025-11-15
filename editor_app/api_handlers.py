# editor_app/api_handlers.py

import os
import uuid
import requests
import yt_dlp
import logging
from urllib.parse import urlparse
from typing import Optional, List, Dict, Any
from flask import jsonify, request, current_app

# --- Logging Helper ---
def get_effective_logger():
    """Mendapatkan logger yang sesuai, baik dari Flask app context maupun fallback."""
    try:
        from flask import current_app
        if current_app and hasattr(current_app, 'logger'):
            return current_app.logger
    except (RuntimeError, ImportError):
        pass
    # Fallback ke logger modul standar jika tidak ada konteks aplikasi
    logger = logging.getLogger("api_handlers_standalone")
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter('%(asctime)s - API_FBK - %(levelname)s - %(message)s')
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
    return logger

def search_soundcloud(query: str, page: int = 1, limit: int = 8) -> Dict[str, Any]:
    logger = get_effective_logger()
    logger.info(f"API: SoundCloud Search - Query='{query}', Page={page}, Limit={limit}")
    
    # Gunakan format pencarian yang lebih andal, tapi ambil lebih banyak hasil untuk paginasi
    search_limit = 50  # Ambil hingga 50 hasil untuk mendukung paginasi
    search_query = f"scsearch{search_limit}:{query}"
    
    ydl_opts = {
        'quiet': True,
        'extract_flat': 'in_playlist',
        'noplaylist': True,
        'nocheckcertificate': True,
        'ignoreerrors': True,
        'logger': logger,
        'skip_download': True,
        'simulate': True,
        'forcejson': True,
    }
    
    tracks_found, api_error = [], None
    all_tracks = []  # Simpan semua track untuk paginasi
    has_next_page = False
    
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            result = ydl.extract_info(search_query, download=False)
            
            if result and result.get('entries'):
                all_entries = result['entries']
                logger.debug(f"API: yt-dlp returned {len(all_entries)} entries for query '{query}'")
                
                # Proses semua hasil terlebih dahulu
                for item in all_entries:
                    if item and item.get('url') and item.get('duration') is not None:
                        duration = item.get('duration', 0)
                        mins, secs = divmod(int(duration), 60)
                        
                        # Validate and process thumbnail URL
                        thumbnail_url = item.get('thumbnail', '')
                        if thumbnail_url:
                            # Ensure the thumbnail URL is valid and uses HTTPS
                            if thumbnail_url.startswith('http://'):
                                thumbnail_url = thumbnail_url.replace('http://', 'https://', 1)
                                logger.debug(f"API: Converted thumbnail URL to HTTPS: {thumbnail_url}")
                            
                            # Log the thumbnail URL for debugging
                            logger.debug(f"API: Track '{item.get('title')}' has thumbnail: {thumbnail_url}")
                        else:
                            logger.debug(f"API: Track '{item.get('title')}' has no thumbnail")
                        
                        all_tracks.append({
                            'id': item.get('id', str(uuid.uuid4())),
                            'title': item.get('title', 'N/A').strip(),
                            'uploader': item.get('uploader', 'N/A').strip(),
                            'duration_string': f"{mins:02d}:{secs:02d}",
                            'duration_seconds': duration,
                            'thumbnail': thumbnail_url,
                            'webpage_url': item.get('webpage_url') or item.get('url')
                        })
                
                # Implementasi paginasi manual
                start_idx = (page - 1) * limit
                end_idx = start_idx + limit
                
                # Pastikan indeks valid
                if start_idx < len(all_tracks):
                    tracks_found = all_tracks[start_idx:end_idx]
                    has_next_page = end_idx < len(all_tracks)
                else:
                    # Jika halaman terlalu tinggi, kembalikan halaman terakhir
                    last_page = max(1, (len(all_tracks) + limit - 1) // limit)
                    start_idx = (last_page - 1) * limit
                    tracks_found = all_tracks[start_idx:start_idx + limit]
                    has_next_page = False
                    page = last_page
            else:
                logger.warning(f"API: yt-dlp found no 'entries' for query '{query}'.")

    except yt_dlp.utils.DownloadError as e:
        api_error = f"yt-dlp DownloadError: {e}"
        logger.error(f"API: {api_error}")
    except Exception as e:
        api_error = "An unexpected server error occurred during search."
        logger.error(f"API: SoundCloud search uncaught exception: {e}", exc_info=True)
        
    logger.info(f"API: SC Search page {page} returning {len(tracks_found)} tracks. Has next page: {has_next_page}")
    return {
        "tracks": tracks_found,
        "current_page": page,
        "has_next_page": has_next_page,
        "error_message_from_api": api_error
    }

def get_soundcloud_stream_url(track_webpage_url: str) -> Optional[str]:
    logger = get_effective_logger()
    if not track_webpage_url or not track_webpage_url.startswith('https://soundcloud.com/'):
        return None
        
    ydl_opts = {'format': 'bestaudio/best', 'geturl': True, 'quiet': True, 'nocheckcertificate': True, 'logger': logger}
    logger.info(f"get_soundcloud_stream_url: Getting stream for: {track_webpage_url}")
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(track_webpage_url, download=False)
            stream_url = info.get('url') if info else None
            return stream_url
    except Exception as e:
        logger.error(f"get_soundcloud_stream_url: Failed to get stream URL: {e}", exc_info=True)
        return None

def download_media(url: str, target_dir: str, audio_format: str = 'mp3', prefix: str = "media") -> Optional[str]:
    logger = get_effective_logger()
    if not url: return None
    try: os.makedirs(target_dir, exist_ok=True)
    except OSError as e: return None

    unique_stem = f"{prefix}_{uuid.uuid4().hex[:10]}"
    out_tmpl = os.path.join(target_dir, f"{unique_stem}.%(ext)s")
    
    ydl_opts = {
        'format': 'bestaudio/best', 'outtmpl': out_tmpl, 'quiet': True, 'nocheckcertificate': True, 'ignoreerrors': False, 'logger': logger,
        'postprocessors': [{'key': 'FFmpegExtractAudio', 'preferredcodec': audio_format.lower(), 'preferredquality': '192'}],
        'keepvideo': False,
    }
    
    expected_path = os.path.join(target_dir, f"{unique_stem}.{audio_format.lower()}")
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if not info: return None
            if os.path.exists(expected_path): return expected_path
            
            final_filepath = info.get('filepath') or info.get('_filename')
            if final_filepath and os.path.exists(final_filepath): return final_filepath

            for f_name in os.listdir(target_dir):
                if f_name.startswith(unique_stem):
                    return os.path.join(target_dir, f_name)
            return None
    except Exception as e:
        logger.error(f"API: Download failed for URL '{url}': {e}", exc_info=True)
        return None

# Font presets seperti CapCut dengan berbagai kategori
DEFAULT_SYSTEM_FONTS_API = [
    # Sans Serif - Modern dan clean
    {'family': 'Arial', 'files': {'regular': 'system'}, 'category': 'sans-serif'},
    {'family': 'Helvetica', 'files': {'regular': 'system'}, 'category': 'sans-serif'},
    {'family': 'Verdana', 'files': {'regular': 'system'}, 'category': 'sans-serif'},
    {'family': 'Calibri', 'files': {'regular': 'system'}, 'category': 'sans-serif'},
    {'family': 'Segoe UI', 'files': {'regular': 'system'}, 'category': 'sans-serif'},

    # Serif - Klasik dan formal
    {'family': 'Times New Roman', 'files': {'regular': 'system'}, 'category': 'serif'},
    {'family': 'Georgia', 'files': {'regular': 'system'}, 'category': 'serif'},
    {'family': 'Garamond', 'files': {'regular': 'system'}, 'category': 'serif'},
    {'family': 'Book Antiqua', 'files': {'regular': 'system'}, 'category': 'serif'},

    # Display - Bold dan menonjol
    {'family': 'Impact', 'files': {'regular': 'system'}, 'category': 'display'},
    {'family': 'Comic Sans MS', 'files': {'regular': 'system'}, 'category': 'display'},
    {'family': 'Arial Black', 'files': {'regular': 'system'}, 'category': 'display'},
    {'family': 'Broadway', 'files': {'regular': 'system'}, 'category': 'display'},

    # Monospace - Untuk kode atau efek teknis
    {'family': 'Courier New', 'files': {'regular': 'system'}, 'category': 'monospace'},
    {'family': 'Consolas', 'files': {'regular': 'system'}, 'category': 'monospace'},
    {'family': 'Lucida Console', 'files': {'regular': 'system'}, 'category': 'monospace'},

    # Script/Handwriting - Artistic dan kreatif
    {'family': 'Brush Script MT', 'files': {'regular': 'system'}, 'category': 'handwriting'},
    {'family': 'Lucida Handwriting', 'files': {'regular': 'system'}, 'category': 'handwriting'},
    {'family': 'Magneto', 'files': {'regular': 'system'}, 'category': 'handwriting'},

    # Tambahan font populer lainnya
    {'family': 'Tahoma', 'files': {'regular': 'system'}, 'category': 'sans-serif'},
    {'family': 'Trebuchet MS', 'files': {'regular': 'system'}, 'category': 'sans-serif'},
    {'family': 'Century Gothic', 'files': {'regular': 'system'}, 'category': 'sans-serif'},
    {'family': 'Franklin Gothic Medium', 'files': {'regular': 'system'}, 'category': 'sans-serif'},
    {'family': 'Palatino Linotype', 'files': {'regular': 'system'}, 'category': 'serif'},
    {'family': 'Bookman Old Style', 'files': {'regular': 'system'}, 'category': 'serif'},
    {'family': 'Algerian', 'files': {'regular': 'system'}, 'category': 'display'},
    {'family': 'Cooper Black', 'files': {'regular': 'system'}, 'category': 'display'},
    {'family': 'Chiller', 'files': {'regular': 'system'}, 'category': 'display'},
    {'family': 'Jokerman', 'files': {'regular': 'system'}, 'category': 'display'}
]

def get_system_fonts_for_subtitle() -> List[Dict[str, Any]]:
    """
    Mengembalikan hanya font sistem yang handal untuk subtitle.
    Tidak termasuk Google Fonts untuk menghindari masalah kompatibilitas.
    """
    logger = get_effective_logger()

    # Font sistem yang sangat handal untuk subtitle
    subtitle_safe_fonts = [
        # Sans Serif - paling cocok untuk subtitle
        {'family': 'Arial', 'files': {'regular': 'system'}, 'category': 'sans-serif', 'subtitle_safe': True},
        {'family': 'Helvetica', 'files': {'regular': 'system'}, 'category': 'sans-serif', 'subtitle_safe': True},
        {'family': 'Verdana', 'files': {'regular': 'system'}, 'category': 'sans-serif', 'subtitle_safe': True},
        {'family': 'Calibri', 'files': {'regular': 'system'}, 'category': 'sans-serif', 'subtitle_safe': True},
        {'family': 'Segoe UI', 'files': {'regular': 'system'}, 'category': 'sans-serif', 'subtitle_safe': True},
        {'family': 'Tahoma', 'files': {'regular': 'system'}, 'category': 'sans-serif', 'subtitle_safe': True},

        # Serif - baik untuk subtitle yang lebih formal
        {'family': 'Times New Roman', 'files': {'regular': 'system'}, 'category': 'serif', 'subtitle_safe': True},
        {'family': 'Georgia', 'files': {'regular': 'system'}, 'category': 'serif', 'subtitle_safe': True},
        {'family': 'Book Antiqua', 'files': {'regular': 'system'}, 'category': 'serif', 'subtitle_safe': True},

        # Monospace - untuk efek teknis
        {'family': 'Courier New', 'files': {'regular': 'system'}, 'category': 'monospace', 'subtitle_safe': True},
        {'family': 'Consolas', 'files': {'regular': 'system'}, 'category': 'monospace', 'subtitle_safe': True},

        # Display - untuk subtitle yang menonjol
        {'family': 'Impact', 'files': {'regular': 'system'}, 'category': 'display', 'subtitle_safe': True},
        {'family': 'Arial Black', 'files': {'regular': 'system'}, 'category': 'display', 'subtitle_safe': True},
    ]

    logger.info(f"Returning {len(subtitle_safe_fonts)} system fonts for subtitle (no Google Fonts)")
    return sorted(subtitle_safe_fonts, key=lambda f: f['family'])

def get_google_fonts(sort_by: str = 'popularity', limit: int = 150) -> List[Dict[str, Any]]:
    logger = get_effective_logger()
    font_map_result = {f['family'].lower(): f.copy() for f in DEFAULT_SYSTEM_FONTS_API}

    try:
        from .models import ApiKey
        active_key = ApiKey.query.filter_by(service_name='GOOGLE_FONTS', is_active=True).first()
        google_fonts_api_key = active_key.key_value if active_key else None
    except Exception as e:
        logger.error(f"Failed to query for GOOGLE_FONTS API key: {e}")
        google_fonts_api_key = None

    if not google_fonts_api_key:
        logger.warning("No active GOOGLE_FONTS API key found in database. Returning system fonts only.")
        return sorted(list(font_map_result.values()), key=lambda f: f['family'])

    # Ambil lebih banyak font dari Google Fonts untuk variasi seperti CapCut
    google_api_url = f"https://www.googleapis.com/webfonts/v1/webfonts?key={google_fonts_api_key}&sort={sort_by}"
    try:
        response = requests.get(google_api_url, timeout=15)
        response.raise_for_status()
        items = response.json().get('items', [])

        # Font populer yang sering digunakan di CapCut-style editors
        popular_fonts = [
            'Roboto', 'Open Sans', 'Lato', 'Montserrat', 'Poppins', 'Nunito', 'Inter',
            'Oswald', 'Playfair Display', 'Merriweather', 'Crimson Text', 'Libre Baskerville',
            'Dancing Script', 'Pacifico', 'Great Vibes', 'Caveat', 'Satisfy',
            'Bebas Neue', 'Anton', 'Lobster', 'Righteous', 'Bungee', 'Fredoka One',
            'Comfortaa', 'Quicksand', 'Karla', 'Work Sans', 'Fira Sans', 'Source Sans Pro',
            'Ubuntu', 'PT Sans', 'Noto Sans', 'Raleway', 'Hind', 'Mukti', 'Arimo',
            'Josefin Sans', 'Cabin', 'Oxygen', 'Abel', 'Varela Round', 'Asap',
            'Catamaran', 'Prompt', 'Sarabun', 'Kanit', 'Mitr', 'Trirong', 'Sriracha'
        ]

        popular_font_set = set(f.lower() for f in popular_fonts)

        # Prioritize popular fonts, then add others up to the limit
        processed_count = 0
        for item in items:
            if processed_count >= limit:
                break

            family, files = item.get('family'), item.get('files')
            if family and isinstance(files, dict):
                family_lower = family.lower()

                # Skip if we already have this font from system fonts
                if family_lower in font_map_result:
                    continue

                # Prioritize popular fonts
                priority = family_lower in popular_font_set

                if priority or processed_count < limit:
                    font_map_result[family_lower] = {
                        'family': family,
                        'files': {'regular': files.get('regular', next(iter(files.values()), None))},
                        'category': item.get('category', 'other'),
                        'priority': priority  # Mark popular fonts
                    }
                    processed_count += 1

        # Sort by priority (popular first), then by family name
        result_fonts = list(font_map_result.values())
        result_fonts.sort(key=lambda f: (0 if f.get('priority', False) else 1, f['family']))

        logger.info(f"Retrieved {len(result_fonts)} fonts from Google Fonts (including {len([f for f in result_fonts if f.get('priority', False)])} popular fonts)")
        return result_fonts

    except requests.exceptions.RequestException as e:
        logger.error(f"get_google_fonts: Failed to fetch from Google Fonts API: {e}.")
    except Exception as e:
        logger.error(f"get_google_fonts: Error processing Google Fonts response: {e}", exc_info=True)

    return sorted(list(font_map_result.values()), key=lambda f: f['family'])

def download_font(font_family: str, target_dir: str) -> Optional[str]:
    logger = get_effective_logger()
    
    # Use a centralized, shared font directory instead of a temporary one
    try:
        shared_media_folder = current_app.config.get('SHARED_MEDIA_FOLDER')
        if not shared_media_folder:
            raise ValueError("SHARED_MEDIA_FOLDER is not configured.")
        
        font_storage_dir = os.path.join(shared_media_folder, 'fonts')
        os.makedirs(font_storage_dir, exist_ok=True)
        logger.info(f"Centralized font storage directory is: {font_storage_dir}")
        
    except (ValueError, OSError, RuntimeError) as e:
        logger.error(f"Could not create or access central font directory, falling back to temp dir. Error: {e}")
        # Fallback to the original target_dir if central directory fails
        font_storage_dir = target_dir
        try:
            os.makedirs(font_storage_dir, exist_ok=True)
        except OSError:
            logger.error(f"Fallback temporary font directory '{font_storage_dir}' could not be created.")
            return None

    if font_family.lower() in [f['family'].lower() for f in DEFAULT_SYSTEM_FONTS_API]:
        return None

    try:
        from .models import ApiKey
        active_key = ApiKey.query.filter_by(service_name='GOOGLE_FONTS', is_active=True).first()
        api_key = active_key.key_value if active_key else None
    except Exception as e:
        logger.error(f"Failed to query for GOOGLE_FONTS API key in download_font: {e}")
        api_key = None

    if not api_key:
        logger.warning("No active GOOGLE_FONTS API key found in database. Cannot download new fonts.")
        return None

    safe_prefix = "".join(c for c in font_family if c.isalnum() or c in [' ']).replace(' ', '_')
    
    # Check if the font already exists in the central storage
    for ext in ['.ttf', '.otf']:
        path = os.path.join(font_storage_dir, f"{safe_prefix}{ext}")
        if os.path.exists(path) and os.path.getsize(path) > 100:
            logger.info(f"Font '{font_family}' already exists in central storage. Using existing file: {path}")
            return path
            
    query_url = f"https://www.googleapis.com/webfonts/v1/webfonts?key={api_key}&family={font_family.replace(' ', '+')}"
    try:
        meta_res = requests.get(query_url, timeout=10)
        meta_res.raise_for_status()
        items = meta_res.json().get('items', [])
        if not items: return None
        files_dict = items[0].get('files', {})
        dl_url = files_dict.get('regular') or next(iter(files_dict.values()), None)
        if not dl_url: return None
        ext = os.path.splitext(urlparse(dl_url).path)[-1] or '.ttf'
        # Save to the determined font storage directory
        abs_path = os.path.join(font_storage_dir, f"{safe_prefix}{ext}")
        
        logger.info(f"Downloading font '{font_family}' from '{dl_url}' to '{abs_path}'")
        
        file_res = requests.get(dl_url, timeout=45, stream=True)
        file_res.raise_for_status()
        
        with open(abs_path, 'wb') as f:
            for chunk in file_res.iter_content(chunk_size=8192):
                f.write(chunk)
                
        logger.info(f"Successfully downloaded and saved font: {abs_path}")
        return abs_path
    except Exception as e:
        logger.error(f"download_font: Failed to download font '{font_family}': {e}", exc_info=True)
    return None
