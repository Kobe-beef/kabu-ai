"""
下落銘柄リスト（AI予測の main.py とは別に、GitHub Actionsから実行）
  株価取得 → 下落が大きい銘柄を選ぶ → その銘柄の業績などを取得 → メール・LINE通知 ＋ docs/dips.html 用のデータ保存

「買い」の合図ではない。過去の検証（src/backtest.py）では、下がった株を買う方法が
「いつ買っても同じ」より良いとは確認できなかったため、理由は人が調べる前提にしている。
"""
import html
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from features import make_features
from fetch import MARKET_TICKER, fetch_prices, load_watchlist
from fundamentals import fetch_fundamentals, summary_lines
from notify_email import send_email
from notify_line import send_line

ROOT = Path(__file__).resolve().parent.parent
JST = timezone(timedelta(hours=9))

DIP_DAYS = 5         # 何営業日前と比べるか（features.py の ret_5 / mkt_ret_5 を使う）
BIG_DIP = -0.05      # これ以上下がった銘柄に「大きな下落」の印を付ける（-5%）
MAX_DIPS = 5         # 載せる銘柄数の上限
CHART_DAYS = 120

RULE = f"{DIP_DAYS}営業日の下落が大きい順に最大{MAX_DIPS}つ（{abs(BIG_DIP) * 100:.0f}%以上は「大きな下落」）"
CAUTION = ("※買いの推奨ではありません。過去の検証では、下がった株を買う方法が有利とは確認できませんでした。"
           "下がった理由をニュースや決算で確認してください。")


# --- 下落銘柄を選ぶ ---

def _round(x, digits=2):
    """欠損はNone（JSONのnull）にする。NaNのままだと画面が読めなくなる"""
    return None if pd.isna(x) else round(float(x), digits)


def _chart(df):
    c = df["Close"].dropna().iloc[-CHART_DAYS:]
    return {"dates": [d.strftime("%Y-%m-%d") for d in c.index], "close": [round(float(x), 1) for x in c]}


def find_dips(prices, market_close, names):
    """
    prices: {銘柄コード: 日足}（日経平均は含めない）
    戻り値: (基準日, 下落が大きい順のリスト)。騰落率はすべて％
    """
    latest_day = max(df.index[-1] for df in prices.values())
    dips = []
    for code, df in prices.items():
        last = make_features(df, market_close).iloc[-1]
        # 最新日のデータがない銘柄は、古い下落を今日のものとして載せないよう外す
        if df.index[-1] != latest_day or last[["close", "ret_5"]].isna().any():
            continue
        if last["ret_5"] >= 0:
            continue
        ma200 = df["Close"].rolling(200).mean().iloc[-1]
        high_1y = df["High"].iloc[-250:].max()
        market = last["mkt_ret_5"]
        dips.append({
            "code": code, "name": names.get(code, code), "big": bool(last["ret_5"] <= BIG_DIP),
            "close": _round(last["close"], 1),
            "ret_1": _round(last["ret_1"] * 100), "ret_5": _round(last["ret_5"] * 100),
            "market_5": _round(market * 100),
            # 下げ幅の半分以上を日経平均の下げで説明できるか
            "with_market": None if pd.isna(market) else bool(market <= last["ret_5"] / 2),
            "from_high": _round((last["close"] / high_1y - 1) * 100),
            "above_ma200": None if pd.isna(ma200) else bool(last["close"] > ma200),
            "rsi14": _round(last["rsi14"], 1), "volume_ratio": _round(last["volume_ratio"], 1),
            "news": f"https://finance.yahoo.co.jp/quote/{code}/news",
            "chart": _chart(df),
        })
    dips.sort(key=lambda d: d["ret_5"])
    return latest_day.strftime("%Y-%m-%d"), dips[:MAX_DIPS]


# --- 通知文 ---

def pct(v):
    return "-" if v is None else f"{v:+.1f}%"


def cause_text(d):
    if d["with_market"] is None:
        return "相場との比較はデータなし"
    return "相場全体も下落" if d["with_market"] else "この銘柄の下げが目立つ"


def trend_text(d):
    if d["above_ma200"] is None:
        return "200日平均はデータ不足"
    return "200日平均より上" if d["above_ma200"] else "200日平均より下"


def build_text(date, dips, url=None):
    lines = [f"📉 下落銘柄リスト（{date} 終値ベース）", RULE]
    if not dips:
        lines += ["", "今日は該当する銘柄がありません。"]
    for d in dips:
        mark = "【大きな下落】" if d["big"] else ""
        lines += ["", f"■ {mark}{d['name']}（{d['code'].replace('.T', '')}） 終値 {d['close']:,.0f}円",
                  f"　5日 {pct(d['ret_5'])}（日経平均 {pct(d['market_5'])}）｜前日比 {pct(d['ret_1'])}",
                  f"　{cause_text(d)}｜{trend_text(d)}｜1年高値から {pct(d['from_high'])}",
                  *[f"　{x}" for x in summary_lines(d["fundamentals"])],
                  f"　ニュース {d['news']}"]
    if url:
        lines += ["", f"詳しくはこちら👉 {url}"]
    return "\n".join(lines + ["", CAUTION])


def build_html(date, dips, url=None):
    """下落銘柄を1つずつカードにしたHTMLメール本文（スマホで横にはみ出さない形）"""
    esc = html.escape
    cards = []
    for d in dips:
        big = ("<div style='font-size:12px;font-weight:bold;color:#c62828'>大きな下落</div>" if d["big"] else "")
        cards.append(
            f"<div style='border:1px solid #e3e6ec;border-radius:10px;padding:12px 14px;margin:10px 0'>{big}"
            f"<div><b>{esc(d['name'])}</b> <span style='color:#6b7385;font-size:12px'>"
            f"{esc(d['code'].replace('.T', ''))}</span>　{d['close']:,.0f}円</div>"
            f"<div style='margin-top:4px'><b style='font-size:20px;color:#1565c0'>{pct(d['ret_5'])}</b>"
            f"<span style='color:#6b7385;font-size:13px'>（5営業日）　日経平均 {pct(d['market_5'])}"
            f"　前日比 {pct(d['ret_1'])}</span></div>"
            f"<div style='font-size:13px;margin-top:4px'>{cause_text(d)} ／ {trend_text(d)}"
            f" ／ 1年高値から {pct(d['from_high'])}</div>"
            "<div style='font-size:13px;line-height:1.7;margin-top:8px;padding-top:8px;border-top:1px solid #e3e6ec'>"
            f"{'<br>'.join(esc(x) for x in summary_lines(d['fundamentals']))}</div>"
            f"<div style='font-size:13px;margin-top:6px'><a href='{esc(d['news'])}'>下がった理由をニュースで調べる</a></div>"
            "</div>")
    body = "".join(cards) or "<p>今日は該当する銘柄がありません。</p>"
    link = f"<p><a href='{esc(url)}'>ページで詳しく見る</a></p>" if url else ""
    return f"""<div style="font-family:sans-serif;color:#1d2433;max-width:640px">
<h2 style="font-size:18px;margin-bottom:4px">📉 下落銘柄リスト（{esc(date)} 終値ベース）</h2>
<div style="color:#6b7385;font-size:13px">{esc(RULE)}</div>
{body}
{link}
<p style="color:#6b7385;font-size:12px">{esc(CAUTION)}</p>
</div>"""


def main():
    wl = load_watchlist(ROOT / "watchlist.csv")
    prices = fetch_prices(wl["code"])
    market = prices.pop(MARKET_TICKER, None)
    if market is None or not prices:
        raise SystemExit("株価データが取得できませんでした。時間をおいて再実行してください。")

    date, dips = find_dips(prices, market["Close"], dict(zip(wl["code"], wl["name"])))
    for d in dips:
        d["fundamentals"] = fetch_fundamentals(d["code"], d["close"])
    data = {"generated_at": datetime.now(JST).strftime("%Y-%m-%d %H:%M"), "date": date, "rule": RULE, "dips": dips}
    (ROOT / "docs" / "dips.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")

    url = os.environ.get("DIPS_URL")
    text = build_text(date, dips, url)
    print(text)
    send_line(text)
    n_big = sum(d["big"] for d in dips)
    send_email(f"📉 下落銘柄リスト（{date}・大きな下落{n_big}件）", text, build_html(date, dips, url))


if __name__ == "__main__":
    main()
