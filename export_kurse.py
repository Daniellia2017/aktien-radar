"""Exportiert lange Kurshistorien (für Backtests). Wird nur manuell gestartet.

EXTRA: Aktien, die 2011 groß waren und sich teils schlecht entwickelt haben.
Damit wird der Backtest nicht nur an heutigen Gewinnern gemessen.
"""
import pandas as pd
import yaml
import yfinance as yf

EXTRA = ["INTC","IBM","GE","T","VZ","PFE","KO","PG","WMT","CSCO","ORCL","BA","MMM","CVX","WFC","C","BAC","GS","MRK","JNJ","PEP","MCD","DIS","HD","CAT","F","NKE","QCOM","TXN","MO","GILD","AMGN","BIIB","SLB","COP","CVS","WBA","EBAY","HPQ","XRX","LHA.DE","TKA.DE","SDF.DE","LXS.DE","EVK.DE","FME.DE","PUM.DE","BOSS.DE","DWNI.DE","LEG.DE","NDA.DE","1COV.DE","KGX.DE","PSM.DE","UN01.DE","SZG.DE","FRA.DE","HOT.DE","WCH.DE","AIXA.DE"]

cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
tickers = list(dict.fromkeys(cfg["watchlist"] + EXTRA + ["^GDAXI", "^GSPC", "EXS1.DE", "SPY"]))
roh = yf.download(tickers, start="2010-01-01", interval="1d", group_by="ticker",
                  auto_adjust=True, progress=False, threads=True)
teile = []
for t in tickers:
    try:
        df = roh[t][["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
    except KeyError:
        continue
    df = df.reset_index().rename(columns={"Date": "datum"})
    df["ticker"] = t
    teile.append(df)
alle = pd.concat(teile)
alle.to_csv("daten/kurse.csv.gz", index=False, compression="gzip", float_format="%.4f")
print(alle.groupby("ticker")["datum"].agg(["min", "max", "count"]).to_string())
