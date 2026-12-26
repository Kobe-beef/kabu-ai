"""LINEに通知を送る（LINE Messaging API / 無料プランで月200通まで）"""
import os

import pandas as pd
import requests

from market import summary_lines

PUSH_URL = "https://api.line.me/v2/bot/message/push"


def send_line(text):
    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN")
    user_id = os.environ.get("LINE_USER_ID")
    if not token or not user_id:
        print("[情報] LINEの設定がないため通知をスキップしました。送る予定だった内容↓\n" + text)
        return False
    r = requests.post(
        PUSH_URL,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={"to": user_id, "messages": [{"type": "text", "text": text[:4900]}]},
        timeout=20,
    )
    if r.status_code != 200:
        print(f"[エラー] LINE通知に失敗: {r.status_code} {r.text}")
        return False
    print("[OK] LINEに通知しました")
    return True


def build_message(pred, quality, market, dashboard_url=None, top_n=3):
    lines = [f"📈 AI株価レポート（{pred['date'].max()} 終値ベース）", "", *summary_lines(market), ""]
    if not quality["passed"]:
        lines.append(f"⚠ 予測品質が基準未達（AUC {quality['auc']:.3f}）のため今日は全銘柄『見送り』です。")
    else:
        lines.append(f"予測品質 AUC {quality['auc']:.3f} ／ 的中率 {quality['accuracy']*100:.1f}%")
        lines.append("")
        lines.append(f"▼ 上昇確率トップ{top_n}")
        for _, r in pred.head(top_n).iterrows():
            lines.append(f"・{r['name']}（{r['code'].replace('.T','')}）")
            lines.append(f"　{r['signal']}｜上昇確率 {r['prob_up']*100:.0f}%｜終値 {r['close']:,.0f}円")
            if pd.notna(r["take_profit"]):  # 買いシグナルの銘柄だけ目安がある
                lines.append(f"　利確目安 {r['take_profit']:,.0f}円／損切目安 {r['stop_loss']:,.0f}円")
    if dashboard_url:
        lines += ["", f"詳しくはこちら👉 {dashboard_url}"]
    lines += ["", "※AIの予測であり、利益を保証するものではありません。"]
    return "\n".join(lines)
