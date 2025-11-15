#!/usr/bin/env python3
"""
Script untuk memverifikasi dan memperbaiki struktur folder untuk merge video
"""

import os

def fix_folder_structure():
    """Memverifikasi dan memperbaiki struktur folder"""

    print("🔧 Memverifikasi struktur folder untuk merge video...")

    # Struktur folder yang benar sesuai permintaan user
    required_folders = {
        'uploads': 'instance/uploads',
        'shared_media': 'instance/shared_media',
        'merge_video': 'instance/shared_media/merge_video'
    }

    all_good = True

    for folder_name, folder_path in required_folders.items():
        if os.path.exists(folder_path):
            print(f"✅ {folder_name}: {os.path.abspath(folder_path)}")
        else:
            print(f"❌ {folder_name}: Folder tidak ada, membuat...")
            try:
                os.makedirs(folder_path, exist_ok=True)
                print(f"✅ {folder_name}: Berhasil dibuat - {os.path.abspath(folder_path)}")
            except Exception as e:
                print(f"❌ {folder_name}: Gagal dibuat - {e}")
                all_good = False

    print("\n📋 Kesimpulan:")

    if all_good:
        print("🎉 Struktur folder sudah benar!")
        print("\n📁 Struktur folder saat ini:")
        print("   📂 Video Utama (Video 1): instance/uploads")
        print("   📂 Video Merge (Video 2): instance/shared_media/merge_video")
        print("   📂 Shared Media Lainnya: instance/shared_media/")
        print("\n✅ Sistem merge video siap digunakan!")
    else:
        print("❌ Ada masalah dengan struktur folder!")
        print("💡 Jalankan aplikasi atau script create_shared_media_folders.py")

    return all_good

def main():
    print("🚀 Folder Structure Fixer untuk AI Video Editor")
    print("=" * 55)

    success = fix_folder_structure()

    if success:
        print("\n🎯 Struktur folder sudah sesuai dengan permintaan:")
        print("   ✅ Video 1 → instance/uploads")
        print("   ✅ Video 2 → instance/shared_media/merge_video")
    else:
        print("\n💥 Perlu perbaikan manual pada struktur folder!")

    return success

if __name__ == '__main__':
    main()