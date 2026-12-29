"""Original booking fixture. Only artificial names and time slots."""
import sqlite3
from contextlib import closing


def seed(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE booking(id INTEGER PRIMARY KEY, slot TEXT NOT NULL, person TEXT NOT NULL)")
        db.execute("INSERT INTO booking VALUES(1, '09:00', 'guest-1')")


def bookings(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT slot,person FROM booking ORDER BY slot").fetchall()
