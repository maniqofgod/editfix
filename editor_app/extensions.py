# editor_app/extensions.py

from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager

# Inisialisasi ekstensi di sini sebagai objek global
# File lain (seperti __init__.py dan models.py) akan mengimpor objek ini.
db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()