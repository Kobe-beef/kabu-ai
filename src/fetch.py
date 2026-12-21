"""① 株価データを取得する（Yahoo Finance / 無料）"""
import pandas as pd
import yfinance as yf

MARKET_TICKER = "^N225"  # 日経平均（市場全体の地合いを見るため）


def load_watchlist(path="watchlist.csv"):
    """監視銘柄リスト（code,name）を読み込む"""
    return pd.read_csv(path, dtype=str)


def fetch_prices(codes, period="3y", min_rows=200):
    """銘柄ごとの日足（始値・高値・安値・終値・出来高）を辞書で返す。min_rows日分ない銘柄は外す"""
    tickers = list(codes) + [MARKET_TICKER]
    raw = yf.download(tickers, period=period, interval="1d",
                      group_by="ticker", auto_adjust=True, progress=False, threads=True)
    prices = {}
    for t in tickers:
        try:
            df = raw[t].dropna(how="all")
        except KeyError:
            print(f"[警告] {t} のデータが取得できませんでした")
            continue
        if len(df) < min_rows:
            print(f"[警告] {t} のデータが少なすぎるためスキップします（{len(df)}日分）")
            continue
        prices[t] = df[["Open", "High", "Low", "Close", "Volume"]]
    return prices
