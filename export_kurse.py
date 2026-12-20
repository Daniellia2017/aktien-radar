"""Exportiert lange Kurshistorien (für Backtests). Wird nur manuell gestartet."""
import pandas as pd
import yaml
import yfinance as yf

cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
tickers = cfg["watchlist"] + ["^GDAXI", "^GSPC", "EXS1.DE", "SPY"]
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
