// ドラフトのサイトの画面。すぐに終わる計算は engine.js を直接、時間のかかる計算は worker.js に頼む。
import { connect } from './engine.js';

const TURNS = 42, PACK = 14, DECK = 40;
const LANDS = [14, 19]; // 採点するデッキの土地の枚数。実際のデッキのほぼすべてが入り、外れると計算式が当てにならない
const COLORS = [['W', '白', '平地'], ['U', '青', '島'], ['B', '黒', '沼'], ['R', '赤', '山'], ['G', '緑', '森']];
const RARITIES = ['mythic', 'rare', 'uncommon', 'common'];
const LOOKS = [['image', '画像'], ['text', '文面'], ['name', '名前']]; // カードの見せ方
const SAVE = 'trk-draft';

const $ = (selector, root = document) => root.querySelector(selector);
const esc = text => String(text).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const signed = x => (x > -0.05 && x < 0.05 ? '±0.0' : `${x > 0 ? '+' : '−'}${Math.abs(x).toFixed(1)}`);
const sum = values => values.reduce((a, b) => a + b, 0);

let engine, worker, cards, decks, tables, basics;
/** 卓、手番順のピック（取れるカードがない手番は -1）、画面。main はデッキに入れるピックの位置、lands は基本土地の枚数（自動なら null）、
    hint は先読みを見るか、look は画面ごとの、カードの見せ方 */
let state;
let shown = []; // 今のパックのカード（画面の並び）
let selected = null; // shown のうち、選んでいるカードの位置
let ahead = []; // 先に読んでいる画像。参照がなくなると捨てられるので、表示するまで持っておく

/* ---- 時間のかかる計算。同じ計算は1回だけ頼み、優先するものから1つずつ進める ---- */

const jobs = new Map();
let running = null;

function ask(priority, ...words) {
  const key = words.flat().join(' ');
  if (!jobs.has(key)) jobs.set(key, { key, priority });
  else jobs.get(key).priority = Math.min(priority, jobs.get(key).priority);
  pump();
  return jobs.get(key).answer;
}

function pump() {
  if (running) return;
  running = [...jobs.values()].filter(job => !job.done).sort((a, b) => a.priority - b.priority)[0];
  if (running) worker.postMessage(running.key);
}

function finished({ data }) {
  running = null;
  const job = jobs.get(data.key);
  if (job) {
    Object.assign(job, { done: true, answer: data.answer });
    if (data.error) console.error(data.key, data.error);
    lookahead();
    if (state.view === 'draft') paintHints();
    if (state.view === 'score') paintScore();
  }
  pump();
}

/** 手番 turn のパックの、候補ごとの見込み（よい順）。まだなら undefined */
const outlook = (turn, priority) => ask(priority, 'outlook', state.table, state.picks.slice(0, turn));

/** 先読みのデッキ。見込みが最もよいカードを、手番ごとに取り続ける。見込みを1手ずつ頼み、終わるまでは undefined */
function lookahead() {
  const picks = [];
  while (picks.length < TURNS) {
    const rows = ask(2, 'outlook', state.table, picks);
    if (!rows) return undefined;
    picks.push(rows.length ? rows[0][0] : -1);
  }
  return ask(2, 'deck', picks.filter(id => id >= 0));
}

/* ---- カードの表示 ---- */

const symbolName = { W: '白', U: '青', B: '黒', R: '赤', G: '緑', C: '無色', T: 'タップ' };

function symbol(text) {
  const [a, b] = text.slice(1, -1).split('/');
  if (b && b !== 'P') {
    return `<span class="pip" role="img" aria-label="${symbolName[a]}か${symbolName[b]}" style="background:linear-gradient(135deg,var(--${a}) 50%,var(--${b}) 50%)"></span>`;
  }
  if (b) return `<span class="pip" style="background:var(--${a})">Φ</span>`;
  if (symbolName[a]) return `<svg class="pip" role="img" aria-label="${symbolName[a]}"><use href="#m-${a}"/></svg>`;
  return `<span class="pip">${esc(a)}</span>`;
}

const symbols = text => text.replace(/\{[^}]+\}/g, symbol);

/** カードの文面。short なら、（）の中の注釈を省く */
const rules = (text, short) => (short ? text.replace(/（[^（）]*）/g, '') : text)
  .split('\n').filter(line => line.trim()).map(line => `<span>${symbols(esc(line))}</span>`).join('');

/** 札につける属性。枠の色は、1〜2色ならその色、3色以上は金、色がなければアーティファクトか土地の色 */
function frame(card) {
  const own = [...card.colors];
  const [a, b = a] = own.length > 2 ? [card.cost ? 'M' : 'L'] : own.length ? own : [card.cost ? 'N' : 'L'];
  return `data-card="${card.id}" style="--a:var(--${a});--b:var(--${b})"`;
}

const star = card => `<svg class="star ${card.rarity}"><use href="#star"/></svg>`;

const face = (card, short) => `
  <span class="top"><b>${esc(card.name)}</b><span class="cost">${symbols(card.cost)}</span></span>
  <span class="type">${star(card)}${esc(card.type)}</span>
  <span class="text">${card.kind === 'basic' ? symbol(`{${card.colors}}`) : `<span class="lines">${rules(card.text, short)}</span>`}</span>
  ${card.size ? `<span class="size">${esc(card.size)}</span>` : ''}`;

const strip = (card, end = '') => `<b>${esc(card.name)}</b><span class="cost">${symbols(card.cost)}${end}</span>`;

/** カードの画像。文面の上に重ねるので、読めるまで、または読めないときは、文面が見える */
const image = card => `<img src="${esc(card.image)}" alt="">`;

/** 押せる札。i は押したときに使う位置。end があれば、パックの札として見込みの欄を付ける */
function piece(card, i, look, end) {
  const tag = `data-i="${i}" ${frame(card)}`;
  if (look === 'name') return `<button class="strip" ${tag}>${strip(card, end ? '<em class="foot"></em>' : '')}</button>`;
  const [again, foot] = end ? ['<span class="again">もう1回押すと取る</span>', '<span class="foot"></span>'] : ['', ''];
  if (look === 'text') return `<button class="card" ${tag}>${face(card, true)}${again}${foot}</button>`;
  return `<button class="scan" ${tag}><span class="card">${face(card, true)}${image(card)}${again}</span>${foot}</button>`;
}

const rank = card => [card.kind === 'basic', RARITIES.indexOf(card.rarity), card.colors.length !== 1,
  'WUBRG'.indexOf(card.colors[0]), card.kind === 'land', card.mv, card.id];
const byRank = (a, b) => {
  const [x, y] = [rank(a), rank(b)], k = x.findIndex((v, i) => v !== y[i]);
  return k < 0 ? 0 : x[k] - y[k];
};
const byCost = (a, b) => a.mv - b.mv || 'WUBRG'.indexOf(a.colors[0]) - 'WUBRG'.indexOf(b.colors[0]) || a.id - b.id;

/** マナ総量ごとの組。[見出し, カード] のうち、カードのあるものだけ */
function curve(list) {
  const lands = list.filter(x => x.card.kind === 'land' || x.card.kind === 'basic');
  const spells = list.filter(x => !lands.includes(x)).sort((a, b) => byCost(a.card, b.card));
  const groups = [1, 2, 3, 4, 5, 6].map(n => [n === 1 ? '1マナ以下' : n === 6 ? '6マナ以上' : `${n}マナ`,
    spells.filter(x => Math.min(6, Math.max(1, x.card.mv)) === n)]);
  return [...groups, ['土地', lands]];
}

/* ---- 状態 ---- */

const taken = () => state.picks.map((id, i) => ({ i, card: cards[id] })).filter(x => x.card);
const pool = () => taken().filter(x => x.card.kind !== 'basic'); // 基本土地はいくらでも足せるので、候補にしない
const pack = () => engine('pack', state.table, state.picks).map(id => cards[id]).sort(byRank);

function save() {
  try { localStorage.setItem(SAVE, JSON.stringify(state)); } catch { /* 保存できない環境でも、そのまま使える */ }
}

function begin(table, keep = {}) {
  jobs.clear();
  selected = null;
  state = { table, picks: [], view: 'draft', main: [], lands: null, hint: false, look: { draft: 'image', deck: 'name' }, ...keep };
  for (const who of ['human', 'best']) ask(2, who, table);
  lookahead();
  if (location.hash !== `#t${table}`) location.replace(`#t${table}`);
}

/** 保存した状態を読む。今のデータで続けられなければ null */
function restored(saved) {
  try {
    const { table, picks, view, main, lands, hint, look } = saved;
    if (!(table < tables) || !Array.isArray(picks) || picks.length > TURNS) return null;
    if (picks.length) {
      const last = engine('pack', table, picks.slice(0, -1));
      if (last.length ? !last.includes(picks.at(-1)) : picks.at(-1) !== -1) return null;
    }
    const done = picks.length === TURNS;
    const ok = Array.isArray(main) && main.every(i => cards[picks[i]]) && (!lands || lands.length === 5);
    const known = (name, usual) => (LOOKS.some(([id]) => id === name) ? name : usual);
    return { table, picks, view: done && ok && ['deck', 'score'].includes(view) ? view : 'draft', main: ok ? main : [], lands: ok ? lands : null, hint: !!hint, look: { draft: known(look?.draft, 'image'), deck: known(look?.deck, 'name') } };
  } catch {
    return null;
  }
}

/** 取れるカードがない手番を飛ばす。最後まで取っていたら、デッキ作成に進む */
function advance() {
  selected = null;
  while (state.picks.length < TURNS && !engine('pack', state.table, state.picks).length) state.picks.push(-1);
  if (state.picks.length === TURNS) {
    state.main = [];
    state.lands = null;
    const best = engine('deck', pool().map(x => x.card.id)).deck;
    const count = list => COLORS.map(([c]) => [c, sum(list.map(card => (needs(card).some(n => n === c) ? 1 : 0)))]);
    const top = count(best ? best.map(id => cards[id]) : pool().map(x => x.card)).sort((a, b) => b[1] - a[1]);
    for (const [color, n] of top.slice(0, 2)) if (n) toggleColor(color, true);
    show('deck');
  } else {
    render();
  }
}

function take(card) {
  state.picks.push(card.id);
  advance();
  $('.pack')?.classList.add('passed');
  const top = $('#draft .bar');
  if (top?.getBoundingClientRect().top < 0) top.scrollIntoView();
}

function undo() {
  while (state.picks.at(-1) === -1) state.picks.pop(); // カードがなかった手番
  state.picks.pop();
  selected = null;
  show('draft');
}

function show(view) {
  state.view = view;
  render();
  scrollTo(0, 0);
  $('section:not([hidden]) h2').focus();
}

/* ---- デッキ ---- */

/** 唱えるのに要る色の記号。混成は「WU」のように2色 */
const needs = card => (card.cost.match(/\{[^}]+\}/g) ?? []).map(s => s.replace(/[^WUBRG]/g, '')).filter(Boolean);
const castable = (card, colors) => needs(card).every(n => [...n].some(c => colors.includes(c)));

/** デッキのカードの色（多い順ではなく WUBRG の順） */
function deckColors() {
  const used = new Set(state.main.flatMap(i => needs(cards[state.picks[i]])).filter(n => n.length === 1));
  return COLORS.map(([c]) => c).filter(c => used.has(c));
}

/** 色を加えると、新しく唱えられるようになるカードを入れる。外すと、唱えられなくなるカードを外す */
function toggleColor(color, on) {
  const before = deckColors();
  const colors = on ? [...before, color] : before.filter(c => c !== color);
  const inside = new Set(state.main);
  for (const { i, card } of pool()) {
    if (card.kind === 'land') {
      const fits = colors.length > 1 && colors.every(c => card.colors.includes(c));
      if (on ? fits : !fits) inside[on ? 'add' : 'delete'](i);
    } else if (on ? castable(card, colors) && !castable(card, before) || !before.length && castable(card, colors) : !castable(card, colors)) {
      inside[on ? 'add' : 'delete'](i);
    }
  }
  state.main = [...inside].sort((a, b) => a - b);
}

/** デッキの形。土地、クリーチャー、軽いカード、重いカードの枚数と、土地以外の平均マナ総量 */
function shape(ids) {
  const spells = ids.map(id => cards[id]).filter(c => c.kind !== 'land' && c.kind !== 'basic');
  const count = test => spells.filter(test).length;
  return {
    lands: ids.length - spells.length, spells: spells.length, creatures: count(c => c.kind === 'creature'),
    light: count(c => c.mv <= 2), heavy: count(c => c.mv >= 5), average: sum(spells.map(c => c.mv)) / Math.max(1, spells.length),
  };
}

/** 今のデッキ。list は基本土地以外のカード、lands は基本土地の枚数、ids は全部のカード */
function deck() {
  const list = state.main.map(i => ({ i, card: cards[state.picks[i]] })), own = list.map(x => x.card.id);
  let { lands } = state;
  if (!lands) {
    const { lands: special, spells } = shape(own);
    lands = spells ? engine('lands', Math.max(0, (spells > 23 ? 16 : 17) - special), own) : [0, 0, 0, 0, 0];
  }
  return { list, lands, ids: [...own, ...lands.flatMap((n, k) => Array(n).fill(basics[k]))] };
}

/** 採点する前に直すところ。なければ空 */
function problem(ids) {
  const off = ids.length - DECK, { lands } = shape(ids);
  if (off) return off > 0 ? `${off}枚多い` : `あと${-off}枚`;
  return lands < LANDS[0] || lands > LANDS[1] ? `土地を${LANDS.join('〜')}枚に` : '';
}

/** 取ったカードで最も推定勝率の高い組み方にする。組めなければ false */
function autoBuild() {
  const best = engine('deck', pool().map(x => x.card.id)).deck;
  if (!best) return false;
  const rest = [...best];
  state.main = pool().filter(({ card }) => {
    const at = rest.indexOf(card.id);
    if (at >= 0) rest.splice(at, 1);
    return at >= 0;
  }).map(x => x.i);
  const lands = basics.map(id => best.filter(c => c === id).length);
  state.lands = null; // 自動の割り振りと同じなら、カードを入れ替えたときに合わせて変わるよう、自動のままにする
  if (String(deck().lands) !== String(lands)) state.lands = lands;
  return true;
}

/** 実際のデッキの9割が入る範囲から外れているところ */
function unusual(ids) {
  const { lands, creatures, light, heavy, average } = shape(ids);
  const checks = [
    ['土地', lands, 16, 17, '枚'], ['クリーチャー', creatures, 11, 18, '枚'], ['2マナ以下のカード', light, 6, 14, '枚'],
    ['5マナ以上のカード', heavy, 1, 7, '枚'], ['土地以外の平均マナ総量', Math.round(average * 10) / 10, 2.5, 3.7, ''],
  ];
  return checks.filter(([, n, low, high]) => n < low || n > high)
    .map(([name, n, low, high, unit]) => `${name} ${n}${unit}（多くのデッキは${low}〜${high}${unit}）`);
}

/* ---- 画面 ---- */

function render() {
  const done = state.picks.length, ready = done === TURNS && !problem(deck().ids);
  if (state.view === 'score' && !ready) state.view = 'deck';
  save();
  $('#registry').textContent = `TRK-${String(state.table).padStart(4, '0')}`;
  $('#windows').innerHTML = Array.from({ length: TURNS }, (_, k) => `<i class="${k < done ? 'lit' : k === done ? 'now' : ''}"></i>`).join('');
  $('#windows').setAttribute('aria-label', `${TURNS}手のうち${done}手を終えました`);
  for (const button of document.querySelectorAll('nav button')) {
    const view = button.dataset.view;
    button.disabled = view === 'deck' && done < TURNS || view === 'score' && !ready;
    button.setAttribute('aria-current', view === state.view ? 'step' : 'false');
  }
  $('#losing').hidden = !done || done === TURNS && state.view === 'score';
  for (const section of document.querySelectorAll('section')) {
    section.hidden = section.id !== state.view;
    section.replaceChildren();
  }
  ({ draft: renderDraft, deck: renderDeck, score: renderScore })[state.view]();
}

const toggle = (id, name, on) => `<label class="switch"><input type="checkbox" id="${id}" ${on ? 'checked' : ''}>${name}</label>`;
const looks = () => `<div class="looks" role="group" aria-label="カードの見せ方">${LOOKS.map(([id, name]) =>
  `<button data-look="${id}" aria-pressed="${id === state.look[state.view]}">${name}</button>`).join('')}</div>`;
const place = turn => `${Math.floor(turn / PACK) + 1}パック目 ${turn % PACK + 1}手目`;

function renderDraft() {
  const turn = state.picks.length, look = state.look.draft;
  shown = turn < TURNS ? pack() : [];
  const counts = COLORS.map(([c]) => pool().filter(x => x.card.cost && x.card.colors.includes(c)).length);
  $('#draft').innerHTML = `
    <div class="work">
      <div class="bar">
        <h2 tabindex="-1">${turn < TURNS ? place(turn) : '42枚を取り終えました'}</h2>
        <button id="undo" ${turn ? '' : 'disabled'}>1手戻す</button>
        ${toggle('hint', '先読み', state.hint)}${looks()}
      </div>
      ${state.hint ? '<p class="note">数字は、そのカードを取ると最後にどのくらいの推定勝率のデッキになりそうかの見込みです。</p>'
    : turn ? '' : '<p class="note">カードを押すと選び、もう1回押すと取ります。42枚を取ったら、デッキを組んで採点します。</p>'}
      ${turn < TURNS ? `<div class="pack ${look} ${state.hint ? 'hints' : ''} ${turn >= PACK && turn < 2 * PACK ? 'back' : ''}">
        ${shown.map((card, i) => piece(card, i, look, true)).join('')}
      </div>` : '<button class="main" data-go="deck">デッキを組む</button>'}
    </div>
    <aside>
      <div class="peek ${look}"></div>
      <div class="pool">
        <h3>取ったカード ${taken().length}</h3>
        <p class="counts">${COLORS.map(([c], k) => `<span>${symbol(`{${c}}`)}${counts[k]}</span>`).join('')}</p>
        ${curve(taken()).filter(([, group]) => group.length).map(([name, group]) => `<h4>${name}</h4><ul>${group.map(({ card }) => `<li class="strip" ${frame(card)}>${strip(card)}</li>`).join('')}</ul>`).join('') || '<p class="note">まだありません。</p>'}
      </div>
    </aside>`;
  if (turn < TURNS) outlook(turn, state.hint ? 0 : 1);
  if (selected !== null) peek(shown[selected], true);
  paintHints();
  if (look === 'image' && turn + 1 < TURNS) preload();
}

/** 次の手番のパックの画像を、先に読んでおく。中身は、今どのカードを取っても変わらない */
function preload() {
  ahead = engine('pack', state.table, [...state.picks, shown[0].id])
    .map(id => Object.assign(new Image(), { fetchPriority: 'low', src: cards[id].image }));
}

/** パックの札の、選んでいる印と、先読みを見るときの見込み */
function paintHints() {
  if (!shown.length) return;
  const turn = state.picks.length;
  const rows = state.hint ? outlook(turn, 0) : null;
  for (const button of document.querySelectorAll('.pack button')) {
    const i = +button.dataset.i, foot = $('.foot', button), row = rows?.find(([id]) => id === shown[i].id);
    button.setAttribute('aria-pressed', i === selected);
    button.classList.toggle('best', !!row && row === rows[0]);
    foot.innerHTML = !state.hint ? '' : !rows ? '計算中' : !row ? '比べません'
      : `${row[1].toFixed(1)}% ${row === rows[0] ? '最もよい' : `<span>${signed(-row[2])}</span>`}`;
  }
}

function select(i) {
  selected = i;
  peek(shown[i], true);
  paintHints();
  $('.pack [aria-pressed="true"]').scrollIntoView({ block: 'nearest' });
}

const wide = () => matchMedia('(min-width: 1000px)').matches; // 横に、カードを大きく見せる欄がある幅

/** カードを大きく見せる。button なら、取るボタンも付ける。ドラフト中の狭い画面では、画像より読みやすい文面にする */
function peek(card, button = false) {
  const box = $(`#${state.view} .peek`), score = state.view === 'score', key = card ? `${card.id} ${button}` : '';
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  const picture = state.look[state.view] !== 'text' && (score || wide());
  box.classList.toggle('chosen', !!card && (score || button));
  box.innerHTML = card ? `<div class="card full" ${frame(card)}>${face(card, false)}${picture ? image(card) : ''}</div>${button ? '<button class="main" id="take">このカードを取る</button>' : ''}` : '';
}

function renderDeck() {
  const now = deck(), form = shape(now.ids), wrong = problem(now.ids), colors = deckColors(), look = state.look.deck;
  const groups = (list, empty) => curve(list).some(([, group]) => group.length)
    ? curve(list).map(([name, group]) => `<div class="group ${group.length ? '' : 'none'}" style="--n:${group.length}"><h4>${name} <span>${group.length}</span></h4>${group.map(({ i, card }) => piece(card, i, look)).join('')}</div>`).join('')
    : `<p class="note">${empty}</p>`;
  const rest = pool().filter(x => !state.main.includes(x.i));
  $('#deck').innerHTML = `
    <div class="work">
      <div class="bar">
        <h2 tabindex="-1">デッキを組む</h2>
        <button id="auto">自動で組む</button>
        <button id="clear" ${state.main.length ? '' : 'disabled'}>全部外す</button>
        ${looks()}
      </div>
      <p class="note" id="message" role="status"></p>
      <fieldset class="colors"><legend>色ごとに出し入れ</legend>${COLORS.map(([c, name]) =>
    `<button data-color="${c}" aria-pressed="${colors.includes(c)}">${symbol(`{${c}}`)}${name}</button>`).join('')}</fieldset>
      <h3>デッキ ${now.list.length}</h3>
      <div class="curve ${look}">${groups(now.list, '下のカードを押すと、デッキに入ります。')}</div>
      <div class="bar">
        <h3>基本土地 ${sum(now.lands)}</h3>
        ${toggle('landsAuto', '自動で割り振る', !state.lands)}
      </div>
      <div class="lands">${COLORS.map(([c, , land], k) => `<div class="stepper" style="--a:var(--${c})">
        <button data-land="${k}" data-step="-1" aria-label="${land}を1枚減らす" ${now.lands[k] ? '' : 'disabled'}>−</button>
        <span>${land} <b>${now.lands[k]}</b></span>
        <button data-land="${k}" data-step="1" aria-label="${land}を1枚増やす">＋</button></div>`).join('')}</div>
      <h3>使わないカード ${rest.length}</h3>
      <div class="curve rest ${look}">${groups(rest, 'ありません。')}</div>
    </div>
    <aside>
      <div class="tally">
        <p class="total ${wrong ? 'off' : ''}"><b class="numerals">${now.ids.length}</b><span>/ ${DECK}枚<br>${wrong}</span></p>
        <p class="facts"><span>土地 ${form.lands}</span><span>クリーチャー ${form.creatures}</span><span>平均 ${form.average.toFixed(1)}マナ</span></p>
        <button class="main" id="submit" ${wrong ? 'disabled' : ''}>採点する</button>
      </div>
      <div class="peek ${look}"></div>
    </aside>`;
}

/* ---- 採点 ---- */

/** 実際のデッキのうち、推定勝率が win より低いものの割合 */
function below(win) {
  const at = (win - decks.from) / decks.step;
  return sum(decks.counts.map((n, k) => n * Math.min(1, Math.max(0, at - k)))) / sum(decks.counts);
}

/** 採点の結果: デッキ ids、その点数 mine、同じカードの最善 same、時間のかかる計算の答え human、ai、best */
let report;
let tab; // 見比べているデッキ

function renderScore() {
  const { ids } = deck();
  report = { ids, mine: engine('score', ids), same: engine('deck', pool().map(x => x.card.id)) };
  tab = 'mine';
  for (let turn = 0; turn < TURNS; turn++) if (state.picks[turn] >= 0) outlook(turn, 3);
  $('#score').innerHTML = '<div id="result"></div><div id="build"></div><div id="review"></div><div id="compare"></div><div class="peek"></div>';
  paintBuild();
  paintScore();
}

/** 時間のかかる計算の答えが届くたびに、関わるところを描き直す */
function paintScore() {
  const others = { human: ask(1, 'human', state.table), best: ask(1, 'best', state.table), ai: lookahead() };
  const known = Object.values(others).filter(Boolean).length;
  if (known !== report.known) {
    Object.assign(report, others, { known });
    paintResult();
    paintCompare();
  }
  if (!$('#review .rounds')) paintReview();
}

function paintResult() {
  const { ids, mine, same, human, ai, best } = report;
  const position = Math.max(1, Math.round((1 - below(mine.win)) * 100));
  const rows = [
    ['最高デッキ', '先のパックをすべて知っている場合の上限', best],
    ['先読み', '毎回、見込みが最もよいカードを取ったデッキ', ai],
    ['同じカードの最善', 'あなたの42枚で組める最もよいデッキ', same],
    ['17Lands の利用者', 'このパックを実際に取った人のカードで組める最もよいデッキ', human],
  ].sort((a, b) => (b[2]?.win ?? 0) - (a[2]?.win ?? 0));
  const wins = [mine.win, ...rows.map(r => r[2]?.win).filter(Boolean)];
  const low = Math.min(44, Math.floor(Math.min(...wins)) - 1), high = Math.max(72, Math.ceil(Math.max(...wins)) + 1);
  const x = win => (win - low) / (high - low) * 100;
  const peak = Math.max(...decks.counts);
  const hill = decks.counts.map((n, k) => [x(decks.from + (k + .5) * decks.step), 100 - n / peak * 92]).filter(([at]) => at >= 0 && at <= 100);
  const area = `<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d="M${hill[0][0]} 100L${hill.map(p => p.map(v => v.toFixed(2)).join(' ')).join('L')}L${hill.at(-1)[0]} 100z"/></svg>`;
  const row = ([name, note, answer]) => {
    const [a, b] = [answer?.win ?? mine.win, mine.win].map(x).sort((a, b) => a - b);
    return `<div class="row"><div class="label"><b>${name}</b><small>${note}</small></div>
        <div class="lane">${answer?.win ? `<i class="gap" style="left:${a}%;width:${b - a}%"></i><i class="dot" style="left:${x(answer.win)}%"></i>` : ''}</div>
        <p class="value">${answer?.win ? `<b>${answer.win.toFixed(1)}%</b> ${signed(answer.win - mine.win)}` : answer ? '組めません' : '計算中'}</p></div>`;
  };
  const gap = ai?.win ? ai.win - mine.win : 0, warnings = unusual(ids);
  const versus = !ai ? '同じ卓を先読みで取ったデッキと比べています。' : !ai.win ? '同じ卓を先読みで取ったカードでは、デッキを自動で組めません。'
    : gap >= .05 ? `同じ卓を先読みで取ったデッキまで、あと${gap.toFixed(1)}ポイントです。` : gap > -.05 ? '同じ卓を先読みで取ったデッキと並びました。'
      : `同じ卓を先読みで取ったデッキを、${(-gap).toFixed(1)}ポイント上回りました。`;
  $('#result').innerHTML = `
    <div class="verdict">
      <h2 tabindex="-1">推定勝率 <b class="numerals">${mine.win.toFixed(1)}<small>%</small></b></h2>
      <div>
        <p class="lead">17Lands の利用者のデッキ100個と並べると、上から${position}番目くらいの強さです。</p>
        <p>${versus}</p>
      </div>
    </div>
    ${warnings.length ? `<p class="warning">実際のデッキにあまりない形なので、推定が外れやすくなっています: ${warnings.map(esc).join('、')}</p>` : ''}
    <div class="scale" style="--you:${x(mine.win)}%">
      <div class="row flag"><div class="lane"><b>あなたのデッキ ${mine.win.toFixed(1)}%</b></div></div>
      <div class="row spread"><div class="label"><b>実際のデッキの分布</b><small>17Lands の利用者のデッキ${(sum(decks.counts) / 1e4).toFixed(1)}万個。色の濃い側が、あなたより低いデッキ</small></div>
        <div class="lane">${area}<div class="beaten">${area}</div></div></div>
      ${rows.map(row).join('')}
      <div class="row axis"><div class="lane">${[45, 50, 55, 60, 65, 70].map(v => `<span style="left:${x(v)}%">${v}%</span>`).join('')}</div></div>
    </div>`;
}

function paintBuild() {
  const { ids, mine, same } = report;
  const widest = Math.max(1, ...mine.parts.map(p => Math.abs(p.points)));
  const diff = (a, b) => { const rest = [...b]; return a.filter(id => { const at = rest.indexOf(id); if (at >= 0) rest.splice(at, 1); return at < 0; }); };
  const gain = same.win - mine.win;
  const list = (title, items) => `<div><h4>${title}</h4><ul>${items.map(id => cards[id]).sort(byCost).map(card => `<li class="strip" ${frame(card)}>${strip(card)}</li>`).join('') || '<li class="note">なし</li>'}</ul></div>`;
  $('#build').innerHTML = `
    <div class="parts">
      <h3>推定勝率の内訳</h3>
      <p class="note">平均的なデッキの ${mine.average.toFixed(1)}% から、要素ごとに足し引きした値です。</p>
      ${mine.parts.map(p => `<div class="part"><b>${esc(p.name)}</b><i class="${p.points < 0 ? 'minus' : ''}" style="--size:${Math.abs(p.points) / widest * 50}%"></i><span>${signed(p.points)}</span><small>${esc(p.note) || '入れたカードの強さの合計'}</small></div>`).join('')}
    </div>
    <div class="fix">
      <h3>${!same.deck ? '組み方は比べられません' : gain < .05 ? 'これ以上の組み方は見つかりません' : `組み方だけで、あと${gain.toFixed(1)}ポイント上がります`}</h3>
      ${!same.deck ? '<p>取ったカードでは、比べる相手になる1〜2色のデッキを自動で組めません。</p>'
    : gain < .05 ? '<p>同じ42枚から探した最もよいデッキと、ほぼ同じ推定勝率です。</p>'
      : `<div class="swap">${list('入れる', diff(same.deck, ids))}${list('外す', diff(ids, same.deck))}</div>`}
      <p class="buttons">${same.deck && gain >= .05 ? '<button id="apply">この組み方に直す</button>' : ''}<button data-go="deck">デッキを直す</button><button id="copy">デッキリストをコピー</button></p>
      <p class="note" id="copied" role="status"></p>
    </div>`;
}

function paintReview() {
  const turns = state.picks.map((id, turn) => ({ id, turn, rows: id < 0 ? [] : outlook(turn, 3) }));
  const ready = turns.filter(t => t.rows).length;
  if (ready < TURNS) {
    $('#review').innerHTML = `<h3>ピックの振り返り</h3><p class="note">1手ずつ先読みと比べています（${ready} / ${TURNS}）</p>`;
    return;
  }
  for (const t of turns) {
    const own = t.rows.find(([id]) => id === t.id);
    t.loss = own ? own[2] : null;
    t.best = t.rows[0]?.[0];
  }
  const judged = turns.filter(t => t.loss !== null), close = judged.filter(t => t.loss < .1).length;
  const round = r => {
    const list = turns.slice(r * PACK, r * PACK + PACK);
    return `<div><h4>${r + 1}パック目 <span>差の合計 ${signed(-sum(list.map(t => t.loss ?? 0)))}</span></h4>${list.map(t => t.id < 0
      ? `<p class="turn"><span class="no">${t.turn % PACK + 1}</span><span class="note">取れるカードなし</span></p>`
      : `<details class="turn" data-turn="${t.turn}"><summary><span class="no">${t.turn % PACK + 1}</span><span class="strip" ${frame(cards[t.id])}><b>${esc(cards[t.id].name)}</b></span>
        <span class="loss ${t.loss >= .1 ? '' : 'close'}">${t.loss === null ? '—' : t.loss < .1 ? '同じ' : signed(-t.loss)}</span>
        ${t.id !== t.best && (t.loss === null || t.loss >= .1) ? `<span class="better" data-card="${t.best}">先読みは ${esc(cards[t.best].name)}</span>` : ''}${t.loss >= .1 ? `<i class="cost-bar" style="width:${Math.min(100, t.loss / 3 * 100)}%"></i>` : ''}</summary></details>`).join('')}</div>`;
  };
  $('#review').innerHTML = `
    <h3>ピックの振り返り</h3>
    <p>${judged.length}手のうち${close}手は、先読みと同じか、ほぼ同じ見込みのカードでした。数字は、そのカードを取ったときの見込みが、最もよい候補よりどれだけ低いか（ポイント）です。手番を押すと、パックのカードを比べられます。カード名は、マウスを重ねるか押すと、画像が出ます。</p>
    <div class="rounds">${[0, 1, 2].map(round).join('')}</div>`;
}

/** 手番のパックの、候補ごとの見込み */
function candidates(turn) {
  const rows = outlook(turn, 0);
  return `<ol>${rows.map(([id, win, behind]) => `<li class="${id === state.picks[turn] ? 'mine' : ''}" data-card="${id}"><span>${esc(cards[id].name)}</span><span>${win.toFixed(1)}%</span><span>${behind ? signed(-behind) : ''}</span></li>`).join('')}</ol>`;
}

function paintCompare() {
  const { ids, same, human, ai, best } = report;
  const all = { mine: ['あなた', ids], same: ['同じカードの最善', same.deck], ai: ['先読み', ai?.deck], human: ['17Lands の利用者', human?.deck], best: ['最高デッキ', best?.deck] };
  const chosen = all[tab][1], result = engine('score', chosen), points = new Map(result.points);
  const list = curve(chosen.map(id => ({ card: cards[id] })));
  $('#compare').innerHTML = `
    <h3>デッキを見比べる</h3>
    <div class="tabs" role="group" aria-label="デッキ">${Object.entries(all).map(([name, [label, deck]]) => `<button data-tab="${name}" aria-pressed="${name === tab}" ${deck ? '' : 'disabled'}>${label}</button>`).join('')}</div>
    <p>推定勝率 <b>${result.win.toFixed(1)}%</b>。右の数字は、そのカードを1枚入れることで変わる勝率（ポイント）です。</p>
    <div class="curve">${list.map(([name, group]) => {
    const kinds = [...new Set(group.map(x => x.card))];
    return `<div class="group ${group.length ? '' : 'none'}"><h4>${name} <span>${group.length}</span></h4>${kinds.map(card => {
      const n = group.filter(x => x.card === card).length;
      return `<div class="strip" ${frame(card)}><b>${n > 1 ? `${n} ` : ''}${esc(card.name)}</b><span class="cost">${symbols(card.cost)}${points.has(card.id) ? `<em>${signed(points.get(card.id))}</em>` : ''}</span></div>`;
    }).join('')}</div>`;
  }).join('')}</div>
    <p class="buttons"><button class="main" id="next">別の卓で始める</button><button id="retry">同じ卓を最初から</button></p>`;
}

/** MTG Arena に貼り付けられるデッキリストをコピーする */
async function copy() {
  const count = new Map();
  for (const id of report.ids) count.set(id, (count.get(id) ?? 0) + 1);
  const line = ([id, n]) => `${n} ${cards[id].name} (${cards[id].set.toUpperCase()}) ${cards[id].number}`;
  const text = ['デッキ', ...[...count].map(line)].join('\n');
  try {
    await navigator.clipboard.writeText(text);
    $('#copied').textContent = 'コピーしました。MTG Arena のデッキの読み込みに使えます。';
  } catch {
    $('#copied').innerHTML = `コピーできませんでした。下のリストを選んでコピーしてください。<textarea readonly rows="8">${esc(text)}</textarea>`;
  }
}

/* ---- 操作 ---- */

function start(table, keep) {
  $('#tables').open = false;
  begin(table, keep);
  advance();
  scrollTo(0, 0);
}

const settings = () => ({ hint: state.hint, look: state.look });
const another = () => start(Math.floor(Math.random() * tables), settings());

function click(event) {
  const { target } = event, button = target.closest('button');
  if (!target.closest('#tables')) $('#tables').open = false;
  // 手番を開くときは、候補を隠さないよう、カードを出さない
  if (state?.view === 'score') spotlight(target.closest('summary, .peek') ? null : target, event.clientX);
  if (!button || !state) return;
  const { dataset, id } = button;
  if (dataset.view) show(dataset.view);
  else if (dataset.go) show(dataset.go);
  else if (id === 'random' || id === 'next') another();
  else if (id === 'again' || id === 'retry') start(state.table, settings());
  else if (id === 'undo') undo();
  else if (id === 'take') take(shown[selected]);
  else if (button.closest('.pack')) {
    const i = +dataset.i;
    if (i === selected) take(shown[i]);
    else select(i);
  } else if (button.closest('#deck .curve')) {
    const i = +dataset.i;
    state.main = state.main.includes(i) ? state.main.filter(x => x !== i) : [...state.main, i].sort((a, b) => a - b);
    render();
  } else if (dataset.look) {
    state.look = { ...state.look, [state.view]: dataset.look };
    render();
  } else if (dataset.color) {
    toggleColor(dataset.color, button.getAttribute('aria-pressed') !== 'true');
    render();
  } else if (dataset.land) {
    const lands = [...deck().lands];
    lands[dataset.land] += +dataset.step;
    state.lands = lands;
    render();
  } else if (id === 'auto') {
    const ok = autoBuild();
    render();
    $('#message').textContent = ok ? '取ったカードで最も推定勝率の高い組み方にしました。' : '取ったカードでは、条件に合う1〜2色のデッキを自動で組めません。';
  } else if (id === 'clear') {
    state.main = [];
    render();
  } else if (id === 'submit') show('score');
  else if (id === 'apply') {
    autoBuild();
    show('score');
  } else if (id === 'copy') copy();
  else if (dataset.tab) {
    tab = dataset.tab;
    paintCompare();
  }
  refocus(button);
}

/** 描き直しで消えた部品と同じものに、フォーカスを戻す。なければパックの先頭のカード */
function refocus(old) {
  if (old.isConnected || document.activeElement !== document.body) return;
  const same = old.id ? `#${old.id}` : Object.entries(old.dataset).map(([k, v]) => `[data-${k}="${v}"]`).join('');
  ($(`section:not([hidden]) ${same}:not(:disabled)`) ?? $('section:not([hidden]) .pack button'))?.focus({ preventScroll: true });
}

function change({ target }) {
  if (target.id === 'hint') state.hint = target.checked;
  else if (target.id === 'landsAuto') state.lands = target.checked ? null : deck().lands;
  else return;
  render();
  refocus(target);
}

/** 採点の画面で、カードを大きく見せる。広い画面では、押したかマウスを重ねた位置 x と反対の側に出す。カードでないところなら閉じる */
function spotlight(target, x) {
  $('#score .peek').classList.toggle('left', x > innerWidth / 2);
  peek(cards[target?.closest('[data-card]')?.dataset.card]);
}

/** マウスを重ねたカードを、大きく見せる */
function hover({ target, pointerType, clientX }) {
  if (pointerType !== 'mouse' || !state || !wide() || target.closest('.peek')) return;
  const item = target.closest('[data-card]');
  if (state.view === 'score') spotlight(target, clientX);
  else if (item) peek(cards[item.dataset.card], item.matches('.pack [aria-pressed="true"]'));
  else if (state.view === 'draft') peek(shown[selected], true);
}

const wanted = () => {
  const n = /^#t(\d+)$/.exec(location.hash)?.[1];
  return n !== undefined && +n < tables ? +n : null;
};

async function read(url, progress) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}（${response.status}）`);
  const parts = [], reader = response.body.getReader();
  for (let size = 0, part; !(part = await reader.read()).done; progress(size)) {
    parts.push(part.value);
    size += part.value.length;
  }
  return new Blob(parts).arrayBuffer();
}

async function boot(hot) {
  try {
    const json = async url => JSON.parse(await new Response(await read(url, () => {})).text());
    const wasm = read('draft.wasm', size => { $('#bytes').textContent = `${(size / 1e6).toFixed(1)}MB`; });
    const all = await Promise.all([wasm.then(bytes => WebAssembly.compile(bytes)), json('cards.json'), json('decks.json')]);
    [, cards, decks] = all;
    engine = await connect(all[0]);
    worker = new Worker('worker.js', { type: 'module' });
    worker.onmessage = finished;
    worker.postMessage(all[0]);
    tables = engine('tables');
    basics = COLORS.map(([c]) => cards.findIndex(card => card.kind === 'basic' && card.colors === c));
  } catch (error) {
    console.error(error);
    $('#loading').textContent = `読み込めませんでした。通信を確かめて、ページを読み込み直してください（${error.message}）。`;
    return;
  }
  let saved = hot?.table >= 0 ? hot : null;
  try { saved ??= JSON.parse(localStorage.getItem(SAVE)); } catch { /* 保存がなければ新しく始める */ }
  const old = saved && restored(saved), number = wanted();
  $('#loading').hidden = true;
  $('header .wide').inert = false;
  $('#number').max = tables - 1;
  if (old && (number === null || number === old.table)) {
    begin(old.table, old);
    render();
  } else {
    start(number ?? Math.floor(Math.random() * tables), old ? { hint: old.hint, look: old.look } : {});
  }
  document.addEventListener('click', click);
  document.addEventListener('change', change);
  document.addEventListener('pointerover', hover);
  document.addEventListener('error', ({ target }) => { if (target.matches?.('.card img')) target.remove(); }, true);
  document.addEventListener('keydown', ({ key }) => { if (key === 'Escape') $('#tables').open = false; });
  $('#choose').addEventListener('submit', event => {
    event.preventDefault();
    start(+$('#number').value, settings());
    $('#number').value = '';
  });
  // 手番のパックは、開いたときに作る
  document.addEventListener('toggle', ({ target }) => {
    if (target.matches?.('details.turn') && target.open && !$('ol', target)) target.insertAdjacentHTML('beforeend', candidates(+target.dataset.turn));
  }, true);
  addEventListener('hashchange', () => {
    const next = wanted();
    if (next !== null && next !== state.table) start(next, settings());
  });
}

const hot = window.claude?.hot;
hot?.snapshot?.(() => state ?? {});
if (hot?.ready) hot.ready(boot);
else boot(hot?.data);
