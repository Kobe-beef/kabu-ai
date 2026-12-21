"""予測履歴（data/history.csv）の読み書きと『答え合わせ』（毎朝・週次の両方で使う）"""
from pathlib import Path

import pandas as pd

from features import HORIZON

ROOT = Path(__file__).resolve().parent.parent
HISTORY_PATH = ROOT / "data" / "history.csv"
COLS = ["date", "code", "name", "prob_up", "signal", "close", "result_ret", "hit"]


def load_history(path=HISTORY_PATH):
    if path.exists():
        return pd.read_csv(path, dtype={"code": str, "date": str})
    return pd.DataFrame(columns=COLS)


def save_history(hist, path=HISTORY_PATH):
    path.parent.mkdir(exist_ok=True)  # dataフォルダがなくても動くように
    hist = hist[COLS].sort_values(["date", "prob_up"], ascending=[False, False])
    hist.to_csv(path, index=False)
    return hist


def add_predictions(hist, pred):
    """今日の予測を追記（同じ日付・同じ銘柄の行があれば置き換える）"""
    new = pred[["date", "code", "name", "prob_up", "signal", "close"]].copy()
    key = hist["date"].astype(str) + "|" + hist["code"].astype(str)
    new_key = new["date"].astype(str) + "|" + new["code"].astype(str)
    hist = hist[~key.isin(new_key)]
    return pd.concat([hist, new], ignore_index=True)


def fill_results(hist, prices):
    """HORIZON営業日たった予測に、実際の結果（騰落率％）と的中（1/0）を書き込む"""
    hist = hist.copy()
    for i, r in hist[hist["result_ret"].isna()].iterrows():
        df = prices.get(r["code"])
        if df is None:
            continue
        after = df.loc[df.index > pd.Timestamp(r["date"]), "Close"].dropna()
        if len(after) >= HORIZON:
            ret = after.iloc[HORIZON - 1] / r["close"] - 1
            hist.at[i, "result_ret"] = round(ret * 100, 2)
            hist.at[i, "hit"] = int((r["prob_up"] > 0.5) == (ret > 0))
    return hist
