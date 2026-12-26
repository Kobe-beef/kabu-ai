"""
毎朝の自動処理（GitHub Actionsから実行）
  ① 株価取得 → ② 指標計算 → ③ AI予測 → ④ 品質チェック → ⑤ シグナル決定
  → LINE通知 ＋ ダッシュボード用データ保存 ＋ 予測履歴の記録
"""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fetch import MARKET_TICKER, fetch_prices, load_watchlist
from features import HORIZON, make_features
from history import add_predictions, fill_results, load_history, save_history
from market import market_status
from model import train_and_predict
from notify_email import build_html, send_email
from notify_line import build_message, send_line
from signal_rules import add_signals

ROOT = Path(__file__).resolve().parent.parent
JST = timezone(timedelta(hours=9))


def update_history(pred, prices):
    """予測を履歴CSVに追記し、HORIZON営業日たった予測の『答え合わせ』をする"""
    hist = add_predictions(load_history(), pred)
    return save_history(fill_results(hist, prices))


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

    market = market_status(prices)  # 表示用。AIの予測には使わない

    data = {
        "generated_at": datetime.now(JST).strftime("%Y-%m-%d %H:%M"),
        "horizon": HORIZON,
        "market": market,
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
    text = build_message(pred, quality, market, url)
    send_line(text)
    send_email(f"📈 AI株価レポート（{pred['date'].max()}）", text, build_html(pred, quality, market, url))


if __name__ == "__main__":
    main()
