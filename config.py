import os
import secrets

class Config:
    DB_PATH = os.environ.get('DB_PATH', '/opt/zaehler/zaehler.db')
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{DB_PATH}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SECRET_KEY = os.environ.get('SECRET_KEY', secrets.token_hex(32))
