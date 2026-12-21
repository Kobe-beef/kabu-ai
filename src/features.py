"""② AIに渡す「テクニカル指標」を計算する"""
import numpy as np
import pandas as pd

HORIZON = 5  # 何営業日後に上がっているかを予測するか

FEATURES = [
    "ret_1", "ret_5", "ret_20", "ma5_ratio", "ma25_ratio", "ma75_ratio",
    "rsi14", "vol20", "volume_ratio", "macd_hist", "mkt_ret_5", "mkt_ret_20",
]


def rsi(close, n=14):
    diff = close.diff()
    up = diff.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    down = (-diff.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / down.replace(0, np.nan))


def make_features(df, market_close):
    """1銘柄分の株価から指標を計算。最後の列 target は『5日後に上がったか(1/0)』"""
    c, v = df["Close"], df["Volume"]
    out = pd.DataFrame(index=df.index)
    out["close"] = c
    out["ret_1"] = c.pct_change(1)
    out["ret_5"] = c.pct_change(5)
    out["ret_20"] = c.pct_change(20)
    for n in (5, 25, 75):  # 移動平均からの乖離率
        out[f"ma{n}_ratio"] = c / c.rolling(n).mean() - 1
    out["rsi14"] = rsi(c)
    out["vol20"] = out["ret_1"].rolling(20).std()  # 値動きの荒さ
    out["volume_ratio"] = v / v.rolling(20).mean()
    # ATR（平均的な1日の値幅・円）：利確・損切りの目安に使う（AIの学習には使わない）
    prev_c = c.shift(1)
    true_range = pd.concat([df["High"] - df["Low"], (df["High"] - prev_c).abs(),
                            (df["Low"] - prev_c).abs()], axis=1).max(axis=1)
    out["atr14"] = true_range.ewm(alpha=1 / 14, adjust=False).mean()
    ema12, ema26 = c.ewm(span=12).mean(), c.ewm(span=26).mean()
    macd = ema12 - ema26
    out["macd_hist"] = (macd - macd.ewm(span=9).mean()) / c
    m = market_close.reindex(df.index).ffill()
    out["mkt_ret_5"] = m.pct_change(5)
    out["mkt_ret_20"] = m.pct_change(20)

    future = c.shift(-HORIZON) / c - 1
    out["future_ret"] = future
    out["target"] = np.where(future.isna(), np.nan, (future > 0).astype(float))
    return out.replace([np.inf, -np.inf], np.nan)
