"""③④ AIモデルを学習して、上昇確率を予測する（品質チェック付き）"""
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score

from features import FEATURES, HORIZON

MIN_AUC = 0.52  # 過去データでの成績がこれ未満なら「今日は見送り」


def _new_model():
    return HistGradientBoostingClassifier(
        max_iter=200, learning_rate=0.05, max_depth=4,
        l2_regularization=1.0, random_state=42)


def train_and_predict(feature_tables):
    """
    feature_tables: {銘柄コード: make_featuresの結果}
    戻り値: (最新日の予測DataFrame, 品質情報dict)
    """
    rows = []
    for code, t in feature_tables.items():
        t = t.copy()
        t["code"] = code
        rows.append(t)
    all_df = pd.concat(rows).sort_index()

    labeled = all_df.dropna(subset=FEATURES + ["target"])
    dates = labeled.index.unique().sort_values()

    # --- 品質チェック：直近20%の期間を「未来のテスト」として検証 ---
    split = dates[int(len(dates) * 0.8)]
    gap_end = dates[min(dates.searchsorted(split) + HORIZON, len(dates) - 1)]
    train = labeled[labeled.index < split]
    test = labeled[labeled.index > gap_end]  # 学習と重ならないよう少し空ける
    m = _new_model().fit(train[FEATURES], train["target"])
    proba = m.predict_proba(test[FEATURES])[:, 1]
    auc = roc_auc_score(test["target"], proba)
    hit = ((proba > 0.5) == (test["target"] == 1)).mean()
    quality = {"auc": round(float(auc), 4), "accuracy": round(float(hit), 4),
               "test_rows": int(len(test)), "passed": bool(auc >= MIN_AUC)}

    # --- 全期間で学習し直して、最新日を予測 ---
    model = _new_model().fit(labeled[FEATURES], labeled["target"])
    latest = []
    for code, t in feature_tables.items():
        last = t.dropna(subset=FEATURES).iloc[[-1]]
        p = float(model.predict_proba(last[FEATURES])[:, 1][0])
        latest.append({
            "code": code, "date": last.index[-1].strftime("%Y-%m-%d"),
            "close": round(float(last["close"].iloc[0]), 1), "prob_up": round(p, 4),
            "rsi14": round(float(last["rsi14"].iloc[0]), 1),
            "atr14": round(float(last["atr14"].iloc[0]), 1),
            "ret_5": round(float(last["ret_5"].iloc[0]) * 100, 2),
            "ret_20": round(float(last["ret_20"].iloc[0]) * 100, 2),
        })
    return pd.DataFrame(latest).sort_values("prob_up", ascending=False), quality
