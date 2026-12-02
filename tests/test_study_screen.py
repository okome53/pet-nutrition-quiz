"""勉強の画面の流れ（答えを見る → 覚えていたか → 記録 → 終わりの数 → もう一度・トップへ戻る）を、DOM の代わりの上で確かめる。

データは test_site.py と同じく、見本を build した questions.js を使う。
"""

from __future__ import annotations

from pathlib import Path

from conftest import run_screen


STUDY_FLOW = """
const rec = id => JSON.parse(saved['pet-nutrition-quiz:v1:records'])[id];
const scr = () => byId('screen-study');
const texts = (root, sel) => root.querySelectorAll(sel).map(p => p.textContent);
const chapters = () => document.querySelectorAll('input[name="chapter"]');
const choose = (name, value) => document.querySelectorAll(`input[name="${name}"]`).forEach(r => { r.checked = r.value === value; });
/* やり方は勉強、章は s6 だけ（見本の s6 は 5 問。括弧 4 問と選択問題 1 問） */
choose('mode', 'study');
chapters().forEach(c => { c.checked = c.value === 's6'; });
byId('settings-form').ev.submit({ preventDefault() {} });
const s = app.study;
const shown = { study: !scr().hidden, test: !byId('screen-test').hidden, toTop: !byId('to-top').hidden, focus: focused.textContent,
  mode: JSON.parse(saved['pet-nutrition-quiz:v1:settings']).mode };
/* 出した直後の「答えを見る」は受け付けない（前の画面の二度押し） */
tick = 100; click(buttonOf(scr(), '答えを見る')); tick = 1000;
const guardedReveal = s.revealed;
const cards = [];
for (let n = 0; n < 10 && !scr().querySelector('h2.score-head'); n++) {
  const id = s.ids[s.index];
  const card = { id, progress: scr().querySelector('p.progress').textContent, heading: scr().querySelector('h2.q-no').textContent,
    inputs: scr().querySelectorAll('input').length, before: texts(scr(), 'button'), slots: texts(scr(), 'span.slot'),
    ctx: texts(scr(), 'p.is-ctx'), choices: texts(scr(), 'li'), hint: texts(scr(), 'p.hint') };
  click(buttonOf(scr(), '答えを見る'));
  Object.assign(card, { shownHeading: scr().querySelector('h2.q-no').textContent, focus: focused.textContent,
    marks: texts(scr(), 'mark'), correct: texts(scr(), 'p.correct'), where: texts(scr(), 'p.where'), ctxAfter: texts(scr(), 'p.is-ctx'),
    after: texts(scr(), 'button'), badge: texts(scr(), 'p.badge-unsure').length });
  /* 答えを出した直後の ○× は受け付けない（「答えを見る」の二度押し） */
  tick = 100; click(buttonOf(scr(), '○ 覚えていた')); tick = 1000;
  card.guarded = s.revealed && s.ids[s.index] === id;
  click(buttonOf(scr(), ['03L-q01', '03L-q06'].includes(id) ? '○ 覚えていた' : '× 覚えていなかった'));
  cards.push(card);
}
const end = { head: scr().querySelector('h2.score-head').textContent, focus: focused.textContent,
  count: scr().querySelector('p.study-count').textContent, buttons: texts(scr(), 'button') };
/* 終わりの画面を出した直後の「もう一度」「トップへ戻る」は受け付けない（最後の ○× の二度押し） */
tick = 100; click(buttonOf(scr(), 'もう一度（同じ設定）')); click(buttonOf(scr(), 'トップへ戻る'));
end.guarded = !!scr().querySelector('h2.score-head') && !scr().hidden; tick = 1000;
const recs = Object.fromEntries(['03L-q01', '03L-q02', '03L-q06'].map(id => [id, rec(id)]));
click(buttonOf(scr(), 'もう一度（同じ設定）'));
const again = [scr().querySelector('p.progress').textContent, app.study.ids.length, app.study.ok, app.study.ng];
/* 勉強の途中でトップへ戻るのは 1 回で（○× は 1 問ずつ記録してある） */
byId('to-top').ev.click();
const left = [byId('screen-top').hidden, app.study, byId('to-top').textContent, byId('leave-note').textContent];
const top = { stat: chapters().find(c => c.value === 's6').parent.textContent, summary: byId('records-summary').textContent,
  mode: document.querySelectorAll('input[name="mode"]').find(r => r.checked).value };
/* ○× の問（s13 の 01L-q03・要確認）をまだ解いていない問だけで 1 問。終わってから「もう一度」を押すと、出せる問が無いのでトップで理由を出す */
choose('filter', 'unsolved');
chapters().forEach(c => { c.checked = c.value === 's13'; });
byId('settings-form').ev.submit({ preventDefault() {} });
const tf = { ids: app.study.ids, hint: texts(scr(), 'p.hint'), ctx: texts(scr(), 'p.is-ctx'), before: texts(scr(), 'button') };
click(buttonOf(scr(), '答えを見る'));
Object.assign(tf, { correct: texts(scr(), 'p.correct'), badge: texts(scr(), 'p.badge-unsure').length });
click(buttonOf(scr(), '× 覚えていなかった'));
Object.assign(tf, { count: scr().querySelector('p.study-count').textContent, rec: rec('01L-q03') });
click(buttonOf(scr(), 'もう一度（同じ設定）'));
const empty = [byId('screen-top').hidden, byId('start-error').textContent, focused === byId('start-error')];
console.log(JSON.stringify({ shown, guardedReveal, cards, end, recs, again, left, top, tf, empty }));
"""
SEEN_BEFORE = "saved['pet-nutrition-quiz:v1:records'] = JSON.stringify({ '03L-q01': { n: 2, ok: 1, last: false, at: 5 } });"


def test_study_reveal_mark_records_and_end(tmp_path: Path, sample_build: dict) -> None:
    """勉強: 1 問ずつ（入力欄も答えのボタンも無い）→「答えを見る」で正解と解説 →「○ 覚えていた」「× 覚えていなかった」で
    テストと同じ記録に足して次の問へ。二度押しは受け付けない。最後に ○ と × の数。途中でトップへ戻るのは 1 回で戻る"""
    data_js = sample_build["paths"]["js"].read_text(encoding="utf-8")
    got = run_screen(tmp_path, data_js, STUDY_FLOW, SEEN_BEFORE)
    assert got["shown"] == {"study": True, "test": False, "toTop": True, "focus": "問 1", "mode": "study"}
    assert got["guardedReveal"] is False
    cards = {c["id"]: c for c in got["cards"]}
    assert sorted(cards) == ["03L-q01", "03L-q02", "03L-q04", "03L-q05", "03L-q06"]
    assert [c["progress"] for c in got["cards"]] == [f"勉強 {i} / 5" for i in range(1, 6)]
    for c in got["cards"]:
        assert c["inputs"] == 0 and c["before"] == ["答えを見る"]                      # 入力欄も答えのボタンも無い
        assert c["after"] == ["○ 覚えていた", "× 覚えていなかった"] and c["guarded"] is True
        assert c["shownHeading"] == f"{c['heading']}　答え" and c["focus"] == c["shownHeading"]
    ctx = ["利点：比較的安価で、（保存）がきく。", "欠点：ウェットフードよりも嗜好性が低い。"]
    q01 = cards["03L-q01"]
    assert q01["slots"] == ["①"] and q01["ctx"] == ctx and q01["hint"] == []      # 前後の文は全文（今の問の答えだけ伏せる）
    assert q01["marks"] == ["10"] and q01["correct"] == ["① 正解: 10（%）"] and q01["ctxAfter"] == ctx
    assert q01["where"] == ["PDF 3 ページ（左）"] and q01["badge"] == 0
    q04 = cards["03L-q04"]
    assert q04["correct"] == ["① 正解: 定量", "② 正解: 1〜2（%）"] and q04["badge"] == 1   # 要確認の札
    q06 = cards["03L-q06"]                                                            # 選択問題は選択肢を文で並べる
    assert q06["choices"] == ["A　ヒト", "B　犬"] and q06["ctx"] == [] and q06["slots"] == []
    assert q06["correct"] == ["正解: A ヒト"] and q06["ctxAfter"] == ["添加物の役割：美しく、（　）する。"]
    assert got["end"] == {"head": "5 問中 2 問を覚えていた", "focus": "5 問中 2 問を覚えていた",
                          "count": "○ 覚えていた 2 問・× 覚えていなかった 3 問", "buttons": ["もう一度（同じ設定）", "トップへ戻る"], "guarded": True}
    recs = got["recs"]
    assert {k: recs["03L-q01"][k] for k in ("n", "ok", "last")} == {"n": 3, "ok": 2, "last": True} and recs["03L-q01"]["at"] > 5
    assert sorted(recs["03L-q02"]) == ["at", "last", "n", "ok"]                        # テストと同じ形の記録
    assert {k: recs["03L-q02"][k] for k in ("n", "ok", "last")} == {"n": 1, "ok": 0, "last": False}
    assert {k: recs["03L-q06"][k] for k in ("n", "ok", "last")} == {"n": 1, "ok": 1, "last": True}
    assert got["again"] == ["勉強 1 / 5", 5, 0, 0]
    assert got["left"] == [False, None, "トップへ戻る", ""]
    assert got["top"]["stat"].endswith("正答率 40%・解いた数 5 / 5") and got["top"]["mode"] == "study"
    assert got["top"]["summary"] == "解いた問 5 / 9・最後の答えが ○ の問 2"
    tf = got["tf"]
    assert tf["ids"] == ["01L-q03"] and tf["ctx"] == [] and tf["before"] == ["答えを見る"]
    assert tf["hint"] == ["正しい（○）か誤り（×）かを考えてから、答えを見ます。"]
    assert tf["correct"] == ["正解: ○"] and tf["badge"] == 1
    assert tf["count"] == "○ 覚えていた 0 問・× 覚えていなかった 1 問"
    assert {k: tf["rec"][k] for k in ("n", "ok", "last")} == {"n": 1, "ok": 0, "last": False}
    assert got["empty"] == [False, "選んだ章に、まだ解いていない問がありません。", True]


ORDER_FLOW = """
const choose = (name, value) => document.querySelectorAll(`input[name="${name}"]`).forEach(r => { r.checked = r.value === value; });
const hidden = [];
choose('mode', 'test'); byId('settings-form'); document.querySelectorAll('input[name="mode"]')[0].ev.change({});
hidden.push(byId('order-field').hidden);
choose('mode', 'study'); document.querySelectorAll('input[name="mode"]')[1].ev.change({});
hidden.push(byId('order-field').hidden);
choose('order', 'source'); choose('size', 'all');
byId('settings-form').ev.submit({ preventDefault() {} });
const studyIds = app.study.ids.slice();
byId('to-top').ev.click();
/* テストは並べ方を資料の順にしていても、ランダムのまま */
choose('mode', 'test'); choose('order', 'source'); choose('size', 'all');
byId('settings-form').ev.submit({ preventDefault() {} });
const testIds = app.test.ids.slice();
console.log(JSON.stringify({ hidden, studyIds, testIds, all: QUESTIONS.map(q => q.id),
  saved: JSON.parse(saved['pet-nutrition-quiz:v1:settings']).order }));
"""


def test_study_in_source_order(tmp_path: Path, sample_build: dict) -> None:
    """勉強で「資料（PDF）の順」を選ぶと、問を資料の順に全部出す。並べ方の欄は勉強のときだけ出し、テストはランダムのまま"""
    data_js = sample_build["paths"]["js"].read_text(encoding="utf-8")
    got = run_screen(tmp_path, data_js, ORDER_FLOW, "")
    assert got["hidden"] == [True, False]
    assert got["studyIds"] == got["all"]
    assert sorted(got["testIds"]) == sorted(got["all"]) and got["testIds"] != got["all"]
    assert got["saved"] == "source"
