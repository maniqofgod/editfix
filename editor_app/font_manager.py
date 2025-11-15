#!/usr/bin/env python3
"""
Font Manager - Advanced font handling inspired by AssFontCollector
Handles font validation, embedding, and management for ASS subtitles
"""

import os
import shutil
import logging
from typing import Dict, List, Set, Optional, Tuple
from pathlib import Path
import re

# Font file extensions
FONT_EXTENSIONS = {'.ttf', '.otf', '.woff', '.woff2'}

class FontManager:
    """
    Advanced font manager inspired by AssFontCollector
    Handles font validation, embedding, and management for ASS subtitles
    """

    def __init__(self, logger=None):
        self.logger = logger or logging.getLogger(__name__)
        self.system_font_paths = self._get_system_font_paths()
        self.font_cache = {}  # Cache untuk font yang sudah ditemukan

    def _get_system_font_paths(self) -> List[str]:
        """Get system font directories based on OS"""
        font_paths = []

        if os.name == 'nt':  # Windows
            font_paths.extend([
                'C:/Windows/Fonts',
                str(Path.home() / 'AppData/Local/Microsoft/Windows/Fonts'),
                str(Path.home() / '.fonts'),  # WSL/fonts
            ])
        else:  # Linux/Unix
            font_paths.extend([
                '/usr/share/fonts',
                '/usr/local/share/fonts',
                str(Path.home() / '.fonts'),
                str(Path.home() / '.local/share/fonts'),
                # XDG font directories
                '/usr/share/fonts/truetype',
                '/usr/share/fonts/opentype',
            ])

        # Filter only existing directories
        return [path for path in font_paths if os.path.exists(path)]

    def scan_ass_fonts(self, ass_file_path: str) -> Set[str]:
        """
        Scan ASS file untuk menemukan semua font yang direferensikan
        Inspired by AssFontCollector
        """
        fonts_used = set()

        try:
            with open(ass_file_path, 'r', encoding='utf-8') as f:
                for line_num, line in enumerate(f, 1):
                    line = line.strip()

                    # Parse Style lines: Format: Name, Fontname, Fontsize, ...
                    if line.startswith('Style:'):
                        parts = line.split(',')
                        if len(parts) >= 4:
                            font_name = parts[3].strip()  # Font name di kolom ke-4
                            if font_name and font_name != '*':
                                fonts_used.add(font_name)
                                self.logger.debug(f"Found font '{font_name}' in ASS file at line {line_num}")

                    # Parse Dialogue lines untuk font overrides
                    elif line.startswith('Dialogue:'):
                        # Check for font overrides in dialogue text
                        # Format: {\fnFontName}text
                        font_overrides = re.findall(r'\\fn([^}\\]+)', line)
                        fonts_used.update(font_overrides)

        except Exception as e:
            self.logger.error(f"Error scanning ASS file {ass_file_path}: {e}")

        self.logger.info(f"Found {len(fonts_used)} unique fonts in ASS file: {', '.join(fonts_used)}")
        return fonts_used

    def find_font_in_system(self, font_name: str, search_paths: Optional[List[str]] = None) -> Optional[str]:
        """
        Cari font di sistem berdasarkan nama
        Returns path lengkap ke file font jika ditemukan
        """
        # Check cache first
        if font_name in self.font_cache:
            cached_path = self.font_cache[font_name]
            if os.path.exists(cached_path):
                return cached_path

        search_paths = search_paths or self.system_font_paths

        # Normalize font name untuk pencarian
        normalized_name = font_name.lower().replace(' ', '').replace('-', '')

        for font_dir in search_paths:
            if not os.path.exists(font_dir):
                continue

            try:
                for root, dirs, files in os.walk(font_dir):
                    for file in files:
                        if file.lower().endswith(tuple(FONT_EXTENSIONS)):
                            # Check exact match
                            file_base = os.path.splitext(file)[0]
                            if file_base.lower() == font_name.lower():
                                font_path = os.path.join(root, file)
                                self.font_cache[font_name] = font_path
                                self.logger.info(f"Found exact font match: {font_name} -> {font_path}")
                                return font_path

                            # Check normalized match
                            normalized_file = file_base.lower().replace(' ', '').replace('-', '')
                            if normalized_file == normalized_name:
                                font_path = os.path.join(root, file)
                                self.font_cache[font_name] = font_path
                                self.logger.info(f"Found normalized font match: {font_name} -> {font_path}")
                                return font_path

            except (PermissionError, OSError) as e:
                self.logger.warning(f"Cannot access font directory {font_dir}: {e}")

        self.logger.warning(f"Font '{font_name}' not found in system")
        return None

    def validate_font_availability(self, font_name: str) -> Dict[str, any]:
        """
        Validasi ketersediaan font dan berikan informasi detail
        """
        result = {
            'font_name': font_name,
            'available': False,
            'path': None,
            'alternatives': [],
            'status': 'not_found'
        }

        # Cari font utama
        font_path = self.find_font_in_system(font_name)
        if font_path:
            result['available'] = True
            result['path'] = font_path
            result['status'] = 'found'
            return result

        # Cari alternatif font
        alternatives = self._find_font_alternatives(font_name)
        result['alternatives'] = alternatives

        if alternatives:
            result['status'] = 'alternative_available'
            self.logger.info(f"Font '{font_name}' not found, but alternatives available: {alternatives}")
        else:
            result['status'] = 'not_found_no_alternatives'
            self.logger.warning(f"Font '{font_name}' not found and no alternatives available")

        return result

    def _find_font_alternatives(self, font_name: str) -> List[str]:
        """Cari font alternatif berdasarkan kategori atau kemiripan nama"""
        alternatives = []

        # Font families yang mirip
        font_mappings = {
            'arial': ['helvetica', 'sans-serif', 'calibri'],
            'times new roman': ['times', 'serif', 'georgia', 'garamond'],
            'courier new': ['courier', 'monospace', 'consolas'],
            'impact': ['display', 'broadway', 'algerian'],
            'comic sans ms': ['display', 'broadway'],
        }

        # Check if requested font has known alternatives
        normalized_name = font_name.lower()
        for base_font, alts in font_mappings.items():
            if base_font in normalized_name or any(alt in normalized_name for alt in alts):
                alternatives.extend(alts)

        # Cari font yang benar-benar tersedia
        available_alternatives = []
        for alt in alternatives:
            if self.find_font_in_system(alt):
                available_alternatives.append(alt)

        return available_alternatives

    def collect_required_fonts(self, ass_file_path: str, output_dir: str) -> Dict[str, any]:
        """
        Kumpulkan semua font yang dibutuhkan dari ASS file
        Inspired by AssFontCollector
        """
        result = {
            'ass_file': ass_file_path,
            'fonts_required': [],
            'fonts_collected': [],
            'fonts_missing': [],
            'output_dir': output_dir
        }

        # Scan fonts dari ASS file
        required_fonts = self.scan_ass_fonts(ass_file_path)
        result['fonts_required'] = list(required_fonts)

        # Pastikan output directory ada
        os.makedirs(output_dir, exist_ok=True)

        # Collect setiap font
        for font_name in required_fonts:
            font_info = self.validate_font_availability(font_name)

            if font_info['available'] and font_info['path']:
                # Copy font ke output directory
                try:
                    font_filename = os.path.basename(font_info['path'])
                    dest_path = os.path.join(output_dir, font_filename)

                    if not os.path.exists(dest_path):  # Avoid unnecessary copies
                        shutil.copy2(font_info['path'], dest_path)
                        self.logger.info(f"Copied font '{font_name}' to {dest_path}")

                    result['fonts_collected'].append({
                        'name': font_name,
                        'source_path': font_info['path'],
                        'dest_path': dest_path,
                        'status': 'collected'
                    })

                except Exception as e:
                    self.logger.error(f"Failed to copy font '{font_name}': {e}")
                    result['fonts_missing'].append({
                        'name': font_name,
                        'reason': f'Copy failed: {e}',
                        'status': 'copy_failed'
                    })
            else:
                # Font tidak ditemukan
                result['fonts_missing'].append({
                    'name': font_name,
                    'reason': font_info['status'],
                    'alternatives': font_info['alternatives'],
                    'status': 'not_found'
                })

        # Summary
        total_required = len(result['fonts_required'])
        total_collected = len(result['fonts_collected'])
        total_missing = len(result['fonts_missing'])

        self.logger.info(f"Font collection summary: {total_collected}/{total_required} collected, {total_missing} missing")

        return result

    def create_font_report(self, ass_file_path: str) -> Dict[str, any]:
        """
        Buat laporan lengkap tentang font usage di ASS file
        """
        fonts_used = self.scan_ass_fonts(ass_file_path)

        report = {
            'ass_file': ass_file_path,
            'total_fonts_used': len(fonts_used),
            'fonts': {}
        }

        for font_name in fonts_used:
            validation = self.validate_font_availability(font_name)
            report['fonts'][font_name] = validation

        return report

    def embed_fonts_in_video(self, video_path: str, ass_file_path: str, output_path: str) -> bool:
        """
        Embed fonts langsung ke video untuk compatibility maksimal
        Menggunakan FFmpeg dengan font embedding
        """
        try:
            import ffmpeg

            # Collect required fonts
            font_collection = self.collect_required_fonts(ass_file_path, os.path.dirname(output_path))

            if not font_collection['fonts_collected']:
                self.logger.warning("No fonts collected, cannot embed fonts")
                return False

            # Build FFmpeg command dengan font embedding
            input_video = ffmpeg.input(video_path)
            input_ass = ffmpeg.input(ass_file_path)

            # Set font directory untuk FFmpeg
            font_dir = os.path.dirname(output_path)
            filter_kwargs = {
                'filename': ass_file_path,
                'fontsdir': font_dir
            }

            # Apply subtitles filter
            stream = ffmpeg.filter([input_video.video, input_ass], 'subtitles', **filter_kwargs)

            # Output dengan font embedding
            output = ffmpeg.output(
                stream,
                input_video.audio,
                output_path,
                vcodec='libx264',
                acodec='aac',
                **{'movflags': '+faststart'}
            )

            # Compile and run
            cmd = ffmpeg.compile(output)
            self.logger.info(f"Embedding fonts in video: {' '.join(cmd)}")

            process = subprocess.run(cmd, capture_output=True, text=True)
            if process.returncode != 0:
                self.logger.error(f"Font embedding failed: {process.stderr}")
                return False

            self.logger.info(f"Successfully embedded fonts in video: {output_path}")
            return True

        except Exception as e:
            self.logger.error(f"Error embedding fonts: {e}")
            return False


# Utility functions untuk integrasi dengan existing code
def validate_ass_fonts(ass_file_path: str, logger=None) -> Dict[str, any]:
    """Utility function untuk validasi font di ASS file"""
    manager = FontManager(logger)
    return manager.create_font_report(ass_file_path)


def collect_fonts_for_ass(ass_file_path: str, output_dir: str, logger=None) -> Dict[str, any]:
    """Utility function untuk mengumpulkan font dari ASS file"""
    manager = FontManager(logger)
    return manager.collect_required_fonts(ass_file_path, output_dir)


if __name__ == "__main__":
    # Test script
    import tempfile

    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger(__name__)

    manager = FontManager(logger)

    # Test dengan ASS file dummy
    test_ass = tempfile.NamedTemporaryFile(mode='w', suffix='.ass', delete=False)
    test_ass.write("""[Script Info]
Title: Test ASS File

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,24,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,1,2,10,10,25,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Test subtitle with Arial font
""")
    test_ass.close()

    # Test font validation
    print("Testing font validation...")
    report = manager.create_font_report(test_ass.name)
    print(f"Font report: {report}")

    # Test font collection
    with tempfile.TemporaryDirectory() as temp_dir:
        print(f"Testing font collection to {temp_dir}...")
        collection = manager.collect_required_fonts(test_ass.name, temp_dir)
        print(f"Collection result: {collection}")

    # Cleanup
    os.unlink(test_ass.name)
    print("Test completed!")