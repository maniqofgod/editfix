# editor_app/utils.py
# Berisi fungsi-fungsi helper yang digunakan di berbagai rute.
import os
import datetime
import pytz
from functools import wraps
from urllib.parse import urlparse, urljoin
from flask import request, current_app, flash, redirect, url_for
from flask_login import current_user

def is_safe_url(target: str) -> bool:
    """
    Mencegah open redirect attacks dengan memastikan URL target berada di host yang sama.
    """
    if not target:
        return False
    ref_url = urlparse(request.host_url)
    test_url = urlparse(urljoin(request.host_url, target))
    return test_url.scheme in ('http', 'https') and \
           ref_url.netloc == test_url.netloc

def admin_required(f):
    """
    Decorator untuk membatasi akses ke suatu rute hanya untuk pengguna yang login dan merupakan admin.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            flash('Anda harus login untuk mengakses halaman ini.', 'info')
            return redirect(url_for('auth.login', next=request.url))
        if not current_user.is_admin:
            flash('Hanya administrator yang dapat mengakses halaman ini.', 'danger')
            return redirect(url_for('main_views.editor')) # Arahkan ke halaman editor utama jika bukan admin
        return f(*args, **kwargs)
    return decorated_function

def _get_form_value(key: str, default_value: any, value_type: type = str, choices: list = None, min_val=None, max_val=None):
    """
    Helper terpusat untuk mengambil dan memvalidasi nilai dari request.form dengan aman.
    
    Args:
        key: Nama field di form.
        default_value: Nilai yang dikembalikan jika field tidak ada atau tidak valid.
        value_type: Tipe data yang diharapkan (str, int, float, bool).
        choices: Daftar nilai yang diizinkan (untuk select atau radio).
        min_val: Nilai minimum (untuk int/float).
        max_val: Nilai maksimum (untuk int/float).
        
    Returns:
        Nilai yang sudah divalidasi dan dikonversi, atau default_value.
    """
    val_str = request.form.get(key)

    # Kembalikan default jika field tidak ada atau string kosong
    if val_str is None or val_str.strip() == '':
        return default_value
    
    original_val_str = val_str
    
    try:
        # Konversi tipe data
        if value_type == int:
            val = int(val_str)
        elif value_type == float:
            val = float(val_str)
        elif value_type == bool:
            # 'on' adalah nilai default dari checkbox HTML
            val = val_str.lower() in ['on', 'true', 'yes', '1']
        else:
            val = str(val_str).strip()
    except (ValueError, TypeError):
        current_app.logger.warning(f"Form field '{key}' has invalid value '{original_val_str}'. Using default: {default_value}")
        return default_value

    # Validasi pilihan
    if choices and val not in choices:
        current_app.logger.warning(f"Form field '{key}' has invalid choice '{val}'. Must be in {choices}. Using default: {default_value}")
        return default_value

    # Validasi rentang nilai
    if value_type in [int, float]:
        if min_val is not None and val < min_val:
            val = min_val
        if max_val is not None and val > max_val:
            val = max_val
            
    return val

def _get_flash_pagination_args(default_page=1) -> dict:
    """Mendapatkan argumen 'page' dari request args, berguna untuk redirect."""
    try:
        page_arg = int(request.args.get('page', default_page))
        return {'page': max(1, page_arg)}
    except (ValueError, TypeError):
        return {'page': default_page}

def convert_utc_to_local(utc_dt, timezone_str='Asia/Jakarta'):
    """
    Mengkonversi waktu UTC ke waktu lokal berdasarkan timezone yang diberikan.
    
    Args:
        utc_dt: Objek datetime dalam UTC
        timezone_str: String timezone (default: 'Asia/Jakarta')
        
    Returns:
        Objek datetime yang sudah dikonversi ke timezone lokal
    """
    if utc_dt is None:
        return None
        
    # Pastikan utc_dt memiliki timezone info UTC
    if utc_dt.tzinfo is None:
        utc_dt = utc_dt.replace(tzinfo=pytz.UTC)
        
    # Konversi ke timezone lokal
    local_tz = pytz.timezone(timezone_str)
    local_dt = utc_dt.astimezone(local_tz)
    
    return local_dt