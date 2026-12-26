"""
業績・割安度・次の決算日を取得する（Yahoo Finance / 無料）。下落銘柄リストの表示用で、AIの予測には使わない

Yahooの「1株利益」「予想PER」「年間配当」は、株式分割の後などに誤った値が混じる（2026年12月に50銘柄で確認）。
そのためPERは四半期決算の純利益から、配当利回りは実際に出た配当から計算する。取れない項目はNone（画面では「-」）。
"""
from datetime import datetime, timedelta, timezone

import pandas as pd
import yfinance as yf

JST = timezone(timedelta(hours=9))
MAX_AGE_DAYS = 210  # 四半期末からこれ以上たった決算は古いとみなし、PERの計算に使わない


def _num(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if abs(x) < float("inf") else None  # NaNもここでNoneになる


def _day(epoch, tz):
    x = _num(epoch)
    return None if x is None else datetime.fromtimestamp(x, tz).date()


def quarterly_profit(stmt):
    """四半期決算の表から純利益を取り出す（日付の古い順）"""
    if stmt is None or "Net Income" not in stmt.index:
        return pd.Series(dtype=float)
    s = pd.to_numeric(stmt.loc["Net Income"], errors="coerce").dropna()
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def profit_change(profit):
    """最新の四半期と前年同期を比べる。戻り値: (増減率％, 赤字がからむときの説明)"""
    if profit.empty:
        return None, None
    day, now = profit.index[-1], profit.iloc[-1]
    ago = [v for d, v in profit.items() if 350 <= (day - d).days <= 380]
    if not ago:
        return None, "赤字" if now < 0 else None
    if now < 0:
        return None, "赤字が続く" if ago[0] < 0 else "赤字に転落"
    if ago[0] <= 0:
        return None, "黒字に転換"
    return round((now / ago[0] - 1) * 100, 1), None


def calc_per(market_cap, profit, today):
    """時価総額 ÷ 直近4四半期の純利益。4四半期がそろわない・古い・合計が赤字ならNone"""
    last4 = profit.iloc[-4:]
    if market_cap is None or len(last4) < 4:
        return None
    if (last4.index[-1] - last4.index[0]).days > 290 or (today - last4.index[-1].date()).days > MAX_AGE_DAYS:
        return None
    total = last4.sum()
    return round(float(market_cap / total), 1) if total > 0 else None


def summarize(info, stmt, dividends, close, today):
    """取得したデータを、表示する項目にまとめる"""
    profit = quarterly_profit(stmt)
    quarter = _day(info.get("mostRecentQuarter"), timezone.utc)
    if quarter is None and len(profit):
        quarter = profit.index[-1].date()

    change, note = None, None
    if len(profit) and quarter and abs((profit.index[-1].date() - quarter).days) <= 15:
        change, note = profit_change(profit)
    if change is None and note is None:  # 決算の表が最新でないときは、Yahooが計算した増減率を使う
        g = _num(info.get("earningsQuarterlyGrowth"))
        change = None if g is None else round(g * 100, 1)

    sales = _num(info.get("revenueGrowth"))
    book = _num(info.get("bookValue"))
    paid = None
    if dividends is not None and len(dividends):
        days = pd.Series([d.date() for d in dividends.index], index=dividends.index)
        paid = float(dividends[days > today - timedelta(days=365)].sum())
        # 配当の履歴にも誤りがあるため、Yahooの年間合計と1割を超えて食い違うときは表示しない
        yearly = _num(info.get("trailingAnnualDividendRate"))
        if yearly is not None and abs(paid - yearly) > max(paid, yearly) * 0.1:
            paid = None

    earnings = _day(info.get("earningsTimestampStart") or info.get("earningsTimestamp"), JST)
    if earnings and earnings < today:  # 次回の日付がまだ入っていない
        earnings = None
    return {
        "quarter": quarter.strftime("%Y-%m") if quarter else None,
        "sales_yoy": None if sales is None else round(sales * 100, 1),
        "profit_yoy": change, "profit_note": note,
        "per": calc_per(_num(info.get("marketCap")), profit, today),
        "pbr": round(close / book, 2) if book and book > 0 else None,
        "dividend_yield": None if paid is None else round(paid / close * 100, 1),
        "earnings_date": earnings.strftime("%Y-%m-%d") if earnings else None,
        "earnings_in": (earnings - today).days if earnings else None,
        # 会社が発表した日付と確認できるときだけ False
        "earnings_estimated": info.get("isEarningsDateEstimate") is not False,
    }


def fetch_fundamentals(code, close):
    """1銘柄分を取得する。一部が取れなくても止めず、取れた分だけで作る"""
    ticker = yf.Ticker(code)

    def get(label, func, default):
        try:
            return func()
        except Exception as e:
            print(f"[警告] {code} の{label}が取得できませんでした: {e}")
            return default

    info = get("会社情報", lambda: ticker.info, {}) or {}
    stmt = get("四半期決算", lambda: ticker.quarterly_income_stmt, None)
    dividends = get("配当", lambda: ticker.dividends, None)
    return summarize(info, stmt, dividends, close, datetime.now(JST).date())


# --- 通知文 ---

def summary_lines(f):
    """通知に載せる3行（docs/dips.html の表示と言葉をそろえる）"""
    def pct(v):
        return "-" if v is None else f"{v:+.1f}%"

    def times(v, digits):
        return "-" if v is None else f"{v:.{digits}f}倍"

    period = "直近の四半期"
    if f["quarter"]:
        year, month = map(int, f["quarter"].split("-"))
        period = f"{year}年{month}月までの3か月"
    if f["earnings_date"]:
        _, m, d = map(int, f["earnings_date"].split("-"))
        when = "今日" if f["earnings_in"] == 0 else f"あと{f['earnings_in']}日"
        earnings = f"{m}/{d}{'ごろ（予想）' if f['earnings_estimated'] else ''}・{when}"
    else:
        earnings = "-"
    dividend = "-" if f["dividend_yield"] is None else f"{f['dividend_yield']:.1f}%"
    return [
        f"業績（{period}・前年同期比） 売上 {pct(f['sales_yoy'])}｜純利益 {f['profit_note'] or pct(f['profit_yoy'])}",
        f"PER {times(f['per'], 1)}｜PBR {times(f['pbr'], 2)}｜配当利回り {dividend}",
        f"次の決算 {earnings}",
    ]
