"""Signal-Logik: rechnet für jede Aktie und jeden Tag aus, welches Signal anschlägt.

Wird vom täglichen Radar UND vom Backtest benutzt, damit beide exakt
dieselben Regeln prüfen.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

NAMEN = {
    "volumen_ausreisser": "Volumen-Ausreißer",
    "hoch_52_wochen": "52-Wochen-Hoch",
    "golden_cross": "Golden Cross",
    "ueberverkauft_im_aufwaertstrend": "Überverkauft im Aufwärtstrend",
    "kurssprung": "Kurssprung zur Eröffnung",
    "relative_staerke": "Relative Stärke (Top der Liste)",
}


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    up = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    down = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / down.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def signale_einer_aktie(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """df braucht Spalten Open, High, Close, Volume. Gibt bool-Spalten je Signal zurück."""
    c, o, h, v = df["Close"], df["Open"], df["High"], df["Volume"]
    out = pd.DataFrame(index=df.index)
    s = cfg["signale"]

    vol20 = v.rolling(20).mean().shift(1)
    out["volumen_ausreisser"] = (v > s["volumen_ausreisser"]["faktor"] * vol20) & (c > c.shift(1))

    hoch_vorher = h.rolling(252).max().shift(1)
    out["hoch_52_wochen"] = c > hoch_vorher

    sma50, sma200 = c.rolling(50).mean(), c.rolling(200).mean()
    out["golden_cross"] = (sma50 > sma200) & (sma50.shift(1) <= sma200.shift(1))

    out["ueberverkauft_im_aufwaertstrend"] = (
        rsi(c) < s["ueberverkauft_im_aufwaertstrend"]["rsi_grenze"]
    ) & (c > sma200)

    out["kurssprung"] = (o / c.shift(1) - 1) * 100 >= s["kurssprung"]["prozent"]

    # Relative Stärke wird über alle Aktien hinweg berechnet (siehe unten); hier nur die Rendite
    out["_rendite_3m"] = c / c.shift(63) - 1
    return out


def alle_signale(kurse: dict[str, pd.DataFrame], cfg: dict) -> dict[str, pd.DataFrame]:
    """Signale für alle Aktien inkl. Relative Stärke (Ranking über die Watchlist)."""
    sig = {t: signale_einer_aktie(df, cfg) for t, df in kurse.items() if len(df) > 60}
    if not sig:
        return {}
    renditen = pd.DataFrame({t: d["_rendite_3m"] for t, d in sig.items()})
    rang = renditen.rank(axis=1, pct=True)
    grenze = 1 - cfg["signale"]["relative_staerke"]["top_anteil"]
    for t, d in sig.items():
        d["relative_staerke"] = (rang[t].reindex(d.index) > grenze).fillna(False)
        d.drop(columns="_rendite_3m", inplace=True)
        aktive = [k for k, v in cfg["signale"].items() if not v.get("aktiv", True)]
        d.drop(columns=[k for k in aktive if k in d.columns], inplace=True)
        d.fillna(False, inplace=True)
    return sig


def punktzahl(sig_df: pd.DataFrame, cfg: dict) -> pd.Series:
    gewichte = {k: v["gewicht"] for k, v in cfg["signale"].items() if v.get("aktiv", True)}
    return sum(sig_df[k].astype(int) * w for k, w in gewichte.items() if k in sig_df)
