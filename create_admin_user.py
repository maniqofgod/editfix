#!/usr/bin/env python3
"""
Script untuk membuat user admin baru setelah database dibersihkan
"""

import os
import sys
from datetime import datetime

# Tambahkan path ke root proyek
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '.')))

def create_admin_user():
    """Membuat user admin baru"""
    try:
        from editor_app import create_app
        from editor_app.extensions import db
        from editor_app.models import User

        print("🔧 Membuat user admin baru...")

        # Buat aplikasi context
        app = create_app('default')

        with app.app_context():
            # Buat tabel database jika belum ada
            print("📋 Membuat tabel database...")
            db.create_all()

            # Cek apakah sudah ada admin user
            existing_admin = User.query.filter_by(username='admin').first()

            if existing_admin:
                print("ℹ️  User admin sudah ada, mengupdate password...")
                existing_admin.set_password('admin123')
                existing_admin.is_admin = True
                existing_admin.is_active = True
                existing_admin.concurrency_limit = 10
                db.session.commit()
                print("✅ User admin berhasil diupdate!")
            else:
                print("🆕 Membuat user admin baru...")

                # Buat admin user baru
                admin = User(
                    username='admin',
                    email='admin@localhost',
                    is_admin=True,
                    is_active=True,
                    concurrency_limit=10,
                    created_at=datetime.utcnow()
                )
                admin.set_password('admin123')

                db.session.add(admin)
                db.session.commit()
                print("✅ User admin berhasil dibuat!")

            # Verifikasi pembuatan admin
            created_admin = User.query.filter_by(username='admin').first()
            if created_admin:
                print("\n🎉 Admin user berhasil dibuat!"                print(f"   👤 Username: {created_admin.username}")
                print(f"   🔑 Password: admin123")
                print(f"   👑 Admin: {'Ya' if created_admin.is_admin else 'Tidak'}")
                print(f"   ✅ Aktif: {'Ya' if created_admin.is_active else 'Tidak'}")
                print(f"   🚀 Concurrency Limit: {created_admin.concurrency_limit}")
            else:
                print("❌ Gagal membuat admin user!")
                return False

        return True

    except Exception as e:
        print(f"❌ Error membuat admin user: {e}")
        return False

def main():
    print("🚀 Admin User Creator untuk AI Video Editor")
    print("=" * 50)

    # Konfirmasi
    print("\n⚠️  Script ini akan membuat user admin baru dengan kredensial:")
    print("   👤 Username: admin")
    print("   🔑 Password: admin123")
    print("   👑 Role: Administrator")

    confirm = input("\nApakah Anda ingin melanjutkan? (y/N): ")
    if confirm.lower() != 'y':
        print("❌ Dibatalkan.")
        return False

    # Buat admin user
    success = create_admin_user()

    if success:
        print("\n🎊 Berhasil! Sekarang Anda bisa login dengan:")
        print("   🌐 URL: http://localhost:5001/login")
        print("   👤 Username: admin")
        print("   🔑 Password: admin123")
    else:
        print("\n💥 Gagal membuat admin user!")

    return success

if __name__ == '__main__':
    success = main()
    sys.exit(0 if success else 1)