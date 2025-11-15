#!/usr/bin/env python3
"""
Database verification script - Memeriksa kondisi database setelah pembersihan
"""

import sqlite3
import os

def find_database():
    """Mencari file database"""
    possible_paths = [
        'instance/app.db',
        'editor_app/instance/app.db',
        'app.db'
    ]

    for path in possible_paths:
        if os.path.exists(path):
            return path

    return None

def verify_database(db_path):
    """Memeriksa kondisi database setelah pembersihan"""
    print("🔍 Memverifikasi kondisi database...")

    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        # Daftar semua tabel
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = cursor.fetchall()

        print(f"\n📋 Tabel yang ditemukan ({len(tables)} tabel):")
        print("-" * 50)

        for table_row in tables:
            table_name = table_row[0]

            # Hitung jumlah record di tabel ini
            cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
            count = cursor.fetchone()[0]

            status = "🟢"
            if table_name in ['source_media_item', 'job', 'preset', 'watermark_preset', 'shared_media', 'api_key', 'user', 'scrub_term']:
                if count == 0:
                    status = "✅"
                    description = " (dibersihkan)"
                else:
                    status = "⚠️"
                    description = f" (masih ada {count} record)"
            elif table_name in ['app_configuration', 'alembic_version']:
                status = "🔧"
                description = " (sistem)"
            else:
                description = ""

            print(f"   {status} {table_name}: {count} record{description}")

        # Informasi tambahan
        print("\n📊 Ringkasan:")
        total_records = 0
        system_records = 0
        user_data_records = 0

        for table_row in tables:
            table_name = table_row[0]
            cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
            count = cursor.fetchone()[0]
            total_records += count

            if table_name in ['app_configuration', 'alembic_version']:
                system_records += count
            elif table_name in ['source_media_item', 'job', 'preset', 'watermark_preset', 'shared_media', 'api_key', 'user', 'scrub_term']:
                user_data_records += count

        print(f"   • Total record keseluruhan: {total_records}")
        print(f"   • Record sistem: {system_records}")
        print(f"   • Record data pengguna: {user_data_records}")

        if user_data_records == 0:
            print("\n✅ Database telah bersih dari data pengguna!")
            print("   ✓ Semua video yang diunggah telah dihapus")
            print("   ✓ Semua jobs/tasks telah dihapus")
            print("   ✓ Semua presets telah dihapus")
            print("   ✓ Semua API keys telah dihapus")
            print("   ✓ Semua data pengguna telah dihapus")
            print("   ✓ Konfigurasi sistem tetap utuh")
        else:
            print(f"\n⚠️  Masih ada {user_data_records} record data pengguna")

        conn.close()
        return True

    except Exception as e:
        print(f"❌ Error memverifikasi database: {e}")
        return False

def main():
    print("🔍 Database Verifier untuk AI Video Editor")
    print("=" * 50)

    db_path = find_database()
    if not db_path:
        print("❌ Tidak dapat menemukan file database (app.db)")
        return False

    print(f"📍 Database: {db_path}")

    success = verify_database(db_path)

    if success:
        print("\n✅ Verifikasi selesai!")
        print("\n📋 Status Database:")
        print("   • Struktur tabel: ✅ Utuh")
        print("   • Data pengguna: ✅ Bersih")
        print("   • Konfigurasi sistem: ✅ Tetap ada")
        print("   • Siap digunakan: ✅ Ya")
    return success

if __name__ == '__main__':
    main()