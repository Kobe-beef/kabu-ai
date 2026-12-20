# AI株価分析・LINE通知システム（ミニ版）

毎朝、監視している日本株をAI（機械学習）で分析し、**「5営業日後に株価が上がっている確率」** を予測して、
結果を **LINE** に通知し、**Webダッシュボード** で誰でも見られるようにするシステムです。
運用コストは **すべて無料** です（GitHub Actions・GitHub Pages・LINE Messaging APIの無料枠）。

> ⚠ これはAIによる統計的な予測で、利益を保証するものではありません。売買の判断はご自身の責任で行ってください。

---

## しくみ

```
平日 朝7:30（自動）  GitHub Actions
  ① 株価を取得（Yahoo Finance）
  ② テクニカル指標を計算（移動平均・RSI・MACD・出来高・日経平均の動き など）
  ③ AIが「5営業日後に上がる確率」を予測
  ④ 予測品質をチェック（過去データでの成績が悪い日は「見送り」）
  ⑤ 売買シグナルを決定（強い買い／買い／様子見／売り／強い売り）＋利確・損切りの目安
        ├─→ LINEに通知（上昇確率トップ3）
        ├─→ ダッシュボードを更新（GitHub Pages）
        └─→ 予測を履歴に記録し、5営業日後に自動で答え合わせ
```

| ファイル | 役割 |
|---|---|
| `watchlist.csv` | 監視する銘柄のリスト（ここを編集すれば銘柄を変えられます） |
| `src/fetch.py` | ① 株価の取得 |
| `src/features.py` | ② 指標の計算 |
| `src/model.py` | ③④ AIの学習・予測・品質チェック |
| `src/signal_rules.py` | ⑤ シグナルと利確・損切りの目安 |
| `src/notify_line.py` | LINE通知 |
| `src/main.py` | 全体の流れ（これを実行します） |
| `docs/index.html` | ダッシュボード画面 |
| `.github/workflows/daily.yml` | 毎朝の自動実行の設定 |

参考画像の大きな構成から「データベース（Neon）」「週次の再学習」「銘柄の自動入替」「監視ジョブ」を省き、
代わりに **毎回その場で学習し直す** ・ **履歴はCSVファイルに保存** というシンプルな形にしています。

---

## セットアップ手順（はじめての方向け・30〜40分）

### STEP 1　GitHubにリポジトリを作る
1. <https://github.com> でアカウントを作成（持っていれば不要）。
2. 右上の「＋」→「New repository」。名前は例として `kabu-ai`、**Public** を選んで「Create repository」。
   （無料でダッシュボードを公開するにはPublicが必要です）
3. 作ったリポジトリの画面で「uploading an existing file」をクリックし、
   このフォルダの中身（`src`・`docs`・`data`・`.github` フォルダと各ファイル）を **まるごとドラッグ＆ドロップ** →「Commit changes」。
   - ⚠ `.github` フォルダは隠しフォルダなので見えないことがあります。
     Macは Finder で `⌘ + Shift + .`、Windowsはエクスプローラーの「表示」→「隠しファイル」で表示できます。
   - うまく上がらない場合：リポジトリ画面で「Add file」→「Create new file」、ファイル名に
     `.github/workflows/daily.yml` と入力し、`daily.yml` の中身を貼り付けて保存してください。

### STEP 2　LINEの通知を準備する（Messaging API）
※以前の「LINE Notify」は2025年3月に終了したため、こちらを使います。無料プランで月200通まで送れます（毎朝1通なら月20通ほど）。

1. <https://developers.line.biz/console/> にLINEアカウントでログイン。
2. 「プロバイダー」を作成（名前は自由。例：`my-kabu`）。
3. 「新規チャネル作成」→「Messaging API」を選び、必要事項を入力して作成。
   （画面の案内でLINE公式アカウントを作る流れになることがあります。その場合は案内どおりに作成し、
   公式アカウントの設定でMessaging APIを有効にしてください）
4. 作成したチャネルの **「Messaging API設定」** タブ：
   - 一番下の「チャネルアクセストークン（長期）」で「発行」→ 表示された長い文字列をメモ → これが **`LINE_CHANNEL_ACCESS_TOKEN`**
   - 同じページのQRコードを自分のLINEで読み取り、**友だち追加** しておく（しないと届きません）
5. **「チャネル基本設定」** タブの一番下にある「あなたのユーザーID」（`U` で始まる文字列）をメモ → これが **`LINE_USER_ID`**

### STEP 3　GitHubに秘密の値を登録する
1. GitHubのリポジトリ画面 →「Settings」→ 左メニュー「Secrets and variables」→「Actions」。
2. 「New repository secret」で次の2つを登録：

| Name | Secret（値） |
|---|---|
| `LINE_CHANNEL_ACCESS_TOKEN` | STEP 2-4 のトークン |
| `LINE_USER_ID` | STEP 2-5 のユーザーID |

> トークンは他人に見せないでください。ここに登録すればコードに直接書く必要はありません。

### STEP 4　自動保存を許可する
「Settings」→「Actions」→「General」→ 下のほうの **Workflow permissions** で
「**Read and write permissions**」を選んで「Save」。

### STEP 5　ダッシュボードを公開する（GitHub Pages）
「Settings」→ 左メニュー「Pages」→ Source を「Deploy from a branch」、
Branch を `main`、フォルダを `/docs` にして「Save」。
数分後、`https://あなたのユーザー名.github.io/kabu-ai/` で見られるようになります。

### STEP 6　試しに動かす
1. リポジトリの「Actions」タブ →（初回は緑のボタンで有効化）→ 左の「毎朝のAI株価分析」→「Run workflow」。
2. 2〜5分ほどで緑のチェックになれば成功。LINEに通知が届き、ダッシュボードにデータが表示されます。
3. 以降は **平日の毎朝7:30ごろ** に自動で動きます（GitHubの混雑で数十分遅れることがあります）。

---

## カスタマイズ

- **銘柄を変える**：`watchlist.csv` を編集。コードは「証券コード＋`.T`」（例：`7203.T`）。
  20〜30銘柄くらいまでなら無料枠で問題なく動きます。
- **シグナルの基準を変える**：`src/signal_rules.py` の数字（例：62%以上で「強い買い」）。
- **利確・損切りの目安**：`src/signal_rules.py` の `take_profit=0.05`（+5%）、`stop_loss=0.03`（-3%）。
  買う前提の値なので、「強い買い」「買い」の銘柄にだけ表示されます。
- **予測する日数**：`src/features.py` の `HORIZON = 5`（答え合わせとダッシュボードの表示も自動で合わせて変わります）。
- **品質チェックの厳しさ**：`src/model.py` の `MIN_AUC = 0.52`。
- **通知時刻**：`.github/workflows/daily.yml` の `cron`（UTC表記。日本時間から9時間引く）。

## 数字の見方

- **上昇確率**：AIが「5営業日後の終値が今日より高い」と考える確率。
- **AUC**：AIの予測力の目安。0.5だと当てずっぽうと同じ、0.55以上ならそこそこ。株価予測は難しいので0.5台前半が普通です。
- **実際の答え合わせ**：過去の予測が5営業日後に当たったかを自動で集計した、本当の成績です（「見送り」の日は集計に入れません）。まずはこの数字が安定するまで（1〜2か月）、
  実際のお金は使わずに様子を見るのがおすすめです。

## よくあるトラブル

| 症状 | 対処 |
|---|---|
| Actionsが赤い×になる | 赤い×をクリック→ログの「エラー」の行を確認。株価取得の失敗は一時的なことが多いので再実行してみてください |
| `git push` で失敗 | STEP 4 の「Read and write permissions」を確認 |
| LINEが届かない | 公式アカウントを友だち追加したか、Secretsの名前が正しいか（大文字・アンダーバー）を確認 |
| ダッシュボードが「データがまだありません」 | 一度Actionsを実行してください。反映に数分かかります |

## 自分のPCで動かす場合（任意）
```bash
pip install -r requirements.txt
python src/main.py   # LINEの設定がなければ、通知内容が画面に表示されるだけです
```
