#!/usr/bin/env python3
"""
Simple database upgrade script to add display_filename column to SourceMedia table.
This script directly modifies the SQLite database without needing all Flask dependencies.
"""

import sqlite3
import os

def upgrade_database():
    """Add display_filename column to existing source_media_item table."""
    # Find the database file
    db_path = None

    # Look for the database file in common locations
    possible_paths = [
        'instance/app.db',
        'editor_app/instance/app.db',
        'app.db'
    ]

    for path in possible_paths:
        if os.path.exists(path):
            db_path = path
            break

    if not db_path:
        print("ERROR: Could not find database file (app.db)")
        print("Please make sure you're running this script from the correct directory")
        print("or that the Flask app has been run at least once to create the database.")
        return False

    print(f"Found database at: {db_path}")

    try:
        # Connect to the database
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        # Check if display_filename column already exists
        cursor.execute("PRAGMA table_info(source_media_item)")
        columns = cursor.fetchall()
        column_names = [col[1] for col in columns]

        if 'display_filename' in column_names:
            print("✓ display_filename column already exists, no upgrade needed.")
            conn.close()
            return True

        print("Adding display_filename column to source_media_item table...")

        # Add the new column
        cursor.execute("""
            ALTER TABLE source_media_item
            ADD COLUMN display_filename VARCHAR(255)
        """)

        print("✓ Successfully added display_filename column.")

        # For existing records, copy original_filename to display_filename
        # This ensures backward compatibility
        cursor.execute("""
            UPDATE source_media_item
            SET display_filename = original_filename
            WHERE display_filename IS NULL
        """)
        updated_count = cursor.rowcount

        print(f"✓ Updated {updated_count} existing records with display_filename.")

        # Commit the changes
        conn.commit()
        conn.close()

        print("✓ Database upgrade completed successfully!")
        return True

    except Exception as e:
        print(f"ERROR: Database upgrade failed: {e}")
        if 'conn' in locals():
            conn.rollback()
            conn.close()
        return False

if __name__ == '__main__':
    success = upgrade_database()
    if success:
        print("\n🎉 Database upgrade completed! You can now upload files with Unicode filenames.")
        print("   The original filenames with Chinese, Korean, Japanese, etc. characters")
        print("   will be preserved and displayed correctly in the file list.")
        print("\n📝 Next steps:")
        print("   1. Restart your Flask application")
        print("   2. Try uploading a file with Unicode characters in the filename")
        print("   3. The filename should now display correctly in the file list!")
    else:
        print("\n❌ Database upgrade failed. Please check the error messages above.")
        print("\n🔧 Troubleshooting:")
        print("   1. Make sure the Flask app has been run at least once")
        print("   2. Check that instance/app.db exists")
        print("   3. Try running this script from the project root directory")