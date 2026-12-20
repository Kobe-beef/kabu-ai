"""
毎朝の自動処理（GitHub Actionsから実行）
  ① 株価取得 → ② 指標計算 → ③ AI予測 → ④ 品質チェック → ⑤ シグナル決定
  → LINE通知 ＋ ダッシュボード用データ保存 ＋ 予測履歴の記録
"""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from fetch import MARKET_TICKER, fetch_prices, load_watchlist
from features import HORIZON, make_features
from model import train_and_predict
from notify_email import build_html, send_email
from notify_line import build_message, send_line
from signal_rules import add_signals

ROOT = Path(__file__).resolve().parent.parent
JST = timezone(timedelta(hours=9))


def update_history(pred, prices):
    """予測を履歴CSVに追記し、HORIZON営業日たった予測の『答え合わせ』をする"""
    path = ROOT / "data" / "history.csv"
    path.parent.mkdir(exist_ok=True)  # dataフォルダがなくても動くように
    cols = ["date", "code", "name", "prob_up", "signal", "close", "result_ret", "hit"]
    hist = pd.read_csv(path, dtype={"code": str}) if path.exists() else pd.DataFrame(columns=cols)
    new = pred[["date", "code", "name", "prob_up", "signal", "close"]].copy()
    hist = hist[~((hist["date"].isin(new["date"])) & (hist["code"].isin(new["code"])))]
    hist = pd.concat([hist, new], ignore_index=True)

    for i, r in hist[hist["result_ret"].isna()].iterrows():
        df = prices.get(r["code"])
        if df is None:
            continue
        after = df.loc[df.index > pd.Timestamp(r["date"]), "Close"]
        if len(after) >= HORIZON:
            ret = after.iloc[HORIZON - 1] / r["close"] - 1
            hist.at[i, "result_ret"] = round(ret * 100, 2)
            hist.at[i, "hit"] = int((r["prob_up"] > 0.5) == (ret > 0))
    hist = hist[cols].sort_values(["date", "prob_up"], ascending=[False, False])
    hist.to_csv(path, index=False)
    return hist


def chart_series(prices, codes, days=120):
    return {c: {"dates": [d.strftime("%Y-%m-%d") for d in prices[c].index[-days:]],
                "close": [round(float(x), 1) for x in prices[c]["Close"].iloc[-days:]]}
            for c in codes if c in prices}


def main():
    wl = load_watchlist(ROOT / "watchlist.csv")
    names = dict(zip(wl["code"], wl["name"]))

    prices = fetch_prices(wl["code"])
    if MARKET_TICKER not in prices:
        raise SystemExit("日経平均のデータが取得できませんでした。時間をおいて再実行してください。")
    market_close = prices[MARKET_TICKER]["Close"]

    tables = {c: make_features(df, market_close) for c, df in prices.items() if c != MARKET_TICKER}
    pred, quality = train_and_predict(tables)
    pred["name"] = pred["code"].map(names)
    pred = add_signals(pred, quality)

    hist = update_history(pred, prices)
    # 「見送り」の日の予測は実際には使わないので、成績の集計から外す
    checked = hist.dropna(subset=["hit"])
    checked = checked[checked["signal"] != "見送り"]
    track = {"checked": int(len(checked)),
             "hit_rate": round(float(checked["hit"].mean()), 4) if len(checked) else None}

    data = {
        "generated_at": datetime.now(JST).strftime("%Y-%m-%d %H:%M"),
        "horizon": HORIZON,
        "quality": quality, "track_record": track,
        "predictions": pred.to_dict(orient="records"),
        "charts": chart_series(prices, pred["code"]),
        "history": hist.head(200).fillna("").to_dict(orient="records"),
    }
    (ROOT / "docs" / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(pred[["code", "name", "prob_up", "signal"]].to_string(index=False))
    print("品質:", quality)

    # 通知：設定してあるものだけ送られる（LINE・メールのどちらか、または両方）
    url = os.environ.get("DASHBOARD_URL")
    text = build_message(pred, quality, url)
    send_line(text)
    send_email(f"📈 AI株価レポート（{pred['date'].max()}）", text, build_html(pred, quality, url))


if __name__ == "__main__":
    main()
