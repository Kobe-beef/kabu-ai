"""
週次レポート（毎週土曜の朝、GitHub Actionsから実行）
  金曜の終値までで答え合わせを済ませ、直近1週間ぶんの成績をまとめてメール（とLINE）で送る
"""
import html
import os

import pandas as pd

from fetch import fetch_prices
from history import fill_results, load_history, save_history
from notify_email import send_email
from notify_line import send_line

SIGNAL_ORDER = ["強い買い", "買い", "様子見", "売り", "強い売り"]
BUY_SIGNALS = ["強い買い", "買い"]
WEEK_DAYS = 5  # 直近何日ぶんの予測を「今週の成績」とするか（営業日）


def weekly_stats(hist):
    """答え合わせが済んだ予測から、直近1週間ぶんと累計の成績をまとめる（見送りは除く）"""
    checked = hist.dropna(subset=["hit"])
    checked = checked[checked["signal"] != "見送り"].copy()
    if checked.empty:
        return None
    checked["hit"] = checked["hit"].astype(float)
    dates = sorted(checked["date"].unique())[-WEEK_DAYS:]
    week = checked[checked["date"].isin(dates)]

    by_signal = []
    for s in SIGNAL_ORDER:
        g = week[week["signal"] == s]
        if len(g):
            by_signal.append({"signal": s, "n": len(g), "hit_rate": g["hit"].mean(),
                              "avg_ret": g["result_ret"].mean()})

    buys = week[week["signal"].isin(BUY_SIGNALS)].sort_values("result_ret", ascending=False)
    return {
        "from": dates[0], "to": dates[-1],
        "n": len(week), "hit_rate": week["hit"].mean(),
        "all_avg_ret": week["result_ret"].mean(),  # 全銘柄をまんべんなく買った場合の平均
        "buy_n": len(buys),
        "buy_avg_ret": buys["result_ret"].mean() if len(buys) else None,
        "by_signal": by_signal,
        "best": buys.head(3).to_dict(orient="records"),
        # 好成績の3件と重ならないよう、4件目以降から下位3件を選ぶ
        "worst": buys.iloc[3:].tail(3).iloc[::-1].to_dict(orient="records"),
        "total_n": len(checked), "total_hit_rate": checked["hit"].mean(),
    }


def _pct(v):
    return "-" if v is None or pd.isna(v) else f"{v:+.2f}%"


def build_text(st, dashboard_url=None):
    if st is None:
        lines = ["📊 AI株価 週次レポート", "",
                 "まだ答え合わせが済んだ予測がありません。",
                 "予測から5営業日たつと、ここに成績が出るようになります。"]
    else:
        lines = [f"📊 AI株価 週次レポート（{st['from']}〜{st['to']} の予測）", "",
                 f"今週の的中率：{st['hit_rate'] * 100:.1f}%（{st['n']}件）",
                 f"累計の的中率：{st['total_hit_rate'] * 100:.1f}%（{st['total_n']}件）", "",
                 f"買いシグナルの平均騰落：{_pct(st['buy_avg_ret'])}（{st['buy_n']}件）",
                 f"全銘柄の平均騰落　　　：{_pct(st['all_avg_ret'])}（比較用）", "",
                 "▼ シグナル別"]
        for b in st["by_signal"]:
            lines.append(f"・{b['signal']}：{b['n']}件｜的中 {b['hit_rate'] * 100:.0f}%｜平均 {_pct(b['avg_ret'])}")
        if st["best"]:
            lines += ["", "▼ 買いシグナルの好成績"]
            lines += [f"・{r['date']} {r['name']} {_pct(r['result_ret'])}" for r in st["best"]]
        if st["worst"]:
            lines += ["", "▼ 買いシグナルの不振"]
            lines += [f"・{r['date']} {r['name']} {_pct(r['result_ret'])}" for r in st["worst"]]
    if dashboard_url:
        lines += ["", f"ダッシュボード👉 {dashboard_url}"]
    lines += ["", "※AIの予測であり、利益を保証するものではありません。"]
    return "\n".join(lines)


def build_html(st, dashboard_url=None):
    """メール用：テキスト版をそのまま読みやすく整えたもの"""
    body = html.escape(build_text(st, dashboard_url)).replace("\n", "<br>")
    return f'<div style="font-family:sans-serif;color:#1d2433;line-height:1.7;max-width:640px">{body}</div>'


def main():
    hist = load_history()
    if len(hist):
        # 金曜の終値まで反映して答え合わせを進めておく（毎朝の処理は金曜の朝＝木曜終値までなので）
        prices = fetch_prices(hist["code"].dropna().unique(), period="3mo", min_rows=1)
        hist = save_history(fill_results(hist, prices))

    st = weekly_stats(hist)
    url = os.environ.get("DASHBOARD_URL")
    text = build_text(st, url)
    print(text)

    subject = "📊 AI株価 週次レポート" + (f"（{st['from']}〜{st['to']}）" if st else "")
    send_line(text)
    send_email(subject, text, build_html(st, url))


if __name__ == "__main__":
    main()
