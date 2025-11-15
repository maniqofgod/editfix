#!/usr/bin/env python3
"""
Database cleaning script - Membersihkan semua data pengguna dari database
tetapi tetap mempertahankan struktur tabel dan konfigurasi sistem.
"""

import sqlite3
import os
import sys
from datetime import datetime

def find_database():
    """Mencari file database di lokasi yang memungkinkan"""
    possible_paths = [
        'instance/app.db',
        'editor_app/instance/app.db',
        'app.db'
    ]

    for path in possible_paths:
        if os.path.exists(path):
            return path

    return None

def backup_database(db_path):
    """Membuat backup database sebelum pembersihan"""
    backup_path = f"{db_path}.backup.{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    try:
        with open(db_path, 'rb') as src, open(backup_path, 'wb') as dst:
            dst.write(src.read())
        print(f"✓ Backup database dibuat: {backup_path}")
        return True
    except Exception as e:
        print(f"✗ Gagal membuat backup: {e}")
        return False

def clean_database(db_path):
    """Membersihkan database dari semua data pengguna"""
    print("🧹 Memulai pembersihan database...")

    try:
        # Membuat backup terlebih dahulu
        if not backup_database(db_path):
            print("⚠️  Melanjutkan tanpa backup...")

        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        # Daftar tabel yang akan dibersihkan (berdasarkan model)
        tables_to_clean = [
            'source_media_item',      # Uploaded videos
            'job',                    # Processing jobs/tasks
            'preset',                 # User presets
            'watermark_preset',       # Watermark presets
            'shared_media',           # Shared media library
            'api_key',                # API keys
            'user',                   # Users
            'scrub_term'              # Scrub terms
        ]

        cleaned_tables = []

        for table in tables_to_clean:
            try:
                # Cek apakah tabel ada
                cursor.execute(f"SELECT name FROM sqlite_master WHERE type='table' AND name='{table}'")
                if cursor.fetchone():
                    # Hitung jumlah record sebelum penghapusan
                    cursor.execute(f"SELECT COUNT(*) FROM {table}")
                    count = cursor.fetchone()[0]

                    if count > 0:
                        # Hapus semua data dari tabel
                        cursor.execute(f"DELETE FROM {table}")
                        print(f"✓ Dibersihkan tabel '{table}': {count} record dihapus")
                        cleaned_tables.append(f"{table} ({count} records)")
                    else:
                        print(f"✓ Tabel '{table}': sudah kosong")
                else:
                    print(f"⚠️  Tabel '{table}' tidak ditemukan")

            except Exception as e:
                print(f"✗ Error membersihkan tabel '{table}': {e}")

        # Reset auto-increment counters
        print("\n🔄 Mereset auto-increment counters...")
        for table in tables_to_clean:
            try:
                cursor.execute(f"DELETE FROM sqlite_sequence WHERE name='{table}'")
                print(f"✓ Reset counter untuk tabel '{table}'")
            except Exception as e:
                print(f"⚠️  Tidak dapat reset counter untuk '{table}': {e}")

        # Commit perubahan
        conn.commit()

        # Tampilkan statistik pembersihan
        print("\n📊 Statistik Pembersihan:")
        for status in cleaned_tables:
            print(f"   • {status}")

        # Cek jumlah record yang tersisa
        print("\n🔍 Memeriksa tabel yang tersisa...")
        remaining_tables = [
            'app_configuration',  # App settings (tidak dibersihkan)
            'alembic_version'     # Migration info (tidak dibersihkan)
        ]

        for table in remaining_tables:
            try:
                cursor.execute(f"SELECT COUNT(*) FROM {table}")
                count = cursor.fetchone()[0]
                print(f"   • {table}: {count} record")
            except:
                print(f"   • {table}: tabel tidak ditemukan")

        conn.close()
        print("\n✅ Pembersihan database selesai!")
        return True

    except Exception as e:
        print(f"✗ Error selama pembersihan database: {e}")
        return False

def main():
    print("🗑️  Database Cleaner untuk AI Video Editor")
    print("=" * 50)

    # Cari database
    db_path = find_database()
    if not db_path:
        print("❌ Tidak dapat menemukan file database (app.db)")
        print("Pastikan Anda menjalankan script ini dari direktori root project")
        print("atau jalankan aplikasi Flask terlebih dahulu untuk membuat database.")
        return False

    print(f"📍 Database ditemukan: {db_path}")

    # Konfirmasi pembersihan
    print("\n⚠️  PERINGATAN: Ini akan menghapus SEMUA data pengguna!")
    print("   • Video yang diunggah")
    print("   • Jobs/tasks pemrosesan")
    print("   • Presets pengguna")
    print("   • Media bersama")
    print("   • API keys")
    print("   • Data pengguna")
    print("\n💾 Backup akan dibuat secara otomatis sebelum pembersihan.")

    confirm = input("\nApakah Anda yakin ingin melanjutkan? (ketik 'YES' untuk konfirmasi): ")
    if confirm != 'YES':
        print("❌ Pembersihan dibatalkan.")
        return False

    # Lakukan pembersihan
    success = clean_database(db_path)

    if success:
        print("\n🎉 Pembersihan berhasil!")
        print("\n📋 Yang perlu dilakukan selanjutnya:")
        print("   1. Restart aplikasi Flask")
        print("   2. Database sekarang bersih dan siap digunakan")
        print("   3. Semua tabel struktur tetap utuh")
    else:
        print("\n❌ Pembersihan gagal!")

    return success

if __name__ == '__main__':
    success = main()
    sys.exit(0 if success else 1)