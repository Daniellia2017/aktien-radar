"""Kursdaten holen. Quelle: Yahoo Finance über das kostenlose Paket yfinance.

Im Demo-Modus (--demo) werden künstliche Kurse erzeugt, damit man alles
ohne Internet ausprobieren kann.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def lade_kurse(tickers: list[str], jahre: int = 2) -> dict[str, pd.DataFrame]:
    import yfinance as yf

    roh = yf.download(
        tickers, period=f"{jahre}y", interval="1d", group_by="ticker",
        auto_adjust=True, progress=False, threads=True,
    )
    kurse = {}
    for t in tickers:
        try:
            df = roh[t] if len(tickers) > 1 else roh
            df = df.dropna(subset=["Close"])
            if len(df) > 60:
                kurse[t] = df[["Open", "High", "Low", "Close", "Volume"]]
        except KeyError:
            pass
    fehlend = sorted(set(tickers) - set(kurse))
    if fehlend:
        print(f"Hinweis: keine Daten für {', '.join(fehlend)}")
    return kurse


def lade_news(ticker: str, max_anzahl: int = 4) -> list[str]:
    """Aktuelle Schlagzeilen zu einer Aktie (kann leer sein)."""
    try:
        import yfinance as yf

        titel = []
        for n in (yf.Ticker(ticker).news or [])[:max_anzahl]:
            inhalt = n.get("content", n)
            t = inhalt.get("title")
            if t:
                titel.append(t)
        return titel
    except Exception:
        return []


def naechste_zahlen(ticker: str) -> str | None:
    """Termin der nächsten Quartalszahlen (falls Yahoo ihn kennt)."""
    try:
        import yfinance as yf

        cal = yf.Ticker(ticker).calendar
        termine = cal.get("Earnings Date") if isinstance(cal, dict) else None
        if termine:
            return pd.Timestamp(termine[0]).date().isoformat()
    except Exception:
        pass
    return None


def demo_kurse(tickers: list[str], jahre: int = 2, seed: int = 7) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    tage = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=252 * jahre)
    kurse = {}
    for t in tickers:
        drift = rng.normal(0.0003, 0.0004)
        r = rng.normal(drift, 0.018, len(tage))
        close = 100 * np.exp(np.cumsum(r))
        open_ = close * np.exp(rng.normal(0, 0.006, len(tage)))
        high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.006, len(tage))))
        low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.006, len(tage))))
        vol = rng.lognormal(14, 0.35, len(tage))
        # ein paar Ausreißer einstreuen, damit Signale sichtbar werden
        for i in rng.choice(len(tage), 6, replace=False):
            vol[i] *= 4
        kurse[t] = pd.DataFrame(
            {"Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol}, index=tage
        )
    return kurse
