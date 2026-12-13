"""
MySQL connection settings for DermaTrack.
Replace 'BURAYA_SIFRE' with your local MySQL root password before running the app,
or set the DERMATRACK_DB_PASSWORD environment variable so you never commit a real password.
"""

import os

DB_CONFIG = {
    "host": os.getenv("DERMATRACK_DB_HOST", "localhost"),
    "port": int(os.getenv("DERMATRACK_DB_PORT", "3306")),
    "user": os.getenv("DERMATRACK_DB_USER", "root"),
    "password": os.getenv("DERMATRACK_DB_PASSWORD", "BURAYA_SIFRE"),
    "database": os.getenv("DERMATRACK_DB_DATABASE", "dermatrack"),
    "charset": "utf8mb4",
}
