import os
from editor_app import create_app

# Set FLASK_APP environment variable
os.environ['FLASK_APP'] = 'editor_app'

app = create_app()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5001)