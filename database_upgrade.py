#!/usr/bin/env python3
"""
Database upgrade script to add display_filename column to SourceMedia table.
This script adds the new display_filename column for preserving Unicode filenames.
"""

import os
import sys

# Add the project root to Python path
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

try:
    from editor_app import create_app
    from editor_app.extensions import db
    from editor_app.models import SourceMedia
except ImportError as e:
    print(f"ERROR: Failed to import application components: {e}")
    sys.exit(1)

def upgrade_database():
    """Add display_filename column to existing SourceMedia table."""
    # Create Flask app context
    app = create_app('default')

    with app.app_context():
        print("Starting database upgrade...")

        try:
            # Check if display_filename column already exists
            inspector = db.inspect(db.engine)
            columns = inspector.get_columns('source_media_item')

            has_display_filename = any(col['name'] == 'display_filename' for col in columns)

            if has_display_filename:
                print("✓ display_filename column already exists, no upgrade needed.")
                return True

            print("Adding display_filename column to source_media_item table...")

            # Add the new column
            db.engine.execute("""
                ALTER TABLE source_media_item
                ADD COLUMN display_filename VARCHAR(255)
            """)

            print("✓ Successfully added display_filename column.")

            # For existing records, copy original_filename to display_filename
            # This ensures backward compatibility
            updated_count = db.engine.execute("""
                UPDATE source_media_item
                SET display_filename = original_filename
                WHERE display_filename IS NULL
            """).rowcount

            print(f"✓ Updated {updated_count} existing records with display_filename.")

            db.session.commit()
            print("✓ Database upgrade completed successfully!")

            return True

        except Exception as e:
            print(f"ERROR: Database upgrade failed: {e}")
            db.session.rollback()
            return False

if __name__ == '__main__':
    success = upgrade_database()
    if success:
        print("\n🎉 Database upgrade completed! You can now upload files with Unicode filenames.")
        print("   The original filenames with Chinese, Korean, Japanese, etc. characters")
        print("   will be preserved and displayed correctly in the file list.")
    else:
        print("\n❌ Database upgrade failed. Please check the error messages above.")
        sys.exit(1)