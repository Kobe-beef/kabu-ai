"""
相場全体の状態をまとめる（毎朝の通知の先頭と、ダッシュボードに表示）
今の状態を説明するだけで、今後の予測ではない。AIの学習やシグナルにも使わない。
"""
import pandas as pd

from fetch import MARKET_TICKER

LONG_MA = 200  # 長期の流れを見る移動平均の日数
HIGH_DAYS = 250  # 約1年


def _pct(x):
    """割合を％にする。欠損はNone（JSONのnull）"""
    return None if pd.isna(x) else round(float(x) * 100, 2)


def _state(nikkei_up, breadth_up):
    """日経平均と監視銘柄の両方が上向きなら「上向き」、両方下向きなら「下向き」、割れたら「まちまち」"""
    if nikkei_up is None or breadth_up is None:
        return "データ不足"
    if nikkei_up == breadth_up:
        return "上向き" if nikkei_up else "下向き"
    return "まちまち"


def market_status(prices):
    """prices: {銘柄コード: 日足}（日経平均を含む）。騰落率はすべて％"""
    nikkei = prices[MARKET_TICKER]["Close"].dropna()
    stocks = [df["Close"].dropna() for code, df in prices.items() if code != MARKET_TICKER]
    stocks = [c for c in stocks if len(c)]

    # 日経平均と個別株で最新日がずれたときは、両方そろっている日に合わせる
    day = min([nikkei.index[-1]] + ([max(c.index[-1] for c in stocks)] if stocks else []))
    nikkei = nikkei.loc[:day]
    stocks = [c.loc[:day] for c in stocks]
    stocks = [c for c in stocks if len(c) >= LONG_MA and c.index[-1] == day]

    close = nikkei.iloc[-1]
    ma = nikkei.rolling(LONG_MA).mean().iloc[-1]
    n_above = sum(bool(c.iloc[-1] > c.iloc[-LONG_MA:].mean()) for c in stocks)
    n_up = sum(bool(c.iloc[-1] > c.iloc[-2]) for c in stocks)
    return {
        "date": nikkei.index[-1].strftime("%Y-%m-%d"),
        "state": _state(None if pd.isna(ma) else bool(close > ma),
                        n_above * 2 >= len(stocks) if stocks else None),
        "close": round(float(close), 1),
        "ret_1": _pct(nikkei.pct_change(1).iloc[-1]),
        "ret_5": _pct(nikkei.pct_change(5).iloc[-1]),
        "ret_20": _pct(nikkei.pct_change(20).iloc[-1]),
        "ma200_gap": _pct(close / ma - 1),
        "from_high": _pct(close / nikkei.iloc[-HIGH_DAYS:].max() - 1),
        "n_stocks": len(stocks), "n_above_ma200": n_above, "n_up": n_up,
    }


def summary_lines(m):
    """通知の先頭に載せる3行"""
    def pct(v):
        return "-" if v is None else f"{v:+.1f}%"

    return [
        f"🌏 相場全体：{m['state']}（{m['date']}）",
        f"日経平均 {m['close']:,.0f}円｜前日比 {pct(m['ret_1'])}｜5日 {pct(m['ret_5'])}｜200日平均との差 {pct(m['ma200_gap'])}",
        f"監視{m['n_stocks']}銘柄のうち、200日平均より上 {m['n_above_ma200']}｜前日より上昇 {m['n_up']}",
    ]
