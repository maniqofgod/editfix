# editor_app/routes/auth.py
import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user, current_user, login_required

from ..models import db, User
from ..utils import is_safe_url

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    # Jika pengguna sudah login, langsung arahkan ke halaman editor
    if current_user.is_authenticated:
        return redirect(url_for('main_views.editor'))
        
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        remember = 'remember' in request.form # Cara yang lebih andal untuk cek checkbox

        if not username or not password:
            flash('Username dan password harus diisi.', 'warning')
            return render_template('login.html', username=username)
        
        # Cari pengguna dengan username yang tidak case-sensitive
        user = User.query.filter(User.username.ilike(username)).first()
        
        # Cek apakah pengguna ada dan password cocok
        if user and user.check_password(password):
            # Cek apakah akun pengguna aktif
            if not user.is_active:
                flash('Akun Anda saat ini tidak aktif. Silakan hubungi administrator.', 'danger')
                return render_template('login.html', username=username)
            
            # Login pengguna
            login_user(user, remember=remember)
            
            # Update waktu login terakhir
            user.last_login_at = datetime.datetime.utcnow()
            db.session.commit()
            
            flash(f'Selamat datang kembali, {user.username}!', 'success')
            
            # Arahkan ke halaman selanjutnya (jika ada) atau ke editor
            next_page = request.args.get('next')
            if next_page and is_safe_url(next_page):
                return redirect(next_page)
            return redirect(url_for('main_views.editor'))
        else:
            # Jika login gagal
            flash('Login gagal. Periksa kembali username dan password Anda.', 'danger')
            return render_template('login.html', username=username)
            
    return render_template('login.html')

@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Anda telah berhasil logout.', 'info')
    return redirect(url_for('auth.login'))