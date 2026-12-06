"""Thin data-access layer over the reporting warehouse.

POC: SQLite file produced by ``cfo_agent.data.synthetic``.
Production: point this at the existing GCP database the QuickBooks
extraction populates (Cloud SQL Postgres / BigQuery). Only the SQL in this file
touches the database, so swapping engines is a one-file change.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from functools import lru_cache
from pathlib import Path

from cfo_agent.periods import ym

DEFAULT_DB = Path(os.environ.get("CFO_DB", Path(__file__).resolve().parent.parent / "data" / "warehouse.db"))


class Warehouse:
    def __init__(self, path: Path | str = DEFAULT_DB):
        self.path = Path(path)
        if not self.path.exists():
            from cfo_agent.data.synthetic import build
            build(self.path)
        self._local = threading.local()
        meta = dict(self._q("SELECT key, value FROM meta"))
        y, m = map(int, meta["last_month"].split("-"))
        self.last_month = ym(y, m)
        y, m = map(int, meta["first_month"].split("-"))
        self.first_month = ym(y, m)
        self.source = meta.get("source", "")
        self.companies = {r[0]: r[1] for r in self._q("SELECT company_id, name FROM dim_company ORDER BY company_id")}
        self.company_first = {r[0]: r[1] for r in self._q("SELECT company_id, first_month FROM dim_company")}
        self.accounts = {r[0]: {"category": r[1], "group": r[2], "sort": r[3]}
                         for r in self._q("SELECT account, category, account_group, sort FROM dim_account")}
        self._cache: dict = {}

    # -- connection per thread (FastAPI runs handlers in a threadpool) --
    def _con(self) -> sqlite3.Connection:
        con = getattr(self._local, "con", None)
        if con is None:
            con = sqlite3.connect(self.path, check_same_thread=False)
            self._local.con = con
        return con

    def _q(self, sql: str, params: tuple = ()) -> list[tuple]:
        return self._con().execute(sql, params).fetchall()

    # -- core queries --
    def account_totals(self, start: int, end: int, company: str | None = None) -> dict[str, float]:
        """Sum by account for months [start, end]."""
        key = ("acct", start, end, company)
        if key not in self._cache:
            sql = "SELECT account, SUM(amount) FROM fact_gl WHERE ym BETWEEN ? AND ?"
            params: tuple = (start, end)
            if company:
                sql += " AND company_id = ?"
                params += (company,)
            self._cache[key] = {a: v for a, v in self._q(sql + " GROUP BY account", params)}
        return self._cache[key]

    def by_company(self, start: int, end: int, accounts: list[str]) -> dict[str, float]:
        marks = ",".join("?" * len(accounts))
        sql = (f"SELECT company_id, SUM(amount) FROM fact_gl WHERE ym BETWEEN ? AND ? "
               f"AND account IN ({marks}) GROUP BY company_id")
        return {c: v for c, v in self._q(sql, (start, end, *accounts))}

    def by_customer(self, start: int, end: int, accounts: list[str], company: str | None = None) -> dict[str, float]:
        marks = ",".join("?" * len(accounts))
        sql = (f"SELECT c.name || ' (' || f.company_id || ')', SUM(f.amount) FROM fact_gl f "
               f"JOIN dim_customer c USING (customer_id) WHERE f.ym BETWEEN ? AND ? AND f.account IN ({marks})")
        params: tuple = (start, end, *accounts)
        if company:
            sql += " AND f.company_id = ?"
            params += (company,)
        return {n: v for n, v in self._q(sql + " GROUP BY 1", params)}

    def monthly_totals(self, company: str | None = None) -> dict[int, dict[str, float]]:
        """{ym: {account: amount}} for every month - used for history / ranking."""
        key = ("monthly", company)
        if key not in self._cache:
            sql = "SELECT ym, account, SUM(amount) FROM fact_gl"
            params: tuple = ()
            if company:
                sql += " WHERE company_id = ?"
                params = (company,)
            out: dict[int, dict[str, float]] = {}
            for t, a, v in self._q(sql + " GROUP BY ym, account", params):
                out.setdefault(t, {})[a] = v
            self._cache[key] = out
        return self._cache[key]

    # -- management commentary (the "why") --
    def add_commentary(self, period: str, note: str, company: str | None = None,
                       account_group: str | None = None, author: str = "Finance") -> int:
        con = self._con()
        cur = con.execute("INSERT INTO management_commentary (period, company_id, account_group, note, author) "
                          "VALUES (?,?,?,?,?)", (period, company, account_group, note, author))
        con.commit()
        return int(cur.lastrowid)

    def commentary(self, period: str | None = None) -> list[dict]:
        sql = "SELECT id, period, company_id, account_group, note, author, created_at FROM management_commentary"
        params: tuple = ()
        if period:
            sql += " WHERE period = ?"
            params = (period,)
        cols = ["id", "period", "company", "account_group", "note", "author", "created_at"]
        return [dict(zip(cols, r)) for r in self._q(sql + " ORDER BY id DESC", params)]


@lru_cache(maxsize=1)
def get_warehouse() -> Warehouse:
    return Warehouse()
