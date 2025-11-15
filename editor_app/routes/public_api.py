# editor_app/routes/public_api.py
import os
from flask import Blueprint, request, jsonify, current_app
from functools import wraps
import tempfile
import uuid
import logging

from ..models import ApiKey
from ..api_handlers import search_soundcloud as api_search_soundcloud
from ..api_handlers import get_soundcloud_stream_url as api_get_soundcloud_stream_url
from ..autocaption_services import generate_ass_file

public_api_bp = Blueprint('public_api', __name__)

def api_key_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        api_key_value = request.headers.get('X-API-Key') or request.args.get('api_key')
        if not api_key_value:
            return jsonify(error="API key is missing"), 401

        # Periksa apakah kunci API valid dan aktif untuk layanan 'PUBLIC_API'
        # Atau Anda bisa membuat layanan spesifik untuk setiap API jika diperlukan
        valid_key = ApiKey.query.filter_by(key_value=api_key_value, service_name='PUBLIC_API', is_active=True).first()
        if not valid_key:
            return jsonify(error="Invalid or inactive API key"), 403
        
        return f(*args, **kwargs)
    return decorated_function

@public_api_bp.route('/search-soundcloud', methods=['GET'])
@api_key_required
def search_soundcloud_public():
    query = request.args.get('query', '').strip()
    page = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 8, type=int)

    if not query:
        return jsonify(error='Query pencarian kosong.'), 400
    
    if limit > 50: # Batasi limit untuk mencegah penyalahgunaan
        limit = 50

    results = api_search_soundcloud(query, page=page, limit=limit)
    
    if results.get('error_message_from_api'):
        return jsonify(error=results['error_message_from_api']), 502
        
    return jsonify(results)

@public_api_bp.route('/get-soundcloud-stream-url', methods=['GET'])
@api_key_required
def get_soundcloud_stream_url_public():
    track_url = request.args.get('url', '').strip()
    if not track_url:
        return jsonify(error='URL SoundCloud kosong.'), 400
    
    stream_url = api_get_soundcloud_stream_url(track_url)
    
    if stream_url:
        return jsonify(stream_url=stream_url)
    else:
        return jsonify(error='Gagal mendapatkan URL stream untuk track ini.'), 404

@public_api_bp.route('/autocaption', methods=['POST'])
@api_key_required
def autocaption_public():
    """
    Generate ASS subtitle from video file or URL using Whisper transcription.
    Accepts video file upload or video URL.
    """
    logger = logging.getLogger("autocaption_api")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
        handler.setFormatter(formatter)
        logger.addHandler(handler)

    # Default settings for autocaption
    default_settings = {
        'caption_font_family': 'Arial',
        'caption_font_size': 24,
        'caption_color': '#FFFFFF',
        'caption_position': 'bottom',
        'caption_effect': 'none',
        'caption_words_per_group': 3,
        'caption_silence_threshold': 0.5,
        'final_caption_font_name': 'Arial'
    }

    video_path = None
    temp_dir = None

    try:
        # Check if file is uploaded
        if 'file' in request.files:
            file = request.files['file']
            if file.filename == '':
                return jsonify(error='Nama file kosong.'), 400

            # Create temp directory
            temp_dir = tempfile.mkdtemp()
            video_filename = f"uploaded_video_{uuid.uuid4().hex}.{file.filename.rsplit('.', 1)[1].lower()}"
            video_path = os.path.join(temp_dir, video_filename)

            file.save(video_path)
            logger.info(f"Video uploaded and saved to: {video_path}")

        elif request.form.get('url'):
            # Handle URL download (simplified - you might need to implement actual download)
            video_url = request.form.get('url').strip()
            if not video_url:
                return jsonify(error='URL video kosong.'), 400

            # For now, return error as URL download is not implemented
            # You would need to add yt-dlp or similar to download the video
            return jsonify(error='Download dari URL belum diimplementasikan. Gunakan upload file.'), 501

        else:
            return jsonify(error='File video atau URL diperlukan.'), 400

        # Generate ASS file
        task_assets_dir = temp_dir or tempfile.mkdtemp()
        ass_path = generate_ass_file(video_path, default_settings, task_assets_dir, logger)

        if not ass_path:
            return jsonify(error='Gagal menghasilkan subtitle autocaption.'), 500

        # Read ASS content
        with open(ass_path, 'r', encoding='utf-8') as f:
            ass_content = f.read()

        # Clean up temp files
        if temp_dir and os.path.exists(temp_dir):
            import shutil
            shutil.rmtree(temp_dir)

        return jsonify(ass_content=ass_content, message='Autocaption berhasil dihasilkan')

    except Exception as e:
        logger.error(f"Autocaption API error: {e}", exc_info=True)
        if temp_dir and os.path.exists(temp_dir):
            import shutil
            shutil.rmtree(temp_dir)
        return jsonify(error='Terjadi kesalahan internal saat memproses autocaption.'), 500

# Anda bisa menambahkan endpoint API publik lainnya di sini