"""Trade-Plan (Stopp, Ziel, Stückzahl) und Simulation eines Trades.

Regel für jeden Trade – im Radar, im Backtest und in der Bilanz identisch:
  Einstieg  : Eröffnungskurs des nächsten Handelstags
  Stopp     : Einstieg minus stopp_atr x ATR  (ATR = durchschnittliche Tagesschwankung, 14 Tage)
  Ziel      : Einstieg plus  ziel_atr  x ATR
  Ausstieg  : Stopp oder Ziel erreicht, sonst spätestens nach max_tage Handelstagen zum Schluss
  Stückzahl : so, dass beim Stopp höchstens risiko_pro_trade_prozent des Kapitals verloren gehen
"""
from __future__ import annotations

import math

import pandas as pd


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    vorher = df["Close"].shift(1)
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - vorher).abs(), (df["Low"] - vorher).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()


def plan(kurs: float, atr_wert: float, cfg: dict) -> dict:
    t = cfg["trading"]
    stopp = kurs - t["stopp_atr"] * atr_wert
    ziel = kurs + t["ziel_atr"] * atr_wert
    risiko_euro = t["kapital_euro"] * t["risiko_pro_trade_prozent"] / 100
    stueck = math.floor(risiko_euro / max(kurs - stopp, 1e-9))
    stueck = min(stueck, math.floor(t["kapital_euro"] * t["max_anteil_pro_trade"] / kurs))
    gebuehr = 2 * t["gebuehr_pro_order_euro"]
    einsatz = stueck * kurs
    return {
        "einstieg_ca": round(kurs, 2),
        "stopp": round(stopp, 2),
        "ziel": round(ziel, 2),
        "stueck": int(stueck),
        "einsatz_euro": round(einsatz, 2),
        "max_verlust_euro": round(stueck * (kurs - stopp) + gebuehr, 2),
        "chance_euro": round(stueck * (ziel - kurs) - gebuehr, 2),
        "gebuehren_anteil_prozent": round(gebuehr / einsatz * 100, 1) if einsatz else None,
        "zu_teuer": stueck == 0,
    }


def simuliere(df: pd.DataFrame, signal_tag: pd.Timestamp, cfg: dict, max_tage: int = 20) -> dict | None:
    """Spielt einen Trade ab dem Tag nach dem Signal durch. None, wenn noch zu wenig Daten."""
    idx = df.index.get_indexer([signal_tag])[0]
    if idx < 0 or idx + 1 >= len(df):
        return None
    a = atr(df).iloc[idx]
    if pd.isna(a):
        return None
    einstieg = float(df["Open"].iloc[idx + 1])
    p = plan(einstieg, float(a), cfg)
    if p["zu_teuer"]:
        return None
    ende = min(idx + 1 + max_tage, len(df))
    ausstieg, grund, tag = None, None, None
    for j in range(idx + 1, ende):
        lo, hi = df["Low"].iloc[j], df["High"].iloc[j]
        if lo <= p["stopp"]:          # Stopp zuerst prüfen (vorsichtige Annahme)
            ausstieg, grund = min(p["stopp"], df["Open"].iloc[j]), "Stopp"
        elif hi >= p["ziel"]:
            ausstieg, grund = max(p["ziel"], df["Open"].iloc[j]), "Ziel"
        if ausstieg is not None:
            tag = df.index[j]
            break
    if ausstieg is None:
        if ende - (idx + 1) < max_tage:
            return {"offen": True, "einstieg": einstieg, "aktuell": float(df["Close"].iloc[-1]), **p}
        ausstieg, grund, tag = float(df["Close"].iloc[ende - 1]), "Zeit", df.index[ende - 1]
    gebuehr = 2 * cfg["trading"]["gebuehr_pro_order_euro"]
    gewinn = p["stueck"] * (ausstieg - einstieg) - gebuehr
    return {
        "offen": False, "einstieg": round(einstieg, 2), "ausstieg": round(float(ausstieg), 2),
        "grund": grund, "ausstieg_tag": tag.date().isoformat(),
        "gewinn_euro": round(gewinn, 2), "rendite_prozent": round(gewinn / (p["stueck"] * einstieg) * 100, 2),
    }
