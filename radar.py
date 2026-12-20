"""AKTIEN-RADAR – tägliche Morgen-Auswertung.

Ablauf:
  1. Kurse der Watchlist laden
  2. Signale prüfen und Punkte vergeben
  3. Top-Treffer anreichern: Trade-Plan, Quartalszahlen-Termin, Schlagzeilen
  4. KI schreibt eine kurze Einordnung (optional)
  5. Dashboard-Daten schreiben (docs/daten.json -> App auf dem Handy)
  6. Kurzmeldung per Telegram (optional)
  7. Treffer ins Journal schreiben und Bilanz der bisherigen Treffer rechnen

Aufruf:
  python radar.py            echter Lauf
  python radar.py --demo     Probelauf mit künstlichen Daten, ohne Internet
  python radar.py --trocken  echte Daten, aber nichts senden und kein Journal
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import yaml

from io import StringIO

from krypto import entschluesseln, verschluesseln
from daten import demo_kurse, lade_kurse, lade_news, naechste_zahlen
from handel import atr, plan, simuliere
from signale import NAMEN, alle_signale, punktzahl, rsi

BASIS = Path(__file__).parent
JOURNAL = BASIS / "daten" / "journal.enc"
DASHBOARD_JSON = BASIS / "docs" / "daten.json"        # nur Demo, unverschlüsselt
DASHBOARD_ENC = BASIS / "docs" / "daten.enc.json"     # echte Daten, verschlüsselt
BACKTEST_JSON = BASIS / "daten" / "backtest.json"


def lade_config() -> dict:
    with open(BASIS / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def chart_daten(df: pd.DataFrame, tage: int = 130) -> dict:
    c = df["Close"]
    s50, s200 = c.rolling(50).mean(), c.rolling(200).mean()
    t = df.index[-tage:]
    r = lambda s: [None if pd.isna(x) else round(float(x), 2) for x in s.loc[t]]
    return {"tage": [d.strftime("%d.%m.") for d in t], "kurs": r(c), "sma50": r(s50), "sma200": r(s200)}


def treffer_ermitteln(kurse: dict, cfg: dict) -> list[dict]:
    sig = alle_signale(kurse, cfg)
    treffer = []
    for t, d in sig.items():
        p = int(punktzahl(d.iloc[[-1]], cfg).iloc[0])
        if p < cfg["mindest_punktzahl"]:
            continue
        df, letzter = kurse[t], d.iloc[-1]
        c = df["Close"]
        treffer.append({
            "ticker": t,
            "datum": c.index[-1].date().isoformat(),
            "punkte": p,
            "signale": [NAMEN[k] for k in d.columns if bool(letzter[k])],
            "kurs": round(float(c.iloc[-1]), 2),
            "tag_prozent": round(float((c.iloc[-1] / c.iloc[-2] - 1) * 100), 1),
            "monate3_prozent": round(float((c.iloc[-1] / c.iloc[-64] - 1) * 100), 1) if len(c) > 64 else None,
            "rsi": round(float(rsi(c).iloc[-1])),
            "plan": plan(float(c.iloc[-1]), float(atr(df).iloc[-1]), cfg),
            "chart": chart_daten(df),
        })
    treffer = [t for t in treffer if not t["plan"]["zu_teuer"]]  # nur, was mit deinem Topf kaufbar ist
    treffer.sort(key=lambda x: (x["punkte"], x["tag_prozent"]), reverse=True)
    return treffer[: cfg["max_treffer"]]


def demo_journal(kurse: dict, cfg: dict, tage: int = 90) -> pd.DataFrame:
    """Nur für --demo: tut so, als liefe das Radar schon seit 90 Tagen."""
    sig = alle_signale(kurse, cfg)
    pk = pd.DataFrame({t: punktzahl(d, cfg) for t, d in sig.items()}).fillna(0).iloc[-tage:]
    zeilen = []
    for tag, z in pk.iterrows():
        for t in z[z >= cfg["mindest_punktzahl"]].sort_values(ascending=False).head(cfg["max_treffer"]).index:
            zeilen.append({"datum": tag.date().isoformat(), "ticker": t})
    return pd.DataFrame(zeilen)


def bilanz(kurse: dict, cfg: dict, journal: pd.DataFrame | None = None) -> dict:
    """Was wäre aus allen bisherigen Radar-Treffern geworden, wenn man stur nach Plan gehandelt hätte?"""
    if journal is None:
        if not JOURNAL.exists():
            return {"abgeschlossen": 0, "offen": 0, "kurve": [], "letzte": []}
        journal = journal_lesen()
    j = journal
    trades = []
    for _, z in j.iterrows():
        df = kurse.get(z["ticker"])
        if df is None:
            continue
        tag = pd.Timestamp(z["datum"])
        if tag not in df.index:
            continue
        e = simuliere(df, tag, cfg)
        if e:
            trades.append({"datum": z["datum"], "ticker": z["ticker"], **e})
    zu = [t for t in trades if not t["offen"]]
    kurve, summe = [], 0.0
    for t in sorted(zu, key=lambda x: x["ausstieg_tag"]):
        summe += t["gewinn_euro"]
        kurve.append({"tag": t["ausstieg_tag"], "summe": round(summe, 2)})
    # Prüfpunkt: Radar nach N Trades gegen den DAX im selben Zeitraum
    n = cfg["pruefpunkt"]["trades"]
    pruef = {"ziel_trades": n, "trades": min(len(zu), n), "status": "laeuft"}
    dax = kurse.get(cfg["pruefpunkt"]["vergleich"])
    if zu and dax is not None and len(j):
        erste = sorted(zu, key=lambda x: x["ausstieg_tag"])[:n]
        start, ende = pd.Timestamp(j["datum"].min()), pd.Timestamp(erste[-1]["ausstieg_tag"])
        d = dax["Close"]
        d_start, d_ende = d.loc[:start], d.loc[:ende]
        if len(d_start) and len(d_ende):
            pruef["dax_prozent"] = round(float(d_ende.iloc[-1] / d_start.iloc[-1] - 1) * 100, 1)
        pruef["radar_prozent"] = round(sum(t["gewinn_euro"] for t in erste) / cfg["trading"]["kapital_euro"] * 100, 1)
        if len(erste) >= n and "dax_prozent" in pruef:
            pruef["status"] = "bestanden" if pruef["radar_prozent"] > pruef["dax_prozent"] else "durchgefallen"
    return {
        "pruefpunkt": pruef,
        "abgeschlossen": len(zu),
        "offen": len(trades) - len(zu),
        "trefferquote_prozent": round(sum(t["gewinn_euro"] > 0 for t in zu) / len(zu) * 100) if zu else None,
        "gewinn_gesamt_euro": round(summe, 2),
        "kurve": kurve,
        "letzte": sorted(trades, key=lambda x: x["datum"], reverse=True)[:15],
    }


def ki_einordnung(treffer: list[dict], cfg: dict) -> str | None:
    key = os.getenv("ANTHROPIC_API_KEY")
    if not (cfg["ki"]["aktiv"] and key and treffer):
        return None
    prompt = (
        "Du bist ein nüchterner, kritischer Trading-Analyst. Ein regelbasierter Screener hat heute "
        "diese Aktien markiert. Daten: Kennzahlen, Trade-Plan, Termin der nächsten Quartalszahlen, "
        "Schlagzeilen.\n"
        "Schreib für jede Aktie 2–3 Sätze auf Deutsch: wahrscheinlicher Auslöser (nur aus den "
        "Schlagzeilen ableiten, nichts erfinden), was für einen kurzfristigen Trade spricht, größtes "
        "Risiko. Wenn Quartalszahlen in den nächsten 10 Tagen anstehen, weise auf das Zahlen-Risiko hin. "
        "Ende mit 'Fokus heute:' und der "
        "einen Aktie mit dem besten Verhältnis aus Chance und Risiko – oder 'heute keine', wenn nichts "
        "überzeugt. Keine erfundenen Kursziele. Reiner Text, kein Markdown, max. 1.500 Zeichen.\n\n"
    )
    for t in treffer:
        info = {k: v for k, v in t.items() if k != "chart"}
        prompt += json.dumps(info, ensure_ascii=False) + "\n\n"
    try:
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": cfg["ki"]["modell"], "max_tokens": cfg["ki"]["max_tokens"],
                  "messages": [{"role": "user", "content": prompt}]},
            timeout=90,
        )
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"]).strip()
    except Exception as e:
        return f"(KI-Einordnung fehlgeschlagen: {e})"


def telegram_text(treffer: list[dict], einordnung: str | None, stand: str) -> str:
    if not treffer:
        return f"AKTIEN-RADAR {stand}\nHeute keine Kandidaten über der Mindestpunktzahl. Auch das ist eine Info."
    z = [f"AKTIEN-RADAR {stand}"]
    for i, t in enumerate(treffer, 1):
        p = t["plan"]
        z.append(
            f"\n{i}. {t['ticker']} – {t['punkte']} Pkt. – {', '.join(t['signale'])}\n"
            f"   Kurs {t['kurs']} | Stopp {p['stopp']} | Ziel {p['ziel']} | {p['stueck']} Stk."
            + (f"\n   Zahlen am {t['zahlen_termin']}" if t.get("zahlen_termin") else "")
        )
    if einordnung:
        z.append(f"\n{einordnung}")
    return "\n".join(z)


def telegram_senden(text: str) -> None:
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not (token and chat):
        print("Telegram nicht eingerichtet – übersprungen.")
        return
    for teil in [text[i:i + 3900] for i in range(0, len(text), 3900)]:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat, "text": teil}, timeout=30).raise_for_status()


def passwort() -> str:
    pw = os.getenv("RADAR_PASSWORT")
    if not pw:
        raise SystemExit("RADAR_PASSWORT fehlt (GitHub-Secret). Ohne Passwort werden keine echten Daten veröffentlicht.")
    return pw


def journal_lesen() -> pd.DataFrame:
    return pd.read_csv(StringIO(entschluesseln(JOURNAL.read_text(), passwort())))


def journal_schreiben(treffer: list[dict]) -> None:
    if not treffer:
        return
    JOURNAL.parent.mkdir(exist_ok=True)
    neu = pd.DataFrame([{"datum": t["datum"], "ticker": t["ticker"], "punkte": t["punkte"],
                         "kurs": t["kurs"], "signale": " | ".join(t["signale"])} for t in treffer])
    if JOURNAL.exists():
        neu = pd.concat([journal_lesen(), neu]).drop_duplicates(subset=["datum", "ticker"], keep="last")
    JOURNAL.write_text(verschluesseln(neu.to_csv(index=False), passwort()))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--trocken", action="store_true")
    a = ap.parse_args()

    cfg = lade_config()
    if not (a.demo or a.trocken):
        passwort()  # früh abbrechen, bevor etwas unverschlüsselt entsteht
    alle = cfg["watchlist"] + [cfg["pruefpunkt"]["vergleich"]]
    kurse = demo_kurse(alle) if a.demo else lade_kurse(alle, jahre=2)
    vergleich = kurse.pop(cfg["pruefpunkt"]["vergleich"], None)
    if a.demo:
        cfg["mindest_punktzahl"] = 1  # damit die Demo etwas zeigt
    treffer = treffer_ermitteln(kurse, cfg)

    if not a.demo:
        for t in treffer:
            t["news"] = lade_news(t["ticker"])
            t["zahlen_termin"] = naechste_zahlen(t["ticker"])

    einordnung = None if a.demo else ki_einordnung(treffer, cfg)
    if not (a.demo or a.trocken):
        journal_schreiben(treffer)

    stand = datetime.now(ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y %H:%M")
    paket = {
        "stand": stand,
        "demo": a.demo,
        "kapital_euro": cfg["trading"]["kapital_euro"],
        "risiko_prozent": cfg["trading"]["risiko_pro_trade_prozent"],
        "treffer": treffer,
        "einordnung": einordnung,
        "bilanz": bilanz({**kurse, cfg["pruefpunkt"]["vergleich"]: vergleich} if vergleich is not None else kurse,
                         cfg, demo_journal(kurse, cfg) if a.demo else None),
        "backtest": json.loads(BACKTEST_JSON.read_text(encoding="utf-8")) if BACKTEST_JSON.exists() else None,
    }
    DASHBOARD_JSON.parent.mkdir(exist_ok=True)
    inhalt = json.dumps(paket, ensure_ascii=False, indent=1)
    if a.demo:
        DASHBOARD_JSON.write_text(inhalt, encoding="utf-8")
    elif not a.trocken:
        DASHBOARD_ENC.write_text(verschluesseln(inhalt, passwort()), encoding="utf-8")

    text = telegram_text(treffer, einordnung, stand)
    print(text)
    if not (a.demo or a.trocken):
        telegram_senden(text)


if __name__ == "__main__":
    main()
