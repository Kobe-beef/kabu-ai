"""メールで通知を送る（Gmail / 無料）"""
import html
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import pandas as pd

from market import summary_lines

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465

COLORS = {"強い買い": "#b71c1c", "買い": "#e53935", "様子見": "#8a93a6",
          "売り": "#1e88e5", "強い売り": "#0d47a1", "見送り": "#8a93a6"}


def _yen(v):
    return "-" if pd.isna(v) else f"{v:,.0f}円"


def build_html(pred, quality, market, dashboard_url=None):
    """相場全体の状態と、全銘柄の予測を表にしたHTMLメール本文"""
    esc = html.escape
    title, *details = summary_lines(market)
    market_box = ("<div style='background:#f6f7f9;border-radius:10px;padding:10px 14px;font-size:14px;line-height:1.7'>"
                  f"<b>{esc(title)}</b><br>{'<br>'.join(esc(x) for x in details)}</div>")
    rows = []
    for _, r in pred.iterrows():
        color = COLORS.get(r["signal"], "#888")
        rows.append(
            "<tr>"
            f"<td style='padding:6px 8px'><b>{esc(str(r['name']))}</b><br>"
            f"<span style='color:#6b7385;font-size:12px'>{esc(r['code'].replace('.T', ''))}</span></td>"
            f"<td style='padding:6px 8px'><span style='background:{color};color:#fff;border-radius:99px;"
            f"padding:2px 8px;font-size:12px;font-weight:bold'>{esc(r['signal'])}</span></td>"
            f"<td style='padding:6px 8px;text-align:right'>{r['prob_up'] * 100:.0f}%</td>"
            f"<td style='padding:6px 8px;text-align:right'>{_yen(r['close'])}</td>"
            f"<td style='padding:6px 8px;text-align:right'>{_yen(r['take_profit'])}</td>"
            f"<td style='padding:6px 8px;text-align:right'>{_yen(r['stop_loss'])}</td>"
            "</tr>")

    if quality["passed"]:
        head = f"予測品質 AUC {quality['auc']:.3f} ／ 的中率 {quality['accuracy'] * 100:.1f}%"
    else:
        head = (f"<b style='color:#c62828'>⚠ 予測品質が基準未達（AUC {quality['auc']:.3f}）のため、"
                f"今日は全銘柄『見送り』です。</b>")
    link = (f"<p><a href='{esc(dashboard_url)}'>ダッシュボードで詳しく見る</a></p>"
            if dashboard_url else "")
    return f"""<div style="font-family:sans-serif;color:#1d2433;max-width:640px">
<h2 style="font-size:18px">📈 AI株価レポート（{esc(pred['date'].max())} 終値ベース）</h2>
{market_box}
<p>{head}</p>
<table style="border-collapse:collapse;font-size:14px;width:100%" border="0">
<tr style="color:#6b7385;font-size:12px;text-align:left">
<th style="padding:6px 8px">銘柄</th><th style="padding:6px 8px">シグナル</th>
<th style="padding:6px 8px;text-align:right">上昇確率</th><th style="padding:6px 8px;text-align:right">終値</th>
<th style="padding:6px 8px;text-align:right">利確目安</th><th style="padding:6px 8px;text-align:right">損切目安</th></tr>
{''.join(rows)}
</table>
{link}
<p style="color:#6b7385;font-size:12px">※AIの予測であり、利益を保証するものではありません。</p>
</div>"""


def send_email(subject, text, html_body=None):
    """GMAIL_ADDRESS / GMAIL_APP_PASSWORD があれば送る。宛先は MAIL_TO（なければ自分宛て）"""
    user = os.environ.get("GMAIL_ADDRESS")
    password = os.environ.get("GMAIL_APP_PASSWORD")
    if not user or not password:
        print("[情報] メールの設定がないため通知をスキップしました。")
        return False
    to = os.environ.get("MAIL_TO") or user

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = to
    msg.attach(MIMEText(text, "plain", "utf-8"))
    if html_body:
        msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=30) as s:
            s.login(user, password.replace(" ", ""))  # アプリパスワードの空白は取り除く
            s.sendmail(user, [a.strip() for a in to.split(",")], msg.as_string())
    except Exception as e:  # 通知の失敗で全体を止めない
        print(f"[エラー] メール送信に失敗: {e}")
        return False
    print("[OK] メールを送信しました")
    return True
