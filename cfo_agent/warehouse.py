"""Thin data-access layer over the reporting warehouse.

POC: SQLite file produced by ``cfo_agent.data.synthetic``.
Production: point this at the existing GCP database the QuickBooks
extraction populates (Cloud SQL Postgres / BigQuery). Only the SQL in this file
touches the database, so swapping engines is a one-file change.
"""
from __future__ import annotations

import hashlib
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

    # -- aged receivables --
    AR_BUCKETS = ("Current", "1-30 days", "31-60 days", "61-90 days", "Over 90 days")

    def aged_receivables(self, as_of: int, company: str | None = None) -> dict:
        """Open customer balances at the end of month ``as_of``, split into ageing buckets.

        POC: the synthetic ledger has no invoices, so balances are derived deterministically from each
        customer's last four months of revenue (a hashed share of each month is still unpaid, and a few
        slow payers carry an older balance). Production: read the QuickBooks AgedReceivables report.
        """
        key = ("ar", as_of, company)
        if key in self._cache:
            return self._cache[key]
        income = [a for a, m in self.accounts.items() if m["category"] == "income"]
        marks = ",".join("?" * len(income))
        sql = (f"SELECT f.customer_id, c.name, f.company_id, f.ym, SUM(f.amount) FROM fact_gl f "
               f"JOIN dim_customer c USING (customer_id) WHERE f.ym BETWEEN ? AND ? AND f.account IN ({marks})")
        params: tuple = (as_of - 3, as_of, *income)
        if company:
            sql += " AND f.company_id = ?"
            params += (company,)
        rev: dict[int, dict] = {}
        for cid, name, co, t, v in self._q(sql + " GROUP BY 1, 2, 3, 4", params):
            r = rev.setdefault(cid, {"name": name, "company": co, "m": {}})
            r["m"][as_of - t] = v  # 0 = this month, 3 = three months ago

        def u(cid: int, salt: str) -> float:  # stable pseudo-random number in [0, 1)
            h = hashlib.md5(f"{cid}:{as_of}:{salt}".encode()).digest()
            return int.from_bytes(h[:4], "big") / 2 ** 32

        totals = dict.fromkeys(self.AR_BUCKETS, 0.0)
        customers = []
        for cid, r in rev.items():
            m = r["m"]
            b = [max(0.0, m.get(0, 0)) * (0.50 + 0.30 * u(cid, "c")),
                 max(0.0, m.get(1, 0)) * (0.08 + 0.30 * u(cid, "1")),
                 max(0.0, m.get(2, 0)) * (0.02 + 0.16 * u(cid, "2")),
                 max(0.0, m.get(3, 0)) * 0.10 * u(cid, "3"),
                 (sum(max(0.0, v) for v in m.values()) / 4) * (0.5 * u(cid, "9") if u(cid, "s") < 0.2 else 0.0)]
            bal = sum(b)
            if bal < 1:
                continue
            for name, v in zip(self.AR_BUCKETS, b):
                totals[name] += v
            customers.append({"customer": f"{r['name']} ({r['company']})", "company": r["company"],
                              "balance": bal, "overdue": bal - b[0], "buckets": dict(zip(self.AR_BUCKETS, b))})
        customers.sort(key=lambda c: -c["balance"])
        total = sum(totals.values())
        out = {"as_of": as_of, "company": company, "total": total, "overdue": total - totals["Current"],
               "buckets": [{"name": k, "amount": v, "pct": 100 * v / total if total else 0.0} for k, v in totals.items()],
               "customers": customers}
        self._cache[key] = out
        return out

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
