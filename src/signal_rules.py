"""⑤ 予測確率からシグナル（5段階）と利確・損切りの目安を決める"""


def to_signal(prob, quality_passed):
    if not quality_passed:
        return "見送り"
    if prob >= 0.62:
        return "強い買い"
    if prob >= 0.55:
        return "買い"
    if prob > 0.45:
        return "様子見"
    if prob > 0.38:
        return "売り"
    return "強い売り"


BUY_SIGNALS = ("強い買い", "買い")


def add_signals(pred, quality, tp_atr=2.5, sl_atr=1.5):
    """
    利確・損切りの目安は『買う』前提の値なので、買いシグナルの銘柄にだけ付ける（それ以外は空欄）。
    目安の幅は銘柄ごとの値動きの大きさ（ATR＝平均的な1日の値幅）に合わせる：
      利確 = 終値 + ATR × tp_atr ／ 損切り = 終値 − ATR × sl_atr
    値動きの小さい銘柄は狭く、大きい銘柄は広くなる。
    """
    pred = pred.copy()
    pred["signal"] = [to_signal(p, quality["passed"]) for p in pred["prob_up"]]
    buy = pred["signal"].isin(BUY_SIGNALS)
    tp = (pred["close"] + pred["atr14"] * tp_atr).round(1)
    sl = (pred["close"] - pred["atr14"] * sl_atr).round(1)
    # NaNだとJSONが壊れるので、空欄はNone（JSONのnull）にする
    pred["take_profit"] = tp.astype(object).where(buy, None)
    pred["stop_loss"] = sl.astype(object).where(buy, None)
    return pred
