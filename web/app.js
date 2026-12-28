// ドラフトのサイトの画面。すぐに終わる計算は engine.js を直接、時間のかかる計算は worker.js に頼む。
import { connect } from './engine.js';
import { TEXT } from './text.js';

const TURNS = 42, PACK = 14, DECK = 40;
const LANDS = [14, 19]; // 採点するデッキの土地の枚数。実際のデッキのほぼすべてが入り、外れると計算式が当てにならない
const COLORS = [...'WUBRG'];
const RARITIES = ['mythic', 'rare', 'uncommon', 'common'];
const SAVE = 'trk-draft';

const $ = (selector, root = document) => root.querySelector(selector);
const esc = text => String(text).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const signed = x => (x > -0.05 && x < 0.05 ? '±0.0' : `${x > 0 ? '+' : '−'}${Math.abs(x).toFixed(1)}`);
const sum = values => values.reduce((a, b) => a + b, 0);

let engine, worker, decks, tables, basics;
let data = []; // カードのデータ。名前、タイプ、文面、画像は、言語ごとに ja と en の中にある
let cards, t; // 今の言語でのカードと、画面の文字
let overall; // 全試合の平均勝率（%）
/** 卓、手番順のピック（取れるカードがない手番は -1）、画面。main はデッキに入れるピックの位置、lands は基本土地の枚数（自動なら null）、
    info はカードに値を重ねるか、pictures はデッキの画面のカードを画像にするか、lang は言語（ja か en） */
let state;
let aside = null; // シェアされた結果を見ている間だけ、自分のドラフト（なければ設定だけ）をここに置く
let humans; // 17Lands の利用者のピック42枚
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
    if (state.view === 'score') paintScore();
  }
  pump();
}

/** 手番 turn のパックの、候補ごとの見込み（よい順）。まだなら undefined */
const outlook = (turn, priority) => ask(priority, 'outlook', state.table, state.picks.slice(0, turn));

/** AI予想のデッキ。見込みが最もよいカードを、手番ごとに取り続ける。見込みを1手ずつ頼み、終わるまでは undefined */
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

const symbolName = a => ({ C: t.colorless, T: t.tap })[a] ?? t.colors[COLORS.indexOf(a)];

function symbol(text) {
  const [a, b] = text.slice(1, -1).split('/');
  if (b && b !== 'P') {
    return `<span class="pip" role="img" aria-label="${t.either(symbolName(a), symbolName(b))}" style="background:linear-gradient(135deg,var(--${a}) 50%,var(--${b}) 50%)"></span>`;
  }
  if (b) return `<span class="pip" style="background:var(--${a})">Φ</span>`;
  if (symbolName(a)) return `<svg class="pip" role="img" aria-label="${symbolName(a)}"><use href="#m-${a}"/></svg>`;
  return `<span class="pip">${esc(a)}</span>`;
}

const symbols = text => text.replace(/\{[^}]+\}/g, symbol);

/** カードの文面。short なら、括弧の中の注釈を省く */
const rules = (text, short) => (short ? text.replace(/[(（][^()（）]*[)）]/g, '') : text)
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

/** 1行の札の中身。end は、マナコストのあとに付けるもの */
const strip = (card, end = '') => `<b>${esc(card.name)}</b><span class="cost">${symbols(card.cost)}${end}</span>`;

/** カードの画像。文面の上に重ねるので、読めるまで、または読めないときは、文面が見える */
const image = card => `<img src="${esc(card.image)}" alt="">`;

/** 押せる札。i は押したときに使う位置、over は画像に重ねるもの */
const tile = (card, i, over = '') => `<button class="scan" data-i="${i}" ${frame(card)}><span class="card">${face(card, true)}${image(card)}${over}</span></button>`;
const tag = (card, i) => `<button class="strip" data-i="${i}" ${frame(card)}>${strip(card)}</button>`;

/** 手番 turn のパックのカードごとの、17Lands の利用者が取る割合（%）。オッズの比で分け、端数の大きいものから切り上げて、合計を100にする */
function shares(turn) {
  const pack = engine('pack', state.table, state.picks.slice(0, turn)), odds = pack.map(id => cards[id].odds[turn % PACK]);
  const total = sum(odds), exact = odds.map(x => 100 * x / total), whole = exact.map(Math.floor);
  const order = [...pack.keys()].sort((a, b) => exact[b] - whole[b] - (exact[a] - whole[a]));
  for (const i of order.slice(0, 100 - sum(whole))) whole[i]++;
  return new Map(pack.map((id, i) => [id, whole[i]]));
}
/** カードの値。share は shares の答え。値のないものは null。見出しと説明は text.js の figures */
const figures = (card, share) => ({ win: card.win, rate: share.get(card.id) });
/** 値の書き方。値がなければ「—」。ピック率のほかは平均との差なので、符号を付ける */
const written = (name, value) => (value === null ? '—' : name === 'rate' ? `${value}<small>%</small>` : signed(value));

const rank = card => [card.kind === 'basic', RARITIES.indexOf(card.rarity), card.colors.length !== 1,
  'WUBRG'.indexOf(card.colors[0]), card.kind === 'land', card.mv, card.id];
const byRank = (a, b) => {
  const [x, y] = [rank(a), rank(b)], k = x.findIndex((v, i) => v !== y[i]);
  return k < 0 ? 0 : x[k] - y[k];
};
const byCost = (a, b) => a.mv - b.mv || 'WUBRG'.indexOf(a.colors[0]) - 'WUBRG'.indexOf(b.colors[0]) || a.id - b.id;

/** マナ総量ごとの組。[マナ総量か 'lands', カード]。1は1以下、6は6以上 */
function curve(list) {
  const lands = list.filter(x => x.card.kind === 'land' || x.card.kind === 'basic');
  const spells = list.filter(x => !lands.includes(x)).sort((a, b) => byCost(a.card, b.card));
  return [...[1, 2, 3, 4, 5, 6].map(n => [n, spells.filter(x => Math.min(6, Math.max(1, x.card.mv)) === n)]), ['lands', lands]];
}

/** マナ総量ごとの列。list は { i, card, n }（n は枚数で、なければ1枚）、show は札の作り方。
    lands は基本土地の枚数で、あれば、増やしたり減らしたりする欄を土地の列に付ける */
function columns(list, show, look = '', lands = null) {
  return `<div class="curve ${look}">${curve(list).map(([key, group]) => {
    const own = key === 'lands' && lands, n = sum(group.map(x => x.n ?? 1)) + (own ? sum(lands) : 0);
    return `<div class="group ${group.length || own ? '' : 'none'}" style="--n:${group.length}"><h3>${key === 'lands' ? t.lands : t.mana(key)} <span>${n}</span></h3>${group.map(show).join('')}${own ? steppers(lands) : ''}</div>`;
  }).join('')}</div>`;
}

/** 基本土地の増減。「＋」に合わせて、「－」も全角にする */
const steppers = lands => `<div class="lands">${t.basics.map((land, k) => `<div class="stepper" style="--a:var(--${COLORS[k]})">
  <button data-land="${k}" data-step="-1" aria-label="${t.fewer(land)}" ${lands[k] ? '' : 'disabled'}>－</button><span>${land} <b>${lands[k]}</b></span><button data-land="${k}" data-step="1" aria-label="${t.more(land)}">＋</button></div>`).join('')}
  ${state.lands ? `<button id="landsAuto">${t.split}</button>` : ''}</div>`;

/* ---- 状態 ---- */

const taken = () => state.picks.map((id, i) => ({ i, card: cards[id] })).filter(x => x.card);
const pool = () => taken().filter(x => x.card.kind !== 'basic'); // 基本土地はいくらでも足せるので、候補にしない
const pack = () => engine('pack', state.table, state.picks).map(id => cards[id]).sort(byRank);

/** 自分のドラフト。設定は、いつも今のもの */
const ownDraft = () => (aside ? { ...aside, ...settings(state) } : state);

/** ドラフトが途中か。採点まで済めば、消えても困らない */
const unfinished = ({ picks = [], view } = ownDraft()) => picks.length > 0 && !(picks.length === TURNS && view === 'score');

function save() {
  try { localStorage.setItem(SAVE, JSON.stringify(ownDraft())); } catch { /* 保存できない環境でも、そのまま使える */ }
}

/** 卓を替えても残す設定。初めは、カードに情報を重ねる */
const settings = ({ info = true, pictures = false, lang } = {}) => ({ info: !!info, pictures: !!pictures, lang: lang === 'en' ? lang : 'ja' });

/** 卓を始める。draft は卓と設定で、途中からなら、ピックなども入る */
function begin(draft) {
  jobs.clear();
  selected = aside = null;
  state = { picks: [], view: 'draft', main: [], lands: null, ...draft };
  humans = engine('picks', state.table);
  for (const who of ['human', 'best']) ask(2, who, state.table);
  lookahead();
}

/** 保存した状態を読む。今のデータで続けられなければ null */
function restored(saved) {
  try {
    const { table, picks, view, main, lands } = saved;
    if (!(table < tables) || !Array.isArray(picks) || picks.length > TURNS) return null;
    if (picks.length) {
      const last = engine('pack', table, picks.slice(0, -1));
      if (last.length ? !last.includes(picks.at(-1)) : picks.at(-1) !== -1) return null;
    }
    const done = picks.length === TURNS;
    const ok = Array.isArray(main) && main.every(i => cards[picks[i]]) && (!lands || lands.length === 5);
    return { table, picks, view: done && ok && ['deck', 'score'].includes(view) ? view : 'draft', main: ok ? main : [], lands: ok ? lands : null };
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
    const count = list => COLORS.map(c => [c, sum(list.map(card => (needs(card).some(n => n === c) ? 1 : 0)))]);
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
  if ($('#tools').getBoundingClientRect().top < 0) $('#tools').scrollIntoView();
}

function undo() {
  while (state.picks.at(-1) === -1) state.picks.pop(); // カードがなかった手番
  state.picks.pop();
  selected = null;
  render();
  scrollTo(0, 0);
}

function show(view) {
  state.view = view;
  render();
  scrollTo(0, 0);
  $('section:not([hidden])').focus({ preventScroll: true });
}

/* ---- アドレス。#t123 は卓123、採点の画面では #t123-英数字 で、英数字にピックとデッキが入る ---- */

/** 最後の3文字ほどに入れる、確かめるための数。途切れや書き間違いのほか、データが変わって別のカードを指すときも、合わなくなる */
const CHECK = 36n ** 3n - 1n, check = (n, { table, picks }) => (n + BigInt(table + sum(picks))) % CHECK;

/** 採点したドラフトを英数字にする。[値, 値の種類の数] の並びを、1つの数にまとめる。ピックは、パックの何番目を取ったか */
function encode(draft) {
  const { table, picks, main } = draft;
  const packs = picks.map((id, turn) => engine('pack', table, picks.slice(0, turn)));
  const values = [
    ...packs.map((pack, turn) => [pack.indexOf(picks[turn]), pack.length]).filter(([, size]) => size),
    ...picks.map((id, i) => [+main.includes(i), 2]),
    ...deck(draft).lands.map(n => [n, LANDS[1] + 1]),
  ];
  const n = values.reduceRight((n, [value, size]) => n * BigInt(size) + BigInt(value), 0n);
  return (n * CHECK + check(n, draft)).toString(36);
}

/** 英数字を、採点したドラフトに戻す。正しくなければ null */
function decode(table, text) {
  let n = [...text].reduce((n, c) => n * 36n + BigInt(parseInt(c, 36)), 0n);
  const next = size => {
    const value = n % BigInt(size);
    n /= BigInt(size);
    return Number(value);
  };
  const told = BigInt(next(CHECK)), whole = n, picks = [];
  while (picks.length < TURNS) {
    const pack = engine('pack', table, picks);
    picks.push(pack.length ? pack[next(pack.length)] : -1);
  }
  const main = picks.flatMap((id, i) => (next(2) && id >= 0 ? [i] : []));
  const draft = { table, picks, main, lands: COLORS.map(() => next(LANDS[1] + 1)), view: 'score' };
  return !n && told === check(whole, draft) && scorable(deck(draft).ids) ? draft : null;
}

const address = () => `#t${state.table}${state.view === 'score' ? `-${encode(state)}` : ''}`;

/** アドレスの示す結果か卓を開く。own は自分のドラフトで、まだなければ設定だけ。
    自分の結果か同じ卓なら、その続きを開く。結果を読めないリンクでも、自分のドラフトは消さない */
function follow(own) {
  const [, n, text] = /^#t(\d+)(?:-([0-9a-z]+))?$/.exec(location.hash) ?? [], table = +n < tables ? +n : null;
  const result = table !== null && text ? decode(table, text) : null;
  const same = result && own.picks?.length === TURNS && encode(own) === text;
  if (result && !same) {
    begin({ ...result, ...settings(own) });
    aside = own;
    render();
  } else if (own.picks && (text || (table ?? own.table) === own.table)) {
    begin(same ? { ...own, view: 'score' } : own);
    render();
  } else {
    start(table ?? Math.floor(Math.random() * tables), own);
  }
}

/* ---- デッキ ---- */

/** 唱えるのに要る色の記号。混成は「WU」のように2色 */
const needs = card => (card.cost.match(/\{[^}]+\}/g) ?? []).map(s => s.replace(/[^WUBRG]/g, '')).filter(Boolean);
const castable = (card, colors) => needs(card).every(n => [...n].some(c => colors.includes(c)));

/** デッキのカードの色（多い順ではなく WUBRG の順） */
function deckColors() {
  const used = new Set(state.main.flatMap(i => needs(cards[state.picks[i]])).filter(n => n.length === 1));
  return COLORS.filter(c => used.has(c));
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

/** 組んだデッキ。list は基本土地以外のカード、lands は基本土地の枚数、ids は全部のカード */
function deck({ picks, main, lands } = state) {
  const list = main.map(i => ({ i, card: cards[picks[i]] })), own = list.map(x => x.card.id);
  if (!lands) {
    const { lands: special, spells } = shape(own);
    lands = spells ? engine('lands', Math.max(0, (spells > 23 ? 16 : 17) - special), own) : [0, 0, 0, 0, 0];
  }
  return { list, lands, ids: [...own, ...lands.flatMap((n, k) => Array(n).fill(basics[k]))] };
}

/** 採点できるデッキか */
const landsFit = n => n >= LANDS[0] && n <= LANDS[1];
const scorable = ids => ids.length === DECK && landsFit(shape(ids).lands);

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
    ['lands', lands, 16, 17], ['creatures', creatures, 11, 18], ['light', light, 6, 14],
    ['heavy', heavy, 1, 7], ['average', Math.round(average * 10) / 10, 2.5, 3.7],
  ];
  return checks.filter(([, n, low, high]) => n < low || n > high).map(([name, n]) => t.shape[name](n));
}

/* ---- 画面 ---- */

function render() {
  const done = state.picks.length, ready = done === TURNS && scorable(deck().ids);
  if (state.view === 'score' && !ready) state.view = 'deck';
  save();
  const hash = address();
  if (location.hash !== hash) location.replace(hash);
  $('#registry').textContent = `TRK-${String(state.table).padStart(4, '0')}`;
  $('#windows').innerHTML = Array.from({ length: TURNS }, (_, k) => `<i class="${k < done ? 'lit' : k === done ? 'now' : ''}"></i>`).join('');
  $('#windows').setAttribute('aria-label', t.progress(done, TURNS));
  for (const button of document.querySelectorAll('nav button')) {
    const view = button.dataset.view;
    button.disabled = aside ? view !== 'score' : view === 'deck' && done < TURNS || view === 'score' && !ready;
    button.setAttribute('aria-current', view === state.view ? 'step' : 'false');
  }
  $('#losing').hidden = !unfinished();
  for (const section of document.querySelectorAll('section')) {
    section.hidden = section.id !== state.view;
    section.replaceChildren();
  }
  peek();
  ({ draft: renderDraft, deck: renderDeck, score: renderScore })[state.view]();
}

/** ヘッダーの、画面ごとのボタン。右端は、もう一方の言語にするボタンで、どの言語の人にも分かるように、いつも「Language」と出す */
function tools(buttons) {
  $('#tools').innerHTML = `${buttons}<button id="lang" lang="en" title="${t.other}">Language</button>`;
}

function renderDraft() {
  const turn = state.picks.length, own = pool().map(x => x.card), on = turn < TURNS;
  shown = on ? pack() : [];
  const counts = COLORS.map(c => [c, own.filter(card => card.cost && card.colors.includes(c)).length]).filter(([, n]) => n);
  tools(`
    <button id="undo" ${turn ? '' : 'disabled'}>${t.undo}</button>
    ${on ? `<button class="toggle" id="info" title="${[t.tags.human, t.figures.win, t.figures.rate].map(about => about.join(': ')).join('\n')}" aria-pressed="${state.info}">${t.info}</button>` : ''}`);
  $('#draft').innerHTML = `
    ${on ? `<div class="pack ${turn >= PACK && turn < 2 * PACK ? 'back' : ''}">${shown.map((card, i) => tile(card, i, `<span class="take">${t.take}</span><span class="marks"></span>`)).join('')}</div>` : ''}
    ${turn ? `<div class="bar"><h2>${t.taken}</h2><p class="counts">${counts.map(([c, n]) => `<span>${symbol(`{${c}}`)}${n}</span>`).join('')}</p></div>
      ${columns(taken(), ({ card }) => `<div class="strip" ${frame(card)}>${strip(card)}</div>`)}` : ''}`;
  if (on) outlook(turn, 1); // 画面には出さないが、振り返りで使うので、取る間に進めておく
  paintMarks();
  if (turn + 1 < TURNS) preload();
}

/** 次の手番のパックの画像を、先に読んでおく。中身は、今どのカードを取っても変わらない */
function preload() {
  ahead = engine('pack', state.table, [...state.picks, shown[0].id])
    .map(id => Object.assign(new Image(), { fetchPriority: 'low', src: cards[id].image }));
}

/** パックの札に、選んでいる印と情報を付ける。値は、パックの中で最も高いものを目立たせる */
function paintMarks() {
  if (!shown.length) return;
  const turn = state.picks.length, share = shares(turn), values = shown.map(card => figures(card, share));
  const high = name => Math.max(...values.map(v => v[name] ?? -Infinity));
  for (const button of document.querySelectorAll('.pack button')) {
    const i = +button.dataset.i;
    button.setAttribute('aria-pressed', i === selected);
    $('.marks', button).innerHTML = state.info ? tags(shown[i].id === humans[turn] ? ['human'] : []) + Object.entries(values[i]).map(([name, value]) =>
      `<span class="${value === high(name) ? 'high' : ''}">${t.figures[name][0]}<b>${written(name, value)}</b></span>`).join('') : '';
  }
}

/** 今のパックの i 番目のカードを選ぶ。null なら、選ぶのをやめる。x は押した位置 */
function select(i, x) {
  selected = i;
  peek(shown[i], x);
  paintMarks();
  if (i !== null) $('.pack [aria-pressed=true]').scrollIntoView({ block: 'nearest' });
}

const wide = () => matchMedia('(min-width: 1000px)').matches; // カードを大きく見せても、残りが十分に見える幅

/** カードを大きく見せる。画像は、押したかマウスを重ねた位置 x と反対の側に出す。
    ドラフト中の狭い画面では、画像より読みやすい文面と、取るボタンを下に出す。card がなければ閉じる */
function peek(card, x = 0) {
  const box = $('#peek'), sheet = state.view === 'draft' && !wide(), key = card ? `${card.id} ${sheet}` : '';
  if (card) box.className = sheet ? 'sheet' : x > innerWidth / 2 ? 'left' : '';
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  box.innerHTML = card ? `<div class="card" ${frame(card)}>${face(card, false)}${sheet ? '' : image(card)}</div>${sheet ? `<button class="main" id="take">${t.take}</button>` : ''}` : '';
}

function renderDeck() {
  const now = deck(), form = shape(now.ids), colors = deckColors(), { pictures } = state, fit = landsFit(form.lands);
  const rest = pool().filter(x => !state.main.includes(x.i)), piece = ({ i, card }) => (pictures ? tile : tag)(card, i);
  tools(`
    <div class="colors" role="group" aria-label="${t.byColor}">${COLORS.map((c, k) =>
    `<button data-color="${c}" aria-label="${t.colors[k]}" aria-pressed="${colors.includes(c)}">${symbol(`{${c}}`)}</button>`).join('')}</div>
    <button id="auto">${t.auto}</button>
    <button class="toggle" id="pictures" aria-pressed="${pictures}">${t.pictures}</button>`);
  $('#deck').innerHTML = `
    <p id="message" role="status"></p>
    ${columns(now.list, piece, pictures ? 'image' : '', now.lands)}
    ${rest.length ? `<h2>${t.sideboard}</h2>${columns(rest, piece, pictures ? 'image' : 'rest')}` : ''}
    <div class="tally">
      <p class="total ${now.ids.length === DECK ? '' : 'off'}"><b class="numerals">${now.ids.length}</b> / ${DECK}</p>
      <p class="facts"><span class="${fit ? '' : 'off'}">${t.lands} ${form.lands}${fit ? '' : t.needed(...LANDS)}</span><span>${t.creatures} ${form.creatures}</span><span>${t.average(form.average.toFixed(1))}</span></p>
      <button class="main" id="submit" ${scorable(now.ids) ? '' : 'disabled'}>${t.submit}</button>
    </div>`;
}

/* ---- 採点 ---- */

/** 実際のデッキのうち、推定勝率が win より低いものの割合 */
function below(win) {
  const at = (win - decks.from) / decks.step;
  return sum(decks.counts.map((n, k) => n * Math.min(1, Math.max(0, at - k)))) / sum(decks.counts);
}

/** 採点の結果。デッキと推定勝率の組で、mine は組んだデッキ、same は同じカードの最善、ai、human、best は時間のかかる計算の答え。
    open は、中身を開いているデッキの名前 */
let report;

function renderScore() {
  const { ids } = deck();
  report = { mine: { deck: ids, win: engine('score', ids).win }, same: engine('deck', pool().map(x => x.card.id)), open: new Set() };
  for (let turn = 0; turn < TURNS; turn++) if (state.picks[turn] >= 0) outlook(turn, 3);
  // シェアされた結果では、自分のドラフトが途中か同じ卓なら、そこに戻る。ほかは、同じ卓を始める
  const next = !aside ? 'random' : unfinished() || aside.table === state.table ? 'back' : 'here';
  const text = encodeURIComponent(t.message(t.title, $('#registry').textContent, report.mine.win.toFixed(1))), url = encodeURIComponent(link());
  tools(`
    <button ${aside ? 'class="main"' : ''} id="next" data-next="${next}">${t[next]}</button>
    <details id="share">
      <summary><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M15 4 5 10l10 6" fill="none"/><circle cx="15" cy="4" r="2"/><circle cx="5" cy="10" r="2"/><circle cx="15" cy="16" r="2"/></svg>${t.share}</summary>
      <div>${Object.entries(SNS).map(([name, post]) => `<a href="${esc(post(text, url))}" target="_blank">${t.post(name)}</a>`).join('')}<button id="link">${t.link}</button></div>
    </details>
    <span id="shared" role="status"></span>`);
  $('#score').innerHTML = '<div id="result"></div><div id="review"></div>';
  paintScore();
}

/** 時間のかかる計算の答えが届くたびに、関わるところを描き直す */
function paintScore() {
  const others = { human: ask(1, 'human', state.table), best: ask(1, 'best', state.table), ai: lookahead() };
  const known = Object.values(others).filter(Boolean).length;
  if (known !== report.known) {
    const focus = document.activeElement;
    Object.assign(report, others, { known });
    paintResult();
    refocus(focus);
  }
  if (!$('#review .rounds')) paintReview();
}

function paintResult() {
  const { mine, same, human, ai, best, open } = report, odd = unusual(mine.deck);
  const rows = Object.entries({ best, ai, same, mine, human }).sort(([, a], [, b]) => (b?.win ?? 0) - (a?.win ?? 0));
  const wins = rows.map(([, answer]) => answer?.win).filter(Boolean);
  const low = Math.min(44, Math.floor(Math.min(...wins)) - 1), high = Math.max(72, Math.ceil(Math.max(...wins)) + 1);
  const x = win => (win - low) / (high - low) * 100, you = x(mine.win);
  const peak = Math.max(...decks.counts);
  const hill = decks.counts.map((n, k) => [x(decks.from + (k + .5) * decks.step), 100 - n / peak * 92]).filter(([at]) => at >= 0 && at <= 100);
  const area = `<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d="M${hill[0][0]} 100L${hill.map(p => p.map(v => v.toFixed(2)).join(' ')).join('L')}L${hill.at(-1)[0]} 100z"/></svg>`;
  const row = ([name, answer]) => {
    const { win } = answer ?? {}, at = win ? x(win) : you;
    const inside = `<b>${t.rows[aside && name === 'mine' ? 'theirs' : name]}</b><span class="lane">${win ? `<i class="gap" style="left:${Math.min(at, you)}%;width:${Math.abs(at - you)}%"></i><i class="dot" style="left:${at}%"></i>` : ''}</span>
        <span class="value">${win ? `<b>${win.toFixed(1)}%</b>${name === 'mine' ? '' : ` ${signed(win - mine.win)}`}` : answer ? t.none : t.working}</span>`;
    return win ? `<details class="${name}" ${open.has(name) ? 'open' : ''}><summary class="row" data-deck="${name}">${inside}</summary>${open.has(name) ? contents(name) : ''}</details>` : `<p class="row">${inside}</p>`;
  };
  $('#result').innerHTML = `
    <h2 class="verdict">${t.estimate} <b class="numerals">${mine.win.toFixed(1)}<small>%</small></b></h2>
    ${odd.length ? `<p class="odd">${t.odd}: ${odd.join(t.comma)}</p>` : ''}
    <div class="scale" style="--you:${you}%">
      <p class="row spread"><b>${t.spread}</b><span class="lane">${area}<span class="beaten">${area}</span></span><span class="value">${t.top} <b>${Math.max(1, Math.round((1 - below(mine.win)) * 100))}%</b></span></p>
      ${rows.map(row).join('')}
      <p class="row axis"><span class="lane">${[50, 60, 70].map(v => `<span style="left:${x(v)}%">${v}%</span>`).join('')}</span></p>
    </div>`;
}

/** 開いたデッキの中身: カードと1枚ごとの点数、推定勝率の内訳。同じカードの最善は、組んだデッキとの違いも */
function contents(name) {
  const { mine, same } = report, ids = report[name].deck, { points, parts } = engine('score', ids), worth = new Map(points);
  const list = [...new Set(ids)].map(id => ({ card: cards[id], n: ids.filter(x => x === id).length }));
  const diff = (a, b) => { const rest = [...b]; return a.filter(id => { const at = rest.indexOf(id); if (at >= 0) rest.splice(at, 1); return at < 0; }); };
  const swap = (title, items) => `<div><h3>${title}</h3>${items.map(id => cards[id]).sort(byCost).map(card => `<div class="strip" ${frame(card)}>${strip(card)}</div>`).join('') || '—'}</div>`;
  const widest = Math.max(1, ...parts.map(p => Math.abs(p.points)));
  return `<div class="contents">
    ${name === 'same' && same.win - mine.win >= .05 ? `<div class="swap">${swap(t.add, diff(ids, mine.deck))}${swap(t.cut, diff(mine.deck, ids))}</div>${aside ? '' : `<button class="main" id="apply">${t.apply}</button>`}` : ''}
    ${columns(list, ({ card, n }) => `<div class="strip" ${frame(card)}>${strip(card, `${worth.has(card.id) ? `<em>${signed(worth.get(card.id))}</em>` : ''}${n > 1 ? `<em>×${n}</em>` : ''}`)}</div>`)}
    <div class="parts"><p><b>${t.mean}</b><i></i><span>${overall.toFixed(1)}%</span></p>${parts.map(p =>
    `<p><b>${esc(t.parts[p.name] ?? p.name)}</b><i class="${p.points < 0 ? 'minus' : ''}" style="--size:${Math.abs(p.points) / widest * 50}%"></i><span>${signed(p.points)}</span></p>`).join('')}</div>
    ${name === 'mine' ? `<div><button id="copy">${t.copy}</button> <span id="copied" role="status"></span></div>` : ''}</div>`;
}

function paintReview() {
  const turns = state.picks.map((id, turn) => ({ id, turn, rows: id < 0 ? [] : outlook(turn, 3) }));
  const ready = turns.filter(x => x.rows).length, title = `<h2>${t.review}</h2>`;
  if (ready < TURNS || !report.best) {
    $('#review').innerHTML = `${title}<p>${t.working} ${ready} / ${TURNS}</p>`;
    return;
  }
  for (const x of turns) {
    x.loss = x.rows.find(([id]) => id === x.id)?.[2] ?? null; // 見込みを比べないカード（基本土地など）なら null
    const best = report.best.picks[x.turn];
    // AI予想の最も高いカードとほとんど差がなければ、取ったカードに印を付ける。理論最善デッキのカードは、前に取っていて、パックにないことがある
    x.marks = { ai: x.loss !== null && x.loss < .1 ? x.id : x.rows[0]?.[0], best: x.rows.some(([id]) => id === best) ? best : null };
  }
  const no = x => `<span class="no">${x.turn % PACK + 1}</span>`, marked = (x, id) => tags(Object.keys(x.marks).filter(name => x.marks[name] === id));
  const round = r => {
    const list = turns.slice(r * PACK, r * PACK + PACK);
    return `<div><h3>${t.round(r + 1)} <span>${signed(-sum(list.map(x => x.loss ?? 0)))}</span></h3>${list.map(x => (x.id < 0 ? `<p class="turn">${no(x)}—</p>`
      : `<details class="turn" data-turn="${x.turn}"><summary>${no(x)}<span class="strip" ${frame(cards[x.id])}><b>${esc(cards[x.id].name)}</b><span>${marked(x, x.id)}</span></span>
        <span class="loss ${x.loss >= .1 ? '' : 'close'}">${x.loss === null ? '—' : x.loss < .1 ? '±0.0' : signed(-x.loss)}</span>
        ${x.loss >= .1 ? `<i class="cost-bar" style="width:${Math.min(100, x.loss / 3 * 100)}%"></i>` : ''}${[...new Set(Object.values(x.marks))].filter(id => cards[id] && id !== x.id).map(id =>
        `<span class="better" data-card="${id}">${marked(x, id)} ${esc(cards[id].name)}</span>`).join('')}</summary></details>`)).join('')}</div>`;
  };
  $('#review').innerHTML = `${title}<div class="rounds">${[0, 1, 2].map(round).join('')}</div>`;
}

/** カードに付ける印。names は印の名前の一覧で、文字と説明は text.js の tags */
const tags = names => names.map(name => `<em class="${name}" title="${t.tags[name][1]}">${t.tags[name][0]}</em>`).join(' ');

/** 手番のパックの、カードごとの情報。見込みのよい順で、見込みを比べないカード（基本土地）は最後 */
function candidates(turn) {
  const wins = new Map(outlook(turn, 0)), share = shares(turn), picks = { human: humans, best: report.best.picks };
  return `<table><tr><th></th>${Object.values(t.figures).map(([label, about]) => `<th title="${about}">${label}</th>`).join('')}</tr>${[...new Set([...wins.keys(), ...share.keys()])].map(id => {
    const values = { ai: wins.has(id) ? wins.get(id) - overall : null, ...figures(cards[id], share) };
    return `<tr class="${id === state.picks[turn] ? 'mine' : ''}" data-card="${id}"><td>${esc(cards[id].name)} ${tags(Object.keys(picks).filter(name => picks[name]?.[turn] === id))}</td>${Object.keys(t.figures).map(name => `<td>${written(name, values[name])}</td>`).join('')}</tr>`;
  }).join('')}</table>`;
}

/** text をコピーして、place に3秒だけ done と出す。できなければ、手でコピーできるように text を出す */
async function copy(text, place, done) {
  try {
    await navigator.clipboard.writeText(text);
    place.textContent = done;
    setTimeout(() => place.replaceChildren(), 3000);
  } catch {
    place.innerHTML = `${t.uncopied}<textarea readonly rows="${Math.min(8, text.split('\n').length + 1)}">${esc(text)}</textarea>`;
  }
}

/** MTG Arena に貼り付けられるデッキリスト */
function listed(ids) {
  const count = new Map();
  for (const id of ids) count.set(id, (count.get(id) ?? 0) + 1);
  return [t.list, ...[...count].map(([id, n]) => `${n} ${cards[id].name} (${cards[id].set.toUpperCase()}) ${cards[id].number}`)].join('\n');
}

/** 今の結果を開くリンク。ページに canonical があれば、そのアドレスを使う（組み立てるときの --address） */
const link = () => new URL(address(), $('link[rel=canonical]')?.href ?? location.href).href;

/** SNS の投稿の画面を開くアドレス。text は文、url は結果のリンクで、どちらも符号化したもの。リンクの欄がないところは、文に続けて入れる */
const SNS = {
  X: (text, url) => `https://x.com/intent/tweet?text=${text}&url=${url}`,
  LINE: (text, url) => `https://social-plugins.line.me/lineit/share?text=${text}&url=${url}`,
  Threads: (text, url) => `https://www.threads.com/intent/post?text=${text}%0A${url}`,
  Bluesky: (text, url) => `https://bsky.app/intent/compose?text=${text}%0A${url}`,
  Reddit: (text, url) => `https://www.reddit.com/submit?title=${text}&url=${url}`,
};

/* ---- 言語 ---- */

/** 言語を決め、いつも出ている文字を替える。残りの文字は、描き直したときに替わる */
function speak(lang) {
  t = TEXT[lang];
  cards = data.map(card => ({ ...card, ...card[lang] }));
  document.documentElement.lang = lang;
  document.title = `${t.title} | TRK`;
  $('#cover [lang]').title = t.other;
  $('#latin').media = lang === 'en' ? 'all' : 'not all';
  for (const node of document.querySelectorAll('[data-text]')) node.textContent = t[node.dataset.text];
  for (const node of document.querySelectorAll('[data-label]')) node.setAttribute('aria-label', t[node.dataset.label]);
  $('#tables summary').title = t.change;
  $('#number').placeholder = t.number;
}

/** 言語を替える。採点の画面で開いているところは、開いたままにする */
function translate(lang) {
  const open = [...document.querySelectorAll('section details[open] > summary')]
    .map(({ dataset, parentElement }) => (dataset.deck ? `[data-deck="${dataset.deck}"]` : `[data-turn="${parentElement.dataset.turn}"] summary`));
  state.lang = lang;
  speak(lang);
  render();
  for (const summary of open) $(summary).click();
}

/* ---- 操作 ---- */

/** ヘッダーのメニューを閉じる。target がメニューの中なら、シェアする先を選んだときだけ閉じる */
function shut(target) {
  for (const menu of document.querySelectorAll('header details[open]')) {
    if (menu.contains(target) && !target.closest('#share a, #share button')) continue;
    if (menu.contains(document.activeElement)) $('summary', menu).focus();
    menu.open = false;
  }
}

function start(table, keep) {
  shut();
  begin({ table, ...settings(keep) });
  advance();
  scrollTo(0, 0);
}

function click({ target, clientX }) {
  const button = target.closest('button'), summary = target.closest('summary');
  shut(target);
  if (!state) return;
  if (state.view === 'score') peek(target.closest('summary, #peek') ? null : cards[target.closest('[data-card]')?.dataset.card], clientX);
  else if (selected !== null && !target.closest('.pack, #peek, #info')) select(null);
  if (summary) unfold(summary);
  if (!button) return;
  const { dataset, id } = button;
  if (dataset.view) show(dataset.view);
  else if (dataset.next === 'back') {
    begin(ownDraft());
    show(state.view);
  } else if (id === 'again' || dataset.next === 'here') start(state.table, state);
  else if (id === 'random' || id === 'next') start(Math.floor(Math.random() * tables), state);
  else if (id === 'undo') undo();
  else if (id === 'take') take(shown[selected]);
  else if (id === 'info') {
    state.info = !state.info;
    button.setAttribute('aria-pressed', state.info);
    save();
    paintMarks();
  } else if (button.closest('.pack')) {
    const i = +dataset.i;
    if (i === selected) take(shown[i]);
    else select(i, clientX);
  } else if (button.closest('#deck .curve') && dataset.i) {
    const i = +dataset.i;
    state.main = state.main.includes(i) ? state.main.filter(x => x !== i) : [...state.main, i].sort((a, b) => a - b);
    render();
  } else if (dataset.color) {
    toggleColor(dataset.color, button.getAttribute('aria-pressed') !== 'true');
    render();
  } else if (dataset.land) {
    const lands = [...deck().lands];
    lands[dataset.land] += +dataset.step;
    state.lands = lands;
    render();
  } else if (id === 'landsAuto') {
    state.lands = null;
    render();
  } else if (id === 'pictures') {
    state.pictures = !state.pictures;
    render();
  } else if (id === 'auto') {
    const ok = autoBuild();
    render();
    if (!ok) $('#message').textContent = t.stuck;
  } else if (id === 'submit') show('score');
  else if (id === 'apply') {
    autoBuild();
    show('score');
  } else if (id === 'copy') copy(listed(report.mine.deck), $('#copied'), t.copied);
  else if (id === 'link') copy(link(), $('#shared'), t.linked);
  else if (id === 'lang') translate(state.lang === 'ja' ? 'en' : 'ja');
  refocus(button);
}

/** 描き直しで消えた部品と同じものに、フォーカスを戻す。なければパックの先頭のカードか、画面そのもの */
function refocus(old) {
  if (old.isConnected || document.activeElement !== document.body) return;
  const same = old.id ? `#${old.id}` : Object.entries(old.dataset).map(([k, v]) => `[data-${k}="${v}"]`).join('');
  const now = 'section:not([hidden])';
  ($(`:is(#tools, ${now}) ${same}:not(:disabled)`) ?? $(`${now} .pack button`) ?? $(now)).focus({ preventScroll: true });
}

/** マウスを重ねたカードを、大きく見せる。カードの間のすき間では、そのままにする */
function hover({ target, pointerType, clientX }) {
  if (pointerType !== 'mouse' || !state || !wide() || target.closest('#peek') || target.matches('.pack, .group')) return;
  peek(cards[target.closest('[data-card]')?.dataset.card], clientX);
}

/** 採点の画面で、押した見出しの中身を作る。開け閉めは、このあとブラウザがする */
function unfold({ dataset: { deck: name }, parentElement: box }) {
  if (box.matches('.turn') && !$('table', box)) box.insertAdjacentHTML('beforeend', candidates(+box.dataset.turn));
  if (!name) return;
  report.open[box.open ? 'delete' : 'add'](name);
  if (!$('.contents', box)) box.insertAdjacentHTML('beforeend', contents(name));
}

async function read(url, progress) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url} ${response.status}`);
  const parts = [], reader = response.body.getReader();
  for (let size = 0, part; !(part = await reader.read()).done; progress(size)) {
    parts.push(part.value);
    size += part.value.length;
  }
  return new Blob(parts).arrayBuffer();
}

/** 表紙。始めるボタンが押されるまで待ち、保存したドラフトの続きを開くなら true、新しく始めるなら false を返す。
    読み込みはその間も進み、押したときに終わっていなければ、続きはドラフトの画面で待つ。言語のボタンは、設定 kept を替える */
function cover(saved, kept) {
  const root = document.documentElement, enter = $('#enter'), going = unfinished(saved ?? {});
  enter.dataset.text = going ? 'resume' : 'enter';
  $('#last').hidden = going || !saved?.picks?.length;
  $('#cover [lang]').onclick = () => {
    kept.lang = kept.lang === 'ja' ? 'en' : 'ja';
    speak(kept.lang);
  };
  return new Promise(leave => {
    const open = resume => {
      if (root.className === 'cover') {
        root.className = 'opened';
        scrollTo(0, 0);
        $('main').focus({ preventScroll: true });
      }
      leave(resume);
    };
    enter.onclick = () => open(going);
    $('#last').onclick = () => open(true);
    if (root.className === 'cover') addEventListener('hashchange', () => open(true), { once: true });
    else leave(true);
  });
}

async function boot() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(SAVE)); } catch { /* 保存がなければ新しく始める */ }
  // 初めて開いたら、日本語を使うブラウザなら日本語、ほかは英語
  const kept = settings(saved ?? { lang: navigator.languages.some(l => /^ja\b/.test(l)) ? 'ja' : 'en' });
  const opened = cover(saved, kept);
  speak(kept.lang);
  try {
    const json = async url => JSON.parse(await new Response(await read(url, () => {})).text());
    const wasm = read('draft.wasm', size => { $('#bytes').textContent = `${(size / 1e6).toFixed(1)}MB`; });
    const all = await Promise.all([wasm.then(bytes => WebAssembly.compile(bytes)), json('cards.json'), json('decks.json')]);
    [, data, decks] = all;
    speak(kept.lang);
    engine = await connect(all[0]);
    worker = new Worker('worker.js', { type: 'module' });
    worker.onmessage = finished;
    worker.postMessage(all[0]);
    tables = engine('tables');
    overall = engine('average');
    basics = COLORS.map(c => cards.findIndex(card => card.kind === 'basic' && card.colors === c));
  } catch (error) {
    console.error(error);
    $('#loading').textContent = t.failed(error.message);
    return;
  }
  $('#loading').hidden = true;
  $('header .wide').inert = false;
  $('#number').max = tables - 1;
  follow({ ...(await opened && restored(saved)), ...kept });
  document.addEventListener('click', click);
  document.addEventListener('pointerover', hover);
  document.addEventListener('error', ({ target }) => { if (target.matches?.('.card img')) target.remove(); }, true);
  document.addEventListener('keydown', ({ key }) => {
    if (key !== 'Escape') return;
    shut();
    if (selected !== null) select(null);
    else peek();
  });
  $('#choose').addEventListener('submit', event => {
    event.preventDefault();
    start(+$('#number').value, state);
    $('#number').value = '';
  });
  addEventListener('hashchange', () => {
    if (location.hash === address()) return;
    follow(ownDraft());
    scrollTo(0, 0);
  });
}

boot();
