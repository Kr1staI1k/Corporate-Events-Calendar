from __future__ import annotations

import sqlite3

from ..db import inserted_id, required
from ..domain.models import Category, Location, User


class UserRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    @staticmethod
    def _row(r: sqlite3.Row) -> User:
        return User(id=r["id"], email=r["email"], full_name=r["full_name"], role=r["role"])

    def add(self, email: str, full_name: str, role: str = "employee") -> User:
        cur = self.conn.execute(
            "INSERT INTO users(email, full_name, role) VALUES (?, ?, ?)", (email, full_name, role)
        )
        return required(self.get(inserted_id(cur)))

    def get(self, user_id: int) -> User | None:
        r = self.conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._row(r) if r else None

    def get_by_email(self, email: str) -> User | None:
        r = self.conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        return self._row(r) if r else None

    def list(self) -> list[User]:
        rows = self.conn.execute("SELECT * FROM users ORDER BY full_name").fetchall()
        return [self._row(r) for r in rows]

    def list_organizers(self) -> list[User]:
        rows = self.conn.execute(
            "SELECT * FROM users WHERE role IN ('organizer', 'admin') ORDER BY full_name"
        ).fetchall()
        return [self._row(r) for r in rows]

    def set_role(self, user_id: int, role: str) -> None:
        self.conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))


class CategoryRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    @staticmethod
    def _row(r: sqlite3.Row) -> Category:
        return Category(id=r["id"], name=r["name"], color=r["color"])

    def add(self, name: str, color: str = "#4f81bd") -> Category:
        cur = self.conn.execute("INSERT INTO categories(name, color) VALUES (?, ?)", (name, color))
        return required(self.get(inserted_id(cur)))

    def get(self, category_id: int) -> Category | None:
        r = self.conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
        return self._row(r) if r else None

    def list(self) -> list[Category]:
        rows = self.conn.execute("SELECT * FROM categories ORDER BY name").fetchall()
        return [self._row(r) for r in rows]


class LocationRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    @staticmethod
    def _row(r: sqlite3.Row) -> Location:
        return Location(id=r["id"], name=r["name"], address=r["address"], capacity=r["capacity"])

    def add(self, name: str, address: str | None = None, capacity: int | None = None) -> Location:
        cur = self.conn.execute(
            "INSERT INTO locations(name, address, capacity) VALUES (?, ?, ?)",
            (name, address, capacity),
        )
        return required(self.get(inserted_id(cur)))

    def get(self, location_id: int) -> Location | None:
        r = self.conn.execute("SELECT * FROM locations WHERE id = ?", (location_id,)).fetchone()
        return self._row(r) if r else None

    def list(self) -> list[Location]:
        rows = self.conn.execute("SELECT * FROM locations ORDER BY name").fetchall()
        return [self._row(r) for r in rows]
