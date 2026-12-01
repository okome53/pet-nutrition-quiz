# 犬猫栄養学 予想問題

犬猫栄養学の講座プリント（スキャン PDF 34 ページ）の括弧・手書きの答え・赤字・選択問題・○× を問題にし、
iPhone の Safari で解けるようにしたテストのアプリ。答えを入力して採点し、間違えた問だけを解き直せる。

- 講座のプリントから転記した問題。**正確さは原本で確かめる**（読みに自信がない答えには、採点の画面で「要確認」が付く）
- 転記と関連文がそろった章から順に入る。まだそろっていない章は出ない
- 記録（どの問を何回解いて何回合ったか）と設定は、このブラウザの中にだけ保存する。サーバーへは何も送らない

## 使い方

1. トップで章・出す問（すべて／間違えた問だけ／まだ解いていない問だけ）・問数（10／20／全問）を選び、「はじめる」
2. 1 問ずつ答える。括弧の問は欄に入力する（全角・半角、カタカナ・ひらがなは区別しない。単位は付けても付けなくてもよい）。
   選択問題と ○× はボタンで選ぶ。下の番号の一覧で問を行き来できる
3. 「採点する」。未入力の問があれば、画面の中で確かめてから採点する（未入力は × として記録する）
4. 採点の画面で、問ごとの ○× と、答えの文・前後の文・PDF のページを見る。関連する別のページの文があれば「補足」に出る
5. 表記の違いで × になった欄は「合っていた」を押すと ○ にできる（解いた回数は増えない。「取り消す」で戻せる）

**iPhone ではホーム画面に追加して使う。** Safari はしばらく開かないサイトの保存を消すことがあり、
ホーム画面に追加すると記録が消えにくくなる（Safari の共有ボタン →「ホーム画面に追加」）。
記録を消したいときはトップの「記録を消す」を押し、もう一度「消す」を押す。

## 手元で開く

```sh
python3 -m http.server -d docs
```

ブラウザで `http://localhost:8000/` を開く。公開は GitHub Pages（main ブランチの `docs/`）から行う。

## 問題データの作り方

元の PDF は `source/nutrition.pdf` に置く（git に入れない）。ページ画像は `work/` に書く（同じく git に入れない）。
転記の決まりの正は [`data/SCHEMA.md`](data/SCHEMA.md)。

1. **ページを画像にする**
   ```sh
   python3 scripts/render_pages.py --pages 1-6    # 省くと全 34 ページ
   ```
   `work/halves/pNN-{L,R}.png`（半面の全体）と、読み用の小分け `work/tiles/pNN-{L,R}-tK.png` ができる。
   小分けの位置は `work/tiles/index.json` にある。逆さに出るページは `data/page_map.json` の半面に `"flip": true` を書く
2. **細部を拡大する**（細かい字・薄い赤字・手書き）
   ```sh
   python3 scripts/zoom.py --page 3 --half L --box 300,1200,1500,1500 --dpi 450
   ```
   `--box` は半面の中の範囲（300dpi の半面の画素）。`work/zoom/` に書く
3. **転記する**: 1 回目の転記を `data/pages/NN.json` に、2 回目の読み（盲読）を `work/verify/NN.blind.json` に書く
4. **突き合わせる**
   ```sh
   python3 scripts/diff_verify.py --pages 1-6
   ```
   食い違いが 0 になるまで直す（残るものには要確認の印と理由を付ける）
5. **関連文を書く**: 章ごとに `data/related/<章>.json`（その章の全問に行を置く。関連文が無ければ `null`）
6. **書き出す**
   ```sh
   python3 scripts/build.py --partial    # 転記の途中はこちら。34 ページそろったら --partial を外す
   ```
   `docs/questions.js`（アプリが読むデータ）と `data/review.md`（本人が原本で確かめる一覧）ができる。
   検査に 1 件でも落ちると何も書き出さず、見つけた問題をすべて出す。
   **`--all`（そろっていない章も出す手元確認用）で書いた `questions.js` はコミットしない**
7. **確かめる**
   ```sh
   python3 -m pytest
   ```

## 構成

| 場所 | 中身 |
|---|---|
| `docs/` | 公開するアプリ（`index.html`・`app.css`・`core.js`＝判定と記録の純関数・`exam.js`＝テストと採点の画面・`app.js`＝トップと保存と起動・`questions.js`＝build が書くデータ・`favicon.svg`・`.nojekyll`） |
| `data/SCHEMA.md` | 転記の形と決まり（判定・章・関連文・公開する章） |
| `data/page_map.json` | ページの半面（`03L` など 68 個）と、資料・並び方・章の対応 |
| `data/pages/NN.json` | ページごとの転記 |
| `data/related/<章>.json` | 問ごとの関連文 |
| `data/doubled_allow.json` | 括弧の答えの重なりの検査で、残してよいと確かめた行 |
| `data/review.md` | build が書く、本人が原本で確かめる一覧 |
| `scripts/` | `render_pages.py`・`zoom.py`（画像）、`validate.py`・`shapes.py`・`doubled.py`（検査）、`build.py`・`review.py`（書き出し）、`diff_verify.py`（突き合わせ）、`common.py`（章の一覧・判定の正規化） |
| `tests/` | pytest（判定の表を Python と JS の両方に通す・build の検査・突き合わせ・画像の切り出し・公開物の禁止事項と画面の流れ） |
| `source/`・`work/` | 元の PDF と、ページ画像・盲読（git に入れない） |
