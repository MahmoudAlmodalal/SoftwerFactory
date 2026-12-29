"""Upgrade a disposable SQLite booking store while retaining the original read API."""
from contextlib import closing
import re
import sqlite3


def valid_slot(slot):
    return isinstance(slot, str) and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", slot)



def migrate(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if any(not valid_slot(slot) for slot, in db.execute("SELECT slot FROM booking")):
            raise ValueError("Resolve non-canonical legacy slots before migrating")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_booking ON booking(slot)")
        db.execute("""CREATE TABLE IF NOT EXISTS reminder(
            booking_id INTEGER PRIMARY KEY REFERENCES booking(id), minutes INTEGER NOT NULL)""")


def book(path, slot, person, minutes=30):
    if not valid_slot(slot) or not person or type(minutes) is not int or not 1 <= minutes <= 1440:
        raise ValueError("Invalid reservation")
    with closing(sqlite3.connect(path)) as db, db:
        entry = db.execute("INSERT INTO booking(slot,person) VALUES(?,?) "
                           "ON CONFLICT(slot) DO NOTHING", (slot, person))
        if not entry.rowcount:
            return False
        db.execute("INSERT INTO reminder VALUES(?,?)", (entry.lastrowid, minutes))
        return True
