"""BACKTEST – hätten die Regeln in der Vergangenheit Geld verdient?

Spielt die letzten X Jahre Tag für Tag durch: jeden Tag die Top-Treffer des Radars,
jeder Trade exakt nach Plan (Einstieg nächster Tag, Stopp, Ziel, max. 20 Tage), inkl. Gebühren.
Vergleich: einfach die ganze Watchlist kaufen und liegen lassen.

Ehrliche Grenzen (stehen auch im Dashboard):
  - Die Watchlist sind die HEUTIGEN Gewinner-Unternehmen (Survivorship-Bias) -> schönt das Ergebnis.
  - Parallele Trades werden nicht durch das Kapital begrenzt.
  - Ein gutes Backtest-Ergebnis ist ein Hinweis, kein Beweis. Beweis ist nur der Live-Vergleich.

Aufruf:  python backtest.py   bzw.  python backtest.py --demo
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from daten import demo_kurse, lade_kurse
from handel import simuliere
from radar import BACKTEST_JSON, lade_config
from signale import NAMEN, alle_signale, punktzahl


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args()
    cfg = lade_config()
    jahre = cfg["backtest"]["jahre"]
    kurse = demo_kurse(cfg["watchlist"], jahre=jahre) if a.demo else lade_kurse(cfg["watchlist"], jahre=jahre)
    sig = alle_signale(kurse, cfg)

    # Punkte je Tag und Aktie -> jeden Tag die besten N
    punkte = pd.DataFrame({t: punktzahl(d, cfg) for t, d in sig.items()}).fillna(0)
    punkte = punkte.iloc[252:]  # erstes Jahr als Vorlauf für 52-Wochen- und 200-Tage-Werte
    trades = []
    for tag, zeile in punkte.iterrows():
        kandidaten = zeile[zeile >= cfg["mindest_punktzahl"]].sort_values(ascending=False).head(cfg["max_treffer"])
        for t in kandidaten.index:
            e = simuliere(kurse[t], tag, cfg)
            if e and not e["offen"]:
                trades.append({"tag": tag, "ticker": t, **e})
    tr = pd.DataFrame(trades)

    # Einzelsignale: durchschnittliche Rendite 5/20/60 Tage nach dem Signal vs. jeder beliebige Tag
    je_signal = []
    for k in [k for k, v in cfg["signale"].items() if v.get("aktiv", True)]:
        r = {h: [] for h in cfg["backtest"]["haltedauern"]}
        basis = {h: [] for h in cfg["backtest"]["haltedauern"]}
        for t, d in sig.items():
            c = kurse[t]["Close"]
            for h in r:
                fwd = (c.shift(-h) / c - 1).iloc[252:]
                basis[h].append(fwd.dropna())
                r[h].append(fwd[d[k].iloc[252:]].dropna())
        zeile = {"signal": NAMEN[k], "anzahl": int(sum(len(x) for x in r[cfg["backtest"]["haltedauern"][0]]))}
        for h in r:
            s, b = pd.concat(r[h]), pd.concat(basis[h])
            zeile[f"plus_{h}t"] = round(float(s.mean() * 100), 2) if len(s) else None
            zeile[f"basis_{h}t"] = round(float(b.mean() * 100), 2)
        je_signal.append(zeile)

    # Vergleich: Watchlist gleichgewichtet kaufen und halten über denselben Zeitraum
    start = punkte.index[0]
    bh = np.mean([float(df["Close"].iloc[-1] / df["Close"].loc[start:].iloc[0] - 1)
                  for df in kurse.values() if start in df.index or df.index[0] <= start])
    kapital = cfg["trading"]["kapital_euro"]

    if len(tr):
        tr = tr.sort_values("ausstieg_tag")
        kurve = tr.groupby("ausstieg_tag")["gewinn_euro"].sum().cumsum()
        schritt = max(1, len(kurve) // 150)
        ergebnis = {
            "zeitraum": f"{start:%m/%Y} – {punkte.index[-1]:%m/%Y}",
            "trades": len(tr),
            "trefferquote_prozent": round(float((tr["gewinn_euro"] > 0).mean() * 100), 1),
            "schnitt_je_trade_euro": round(float(tr["gewinn_euro"].mean()), 2),
            "gewinn_gesamt_euro": round(float(tr["gewinn_euro"].sum()), 2),
            "ausstiege": tr["grund"].value_counts().to_dict(),
            "kaufen_halten_prozent": round(bh * 100, 1),
            "kaufen_halten_euro": round(bh * kapital, 2),
            "kurve": [{"tag": k, "summe": round(float(v), 2)} for k, v in kurve.iloc[::schritt].items()],
        }
    else:
        ergebnis = {"zeitraum": "", "trades": 0}
    ergebnis["je_signal"] = je_signal
    ergebnis["demo"] = a.demo

    BACKTEST_JSON.parent.mkdir(exist_ok=True)
    BACKTEST_JSON.write_text(json.dumps(ergebnis, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in ergebnis.items() if k != "kurve"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
