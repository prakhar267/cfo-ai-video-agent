"""Consistent number formatting for narration, slides and chat (CFO style)."""
from __future__ import annotations


def money(v: float, signed: bool = False) -> str:
    sign = ""
    if signed:
        sign = "+" if v >= 0 else "-"
    elif v < 0:
        sign = "-"
    a = abs(v)
    if a >= 1e6:
        s = f"${a / 1e6:.2f}M"
    elif a >= 1e3:
        s = f"${a / 1e3:.1f}K"
    else:
        s = f"${a:,.0f}"
    return sign + s


def pct(v: float | None, signed: bool = True) -> str:
    if v is None:
        return "n/a"
    return f"{v:+.1f}%" if signed else f"{v:.1f}%"


def pp(v: float) -> str:
    return f"{v:+.1f} pp"


def delta_phrase(delta: float, pct_v: float | None) -> str:
    """'+$28.7K (+1.0%)'"""
    return f"{money(delta, signed=True)} ({pct(pct_v)})"


def direction(delta: float, up: str = "increased", down: str = "decreased", flat: str = "was flat") -> str:
    if abs(delta) < 1e-9:
        return flat
    return up if delta > 0 else down
