#!/usr/bin/env python3
"""
Script untuk membuat folder shared_media yang diperlukan
"""
import os

# Buat folder shared_media dengan struktur yang benar
folders_to_create = [
    "instance/shared_media",
    "instance/shared_media/audio",
    "instance/shared_media/video",
    "instance/shared_media/merge_video",
    "instance/shared_media/overlay_image"
]

for folder in folders_to_create:
    try:
        os.makedirs(folder, exist_ok=True)
        print(f"✅ Created: {folder}")
    except Exception as e:
        print(f"❌ Failed to create {folder}: {e}")

print("\n📁 Shared media folders created successfully!")
print("📂 Structure:")
for folder in folders_to_create:
    status = "✅" if os.path.exists(folder) else "❌"
    print(f"  {status} {folder}")

# Verifikasi folder ada
shared_media_path = "instance/shared_media"
if os.path.exists(shared_media_path):
    print(f"\n🎯 Shared media folder is ready at: {os.path.abspath(shared_media_path)}")
else:
    print("❌ Failed to create shared_media folder!")