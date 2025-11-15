import sys
import os
sys.path.append('.')

from editor_app.video_processor import merge_videos
import logging

# Setup logging
logging.basicConfig(level=logging.INFO)

# Test merge function with existing video file
video1_path = 'instance/uploads/1_26084db1d22d.mp4'
video2_path = 'instance/shared_media/merge_video/966a69dc333143719e3bfe9fc657d770.mp4'
output_path = 'instance/processed/test_merge_output.mp4'

# Ensure output directory exists
os.makedirs('instance/processed', exist_ok=True)

print('Testing merge_videos function...')
print(f'Video1 path: {video1_path}')
print(f'Video2 path: {video2_path}')
print(f'Output path: {output_path}')
print(f'Video1 exists: {os.path.exists(video1_path)}')
print(f'Video2 exists: {os.path.exists(video2_path)}')

# Test merge with different videos (to avoid FFmpeg graph conflicts)
settings = {
    'merge_video1_size_ratio': 70,
    'merge_video2_size_ratio': 30,
    'audio_mode': 'original'
}

# Create a simple logger
logger = logging.getLogger('test_merge')

try:
    result = merge_videos(video1_path, video2_path, output_path, '9:16', settings, logger)
    print(f'Merge result: {result}')
    print(f'Output file exists: {os.path.exists(output_path)}')
    if os.path.exists(output_path):
        size = os.path.getsize(output_path)
        print(f'Output file size: {size} bytes ({size/1024/1024:.2f} MB)')

    # Now test with same video (the problematic case)
    print('\n\nTesting merge with SAME video (problematic case)...')
    same_video_output = 'instance/processed/test_merge_same_video.mp4'

    # Test merge with same video (this was causing FFmpeg graph conflicts)
    same_video_result = merge_videos(video1_path, video1_path, same_video_output, '9:16', settings, logger)
    print(f'Same video merge result: {same_video_result}')
    print(f'Same video output file exists: {os.path.exists(same_video_output)}')
    if os.path.exists(same_video_output):
        size = os.path.getsize(same_video_output)
        print(f'Same video output file size: {size} bytes ({size/1024/1024:.2f} MB)')
    else:
        print('ERROR: Same video merge failed!')

except Exception as e:
    print(f'Error during merge: {e}')
    import traceback
    traceback.print_exc()