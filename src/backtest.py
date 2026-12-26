"""
押し目買いの条件を過去データで検証する（毎朝の通知とは独立。売買も通知もしない）

  条件がそろった日の「翌営業日の始値」で買い、HORIZONS営業日目の終値で売ったと仮定し、
  「同じ銘柄をいつ買っても同じ」場合の平均と比べる。

結果が良く見えるまで下の数字をいじると「過去にだけ合うルール」になるので、
合否は最初に決めた MAIN_RULE × MAIN_HORIZON の1つだけで判定する。
"""
import os
from pathlib import Path

import numpy as np
import pandas as pd

from features import rsi

ROOT = Path(__file__).resolve().parent.parent

RSI_MAX = 35         # RSIがこれ以下なら売られすぎ
MA25_DROP = -0.05    # または25日平均から5%以上下に離れていれば売られすぎ
LOOKBACK = 3         # 売られすぎから何営業日以内の反発を「下げ止まり」とみなすか
HORIZONS = (5, 10, 20)
COST = 0.002         # 往復の売買コスト（手数料・値ずれの仮定）

RULES = {
    "A": "下がっただけ（売られすぎ）",
    "B": "長期上向き＋売られすぎ",
    "C": "長期上向き＋売られすぎ＋下げ止まり",
}
MAIN_RULE, MAIN_HORIZON = "C", 10
MIN_EVENTS = 100     # これより少なければ判定しない


def find_signals(df):
    """各日の終値までの情報だけで、条件A・B・Cがそろったかを判定する"""
    c = df["Close"]
    ma200 = c.rolling(200).mean()
    ready = ma200.notna()  # 200日平均が出せる日だけを、全条件と比較対象に共通で使う
    oversold = (rsi(c) <= RSI_MAX) | (c / c.rolling(25).mean() - 1 <= MA25_DROP)
    uptrend = c > ma200
    recent = oversold.astype(float).shift(1).rolling(LOOKBACK).max() == 1
    rebound = c > df["High"].shift(1)
    return pd.DataFrame({
        "ready": ready,
        "A": ready & oversold,
        "B": ready & uptrend & oversold,
        "C": ready & uptrend & recent & rebound,
    })


def trade_results(df, h):
    """各日に条件がそろったと仮定した場合の損益と、保有中の最大の下落（買値比）"""
    entry = df["Open"].shift(-1)
    ret = df["Close"].shift(-h) / entry - 1
    worst = df["Low"].rolling(h).min().shift(-h) / entry - 1
    return ret, worst


def pick_events(flag, h):
    """保有中に出た同じ銘柄のシグナルは数えない（同じ下落を何度も数えるのを防ぐ）"""
    picked, free_from = [], 0
    for i in np.flatnonzero(flag.to_numpy()):
        if i >= free_from:
            picked.append(i)
            free_from = i + h
    return picked


def collect_events(prices):
    """全銘柄・全条件・全保有日数の仮想売買を1つの表にまとめる"""
    clean = {code: df.dropna(subset=["Open", "High", "Low", "Close"]) for code, df in prices.items()}
    signals = {code: find_signals(df) for code, df in clean.items()}
    parts = []
    for h in HORIZONS:
        results = {code: trade_results(df, h) for code, df in clean.items()}
        valid = {code: results[code][0].where(signals[code]["ready"]) for code in clean}
        same_day = pd.DataFrame(valid).mean(axis=1)  # 同じ日に全銘柄を買った場合の平均
        for code in clean:
            ret, worst = results[code]
            anytime = valid[code].mean()  # この銘柄をいつ買っても同じ、とした場合の平均
            for rule in RULES:
                idx = pick_events(signals[code][rule] & ret.notna(), h)
                if not idx:
                    continue
                days = ret.index[idx]
                parts.append(pd.DataFrame({
                    "rule": rule, "horizon": h, "code": code, "date": days,
                    "ret": ret.iloc[idx].to_numpy(), "worst": worst.iloc[idx].to_numpy(),
                    "vs_anytime": ret.iloc[idx].to_numpy() - anytime,
                    "vs_same_day": ret.iloc[idx].to_numpy() - same_day.loc[days].to_numpy(),
                }))
    columns = ["rule", "horizon", "code", "date", "ret", "worst", "vs_anytime", "vs_same_day"]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=columns)


def confidence_interval(dates, values, n=5000):
    """
    平均の95%信頼区間。相場急落の日には多くの銘柄が同時に条件を満たすため、
    1件ずつではなく「月ごとのかたまり」で抽出し直して、件数の水増しを防ぐ。
    """
    month = pd.DatetimeIndex(dates).to_period("M")
    g = pd.Series(np.asarray(values, dtype=float)).groupby(np.asarray(month.astype(str))).agg(["sum", "count"])
    pick = np.random.default_rng(42).integers(0, len(g), size=(n, len(g)))
    means = g["sum"].to_numpy()[pick].sum(axis=1) / g["count"].to_numpy()[pick].sum(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return float(low), float(high)


def summarize(events, middle):
    """条件×保有日数ごとの成績。middle は前半・後半を分ける日"""
    rows = []
    for (rule, h), e in events.groupby(["rule", "horizon"]):
        low, high = confidence_interval(e["date"], e["vs_anytime"])
        first = e["date"] < middle
        net = e["ret"] - COST
        rows.append({
            "rule": rule, "horizon": h, "count": len(e),
            "months": e["date"].dt.to_period("M").nunique(),
            "win_rate": (net > 0).mean(), "net_mean": net.mean(),
            "vs_anytime": e["vs_anytime"].mean(), "ci_low": low, "ci_high": high,
            "vs_same_day": e["vs_same_day"].mean(),
            "first_half": e.loc[first, "vs_anytime"].mean(),
            "second_half": e.loc[~first, "vs_anytime"].mean(),
            "worst_mean": e["worst"].mean(), "worst_max": e["worst"].min(),
        })
    return pd.DataFrame(rows)


def judge(summary):
    """最初に決めた1つの条件だけで合否を決める。戻り値: (結論, 理由のリスト)"""
    row = pd.DataFrame()
    if len(summary):
        row = summary[(summary["rule"] == MAIN_RULE) & (summary["horizon"] == MAIN_HORIZON)]
    count = int(row["count"].iloc[0]) if len(row) else 0
    if count < MIN_EVENTS:
        return "判定できません（件数不足）", [f"発生回数が{count}回で、必要な{MIN_EVENTS}回に届きません"]
    r = row.iloc[0]
    checks = [
        (r["ci_low"] > 0, "「いつ買っても同じ」との差が、偶然では説明しにくい大きさ（95%信頼区間の下限がプラス）"),
        (r["first_half"] > 0 and r["second_half"] > 0, "期間の前半・後半の両方で「いつ買っても同じ」を上回る"),
        (r["net_mean"] > 0, "売買コストを引いても平均損益がプラス"),
    ]
    verdict = "通知に使う候補になります" if all(ok for ok, _ in checks) else "有効とは確認できません"
    return verdict, [("⭕ " if ok else "❌ ") + text for ok, text in checks]


def pct(x):
    return "-" if pd.isna(x) else f"{x * 100:+.2f}%"


def build_report(summary, start, end, n_codes):
    verdict, reasons = judge(summary)
    lines = [
        "# 押し目条件の検証結果", "",
        f"- 判定に使った期間：{start:%Y-%m-%d} 〜 {end:%Y-%m-%d}（{n_codes}銘柄）",
        "- 買い：条件がそろった翌営業日の始値 ／ 売り：保有日数の最終日の終値",
        f"- 売買コスト：往復{COST * 100:.1f}%と仮定", "",
        f"## 結論：{verdict}", "",
        f"判定対象：条件{MAIN_RULE}「{RULES[MAIN_RULE]}」・{MAIN_HORIZON}営業日保有", "",
        *[f"- {r}" for r in reasons], "",
        "## 条件ごとの成績", "",
        "判定対象以外の行は参考です。たくさん並べると、偶然良く見える行が必ず出ます。", "",
        "| 条件 | 保有日数 | 発生回数 | 発生した月数 | 勝率 | 平均損益 | いつ買っても同じ、との差 | 差の95%信頼区間 | 同じ日の全銘柄平均との差 | 前半の差 | 後半の差 | 保有中の下落（平均） | 保有中の下落（最悪） |",
        "|" + "---|" * 13,
    ]
    for r in summary.to_dict("records"):
        mark = "**★** " if (r["rule"], r["horizon"]) == (MAIN_RULE, MAIN_HORIZON) else ""
        lines.append(
            f"| {mark}{r['rule']} {RULES[r['rule']]} | {r['horizon']}日 | {r['count']} | {r['months']} "
            f"| {r['win_rate'] * 100:.1f}% | {pct(r['net_mean'])} | {pct(r['vs_anytime'])} "
            f"| {pct(r['ci_low'])} 〜 {pct(r['ci_high'])} | {pct(r['vs_same_day'])} "
            f"| {pct(r['first_half'])} | {pct(r['second_half'])} | {pct(r['worst_mean'])} | {pct(r['worst_max'])} |")
    lines += [
        "", "## 見方と注意", "",
        "- 勝率と平均損益は売買コストを引いた後、「差」は両方に同じコストがかかるとみなした値です。",
        "- 「いつ買っても同じ、との差」は買うタイミングの良さ、「同じ日の全銘柄平均との差」は銘柄選びの良さの目安です。",
        "- 今の監視銘柄（今も残っている大型株）で過去を見ているため、実際より良い成績に見えやすくなります。",
        "- 決算や悪材料は考慮していません。過去の成績は将来の利益を保証しません。", "",
    ]
    return "\n".join(lines)


def run(prices):
    """prices: {銘柄コード: 日足}。戻り値: (レポート文, 仮想売買の一覧, 成績表)"""
    events = collect_events(prices)
    ready_days = pd.DatetimeIndex(sorted(set().union(*[
        df.index[df["Close"].rolling(200).count() == 200] for df in prices.values()])))
    if len(ready_days) == 0:
        raise SystemExit("200日平均を計算できる長さの株価データがありません。")
    summary = summarize(events, ready_days[len(ready_days) // 2])
    return build_report(summary, ready_days[0], ready_days[-1], len(prices)), events, summary


def main():
    from fetch import MARKET_TICKER, fetch_prices, load_watchlist

    codes = load_watchlist(ROOT / "watchlist.csv")["code"]
    prices = fetch_prices(codes, period="10y", min_rows=300)
    prices.pop(MARKET_TICKER, None)
    if len(prices) < len(codes) * 0.8:
        raise SystemExit(f"株価を取得できた銘柄が少なすぎます（{len(prices)}/{len(codes)}）。時間をおいて再実行してください。")

    report, events, _ = run(prices)
    print(report)
    (ROOT / "data" / "backtest_report.md").write_text(report, encoding="utf-8")
    events.round(5).to_csv(ROOT / "data" / "backtest_events.csv", index=False, encoding="utf-8-sig")
    summary_file = os.environ.get("GITHUB_STEP_SUMMARY")  # Actionsの実行画面にも結果を表示する
    if summary_file:
        with open(summary_file, "a", encoding="utf-8") as f:
            f.write(report)


if __name__ == "__main__":
    main()
