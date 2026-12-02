/* tests/test_site.py の画面の確かめで使う、DOM の最小の代わり（ブラウザなしで exam.js・study.js・app.js を動かす）。
   black-apron-quiz の tests/fixtures/dom_stub.js を元に、この画面が使う選択子（タグ・.class・[name="x"]・:checked）と
   replaceWith・classList・保存領域（saved に持つ）を足した。時計は呼ぶたびに tick ミリ秒進む（解答の受付の待ちを越える） */
let tick = 1000, now = 0; globalThis.performance = { now: () => (now += tick) };
const saved = {};
class T { constructor(s) { this.textContent = String(s); } }
class N {
  constructor(tag) { Object.assign(this, { tag, children: [], parent: null, attrs: {}, ev: {}, className: '', _t: '', hidden: false, value: '', checked: false, disabled: false }); }
  get classList() {
    const list = () => this.className.split(/\s+/).filter(Boolean);
    const set = (c, on) => { this.className = (on ? [...list().filter(x => x !== c), c] : list().filter(x => x !== c)).join(' '); return on; };
    return { add: c => set(c, true), toggle: (c, on) => set(c, on === undefined ? !list().includes(c) : on), contains: c => list().includes(c) };
  }
  set textContent(v) { this._t = String(v); this.children = []; }
  get textContent() { return this._t + this.children.map(c => c.textContent).join(''); }
  appendChild(c) { c.parent = this; this.children.push(c); return c; }
  append(...cs) { cs.forEach(c => this.appendChild(c)); }
  replaceChildren(...cs) { this.children = []; this._t = ''; this.append(...cs); }
  replaceWith(n) { const p = this.parent; p.children[p.children.indexOf(this)] = n; n.parent = p; this.parent = null; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  addEventListener(k, f) { this.ev[k] = f; }
  focus() { globalThis.focused = this; } blur() {} scrollIntoView() {}
  walk(out) { for (const c of this.children) if (c instanceof N) { out.push(c); c.walk(out); } return out; }
  querySelectorAll(sel) { return this.walk([]).filter(n => matches(n, sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}
function matches(n, sel) {
  const m = /^([a-z0-9]*)((?:\.[\w-]+)*)(?:\[name="([^"]+)"\])?(:checked)?$/.exec(sel);
  if (!m) throw new Error(`dom_stub が読めない選択子: ${sel}`);
  return (!m[1] || n.tag === m[1]) && m[2].split('.').filter(Boolean).every(c => n.classList.contains(c))
    && (!m[3] || n.name === m[3]) && (!m[4] || n.checked);
}
/* 押す・入れる・送る（画面の操作の代わり） */
function click(node) { if (!node.disabled) node.ev.click({}); }
function type(input, value) { input.value = value; input.ev.input({}); }
function buttonOf(root, text) { return root.querySelectorAll('button').find(b => b.textContent === text); }
/* index.html の中で、画面が探す静的な部分（設定の form の中の radio と章の欄）だけを先に作る */
const body = new N('body');
function staticNode(tag, id, parent) { const n = new N(tag); n.id = id; (parent || body).appendChild(n); return n; }
const form = staticNode('form', 'settings-form');
staticNode('fieldset', 'chapter-field', form).appendChild(new N('legend'));
for (const [name, values] of [['mode', ['test', 'study']], ['order', ['random', 'source']], ['filter', ['all', 'wrong', 'unsolved']], ['size', ['10', '20', 'all']]]) {
  values.forEach((v, i) => { const r = form.appendChild(new N('input')); Object.assign(r, { type: 'radio', name, value: v, checked: i === 0 }); });
}
globalThis.document = {
  createElement: t => new N(t), createTextNode: s => new T(s),
  getElementById: id => body.walk([]).find(n => n.id === id) || staticNode('div', id),
  querySelectorAll: sel => body.querySelectorAll(sel), querySelector: sel => body.querySelector(sel),
};
globalThis.window = {
  crypto: { getRandomValues: a => { a[0] = 123456789; return a; } }, scrollTo() {}, addEventListener() {},
  localStorage: { getItem: k => (k in saved ? saved[k] : null), setItem: (k, v) => { saved[k] = String(v); }, removeItem: k => { delete saved[k]; } },
};
