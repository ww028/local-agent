"""Local extension identity only. Raw bearer tokens and page data are never persisted here."""

import hashlib


class BrowserPairingStore:
    def __init__(self, conn):
        self.conn = conn
        with conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS browser_pairing (singleton INTEGER PRIMARY KEY CHECK(singleton=1), origin TEXT NOT NULL, token_hash TEXT NOT NULL)"
            )

    def load(self):
        row = self.conn.execute(
            "SELECT origin,token_hash FROM browser_pairing WHERE singleton=1"
        ).fetchone()
        return dict(row) if row else None

    def save(self, origin, token):
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO browser_pairing VALUES (1,?,?)",
                (origin, hashlib.sha256(token.encode()).hexdigest()),
            )

    def clear(self):
        with self.conn:
            self.conn.execute("DELETE FROM browser_pairing")
