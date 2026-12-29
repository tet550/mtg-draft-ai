// サイトの画面。すぐに終わる計算は engine.js を直接、時間のかかる計算は worker.js に頼む。
import { connect } from './engine.js';
import { TEXT } from './text.js';

const TURNS = 42, PACK = 14, DECK = 40;
const LANDS = [14, 19]; // 採点するデッキの土地の枚数。実際のデッキのほぼすべてが入り、外れると計算式が当てにならない
const COLORS = [...'WUBRG'];
const RARITIES = ['mythic', 'rare', 'uncommon', 'common'];
const LETTERS = { draft: 't', sealed: 's' }; // 遊び方と、アドレスの頭の文字
const ARENA = location.hash === '#arena'; // MTG Arena のドラフトに合わせて進む。scripts/arena_sync.py が、このアドレスで開く
const SAVE = ARENA ? 'trk-arena' : 'trk-draft';

const $ = (selector, root = document) => root.querySelector(selector);
const esc = text => String(text).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const signed = x => (x > -0.05 && x < 0.05 ? '±0.0' : `${x > 0 ? '+' : '−'}${Math.abs(x).toFixed(1)}`);
const sum = values => values.reduce((a, b) => a + b, 0);

let engine, worker, decks, basics;
let tables; // 遊び方ごとの、卓かプールの数
let data = []; // カードのデータ。名前、タイプ、文面、画像は、言語ごとに ja と en の中にある
let cards, t; // 今の言語でのカードと、画面の文字
let overall; // 全試合の平均勝率（%）
/** 設定。info はカードに値を重ねるか、pictures はデッキの画面のカードを画像にするか、lang は言語（ja か en） */
let settings;
/** 今見ているもの。mode は遊び方（draft か sealed）、table は卓かプールの番号、view は画面。picks は手番順のピック（取れるカードが
    ない手番は -1）で、シールドでは、初めからプールの全部のカード。main はデッキに入れるカードの picks での位置、
    lands は基本土地の枚数（自動なら null）。MTG Arena との同期では、番号の代わりに、ドラフトの名前 name、手番ごとのパック packs、
    パックを出せない理由 problem が入る */
let state;
const own = {}; // 自分の遊び。遊び方ごとに1つ。シェアされた結果を見ている間だけ、state はこのどれでもない
let humans; // 17Lands の利用者のピック42枚
let shown = []; // 今のパックのカード（画面の並び）
let selected = null; // 選んでいるカードの位置。ドラフトでは shown、デッキの画面では picks の中の位置
let ahead = []; // 先に読んでいる画像。参照がなくなると捨てられるので、表示するまで持っておく
let small = null; // いつも手前に出る小窓。MTG Arena との同期で使う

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
    if (state.mode === 'draft') lookahead();
    if (state.view === 'score') paintScore();
    else if (ARENA && state.view === 'draft') {
      paintMarks();
      paintSmall();
    }
  }
  pump();
}

/** 計算に渡す、卓かプール。番号のない MTG Arena のドラフトでは、手番 turn までに取ったカードと見たパックを、そのまま渡す */
const place = (turn = TURNS) => (ARENA
  ? [-1, turn, ...state.picks.slice(0, turn), ...state.packs.slice(0, turn + 1).flatMap(pack => [pack.length, ...pack])]
  : state.table);

/** 手番 turn のパックの、候補ごとの見込み（よい順）。まだなら undefined */
const outlook = (turn, priority) => ask(priority, 'outlook', place(turn), state.picks.slice(0, turn));

/** 17Lands の利用者のデッキ（who が human）か、理論最善デッキ（best） */
const rival = (who, priority) => ask(priority, state.mode === 'draft' ? who : `pool-${who}`, place());

/** AI予想のデッキ。見込みが最もよいカードを、手番ごとに取り続ける。見込みを1手ずつ頼み、終わるまでは undefined */
function lookahead() {
  const picks = [];
  while (picks.length < TURNS) {
    if (ARENA && !state.packs[picks.length]?.length) return undefined; // まだ届いていないか、記録がない
    const rows = ask(2, 'outlook', place(picks.length), picks);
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
const tag = (card, i, over = '') => `<button class="strip" data-i="${i}" ${frame(card)}>${strip(card)}${over}</button>`;

/** 手番 turn のパックのカードごとの、17Lands の利用者が取る割合（%）。オッズの比で分け、端数の大きいものから切り上げて、合計を100にする */
function shares(turn) {
  const pack = offer(turn), odds = pack.map(id => cards[id].odds[turn % PACK]);
  const total = sum(odds), exact = odds.map(x => 100 * x / total), whole = exact.map(Math.floor);
  const order = [...pack.keys()].sort((a, b) => exact[b] - whole[b] - (exact[a] - whole[a]));
  for (const i of order.slice(0, 100 - sum(whole))) whole[i]++;
  return new Map(pack.map((id, i) => [id, whole[i]]));
}
/** カードの値。share は shares の答えで、ドラフトのときだけ渡す。値のないものは null。見出しと説明は text.js の figures */
const figures = (card, share) => (share ? { win: card.win, rate: share.get(card.id) } : card.sealed ?? { win: null, rate: null });
/** 値の書き方。値がなければ「—」、計算中なら「…」。率のほかは平均との差なので、符号を付ける */
const written = (name, value) => (value === undefined ? '…' : value === null ? '—' : name === 'rate' ? `${value}<small>%</small>` : signed(value));

/** カードに重ねる値。high は、値の名前と値から、目立たせるかを答える */
const marks = (values, high = () => false) => Object.entries(values).map(([name, value]) =>
  `<span class="${high(name, value) ? 'high' : ''}">${t.figures[name][0]}<b>${written(name, value)}</b></span>`).join('');

const rank = card => [card.kind === 'basic', RARITIES.indexOf(card.rarity), card.colors.length !== 1,
  'WUBRG'.indexOf(card.colors[0]), card.kind === 'land', card.mv, card.id];
const byRank = (a, b) => {
  const [x, y] = [rank(a), rank(b)], k = x.findIndex((v, i) => v !== y[i]);
  return k < 0 ? 0 : x[k] - y[k];
};
const byCost = (a, b) => a.mv - b.mv || 'WUBRG'.indexOf(a.colors[0]) - 'WUBRG'.indexOf(b.colors[0]) || a.id - b.id;

/** マナ総量ごとの組。[見出し, カード]。1は1以下、6は6以上で、最後は土地 */
function curve(list) {
  const lands = list.filter(x => x.card.kind === 'land' || x.card.kind === 'basic');
  const spells = list.filter(x => !lands.includes(x)).sort((a, b) => byCost(a.card, b.card));
  return [...[1, 2, 3, 4, 5, 6].map(n => [t.mana(n), spells.filter(x => Math.min(6, Math.max(1, x.card.mv)) === n)]), [t.lands, lands]];
}

/** 色ごとの組。[見出し, カード]。5色のあとに、多色、無色、土地 */
function palette(list) {
  const place = ({ kind, colors }) => (kind === 'land' ? 7 : colors.length > 1 ? 5 : colors ? COLORS.indexOf(colors) : 6);
  const sorted = [...list].sort((a, b) => byCost(a.card, b.card));
  return [...t.colors, t.multicolor, t.colorless, t.lands].map((title, k) => [title, sorted.filter(x => place(x.card) === k)]);
}

/** 組ごとの列。groups は curve か palette の答えで、中のカードは { i, card, n }（n は枚数で、なければ1枚）、show は札の作り方。
    lands は基本土地の枚数で、あれば、増やしたり減らしたりする欄を最後の列に付ける */
function columns(groups, show, look = '', lands = null) {
  return `<div class="curve ${look}" style="--columns:${groups.length}">${groups.map(([title, group], k) => {
    const basic = k === groups.length - 1 && lands, n = sum(group.map(x => x.n ?? 1)) + (basic ? sum(lands) : 0);
    return `<div class="group ${group.length || basic ? '' : 'none'}" style="--n:${group.length}"><h3>${title} <span>${n}</span></h3>${group.map(show).join('')}${basic ? steppers(lands) : ''}</div>`;
  }).join('')}</div>`;
}

/** 基本土地の増減。「＋」に合わせて、「－」も全角にする */
const steppers = lands => `<div class="lands">${t.basics.map((land, k) => `<div class="stepper" style="--a:var(--${COLORS[k]})">
  <button data-land="${k}" data-step="-1" aria-label="${t.fewer(land)}" ${lands[k] ? '' : 'disabled'}>－</button><span>${land} <b>${lands[k]}</b></span><button data-land="${k}" data-step="1" aria-label="${t.more(land)}">＋</button></div>`).join('')}
  ${state.lands ? `<button id="landsAuto">${t.split}</button>` : ''}</div>`;

/* ---- 状態 ---- */

/** 取ったカード。シールドでは、プールのカード */
const taken = () => state.picks.map((id, i) => ({ i, card: cards[id] })).filter(x => x.card);
const pool = () => taken().filter(x => x.card.kind !== 'basic'); // 基本土地はいくらでも足せるので、候補にしない
/** 手番 turn のパックのカードID。同期では、まだ届いていなければ空 */
const offer = turn => (ARENA ? state.packs[turn] ?? [] : engine('pack', state.table, state.picks.slice(0, turn)));
const pack = () => offer(state.picks.length).map(id => cards[id]).sort(byRank);

/** シェアされた結果を見ているか */
const shared = () => state !== own[state.mode];

/** 途中か。採点まで済めば、消えても困らない。保存したままの、まだ確かめていないものも渡せる */
const unfinished = run => run?.view !== 'score' && (run?.mode === 'sealed' ? run.main : run?.picks)?.length > 0;

/** 保存する。ドラフトは、シールドのなかったころと同じ場所に置く。last は、最後に開いた遊び方 */
function save() {
  const all = { ...own.draft, ...settings, sealed: own.sealed, last: state.mode };
  try { localStorage.setItem(SAVE, JSON.stringify(all)); } catch { /* 保存できない環境でも、そのまま使える */ }
}

/** run を開く。mine なら、自分の遊びにする */
function begin(run, mine = true) {
  jobs.clear();
  selected = null;
  state = run;
  if (mine) own[run.mode] = run;
  $('#other').dataset.mode = run.mode === 'draft' ? 'sealed' : 'draft';
  $('#number').max = tables[run.mode] - 1;
  speak();
  for (const who of ['human', 'best']) rival(who, 2);
  if (run.mode === 'draft') {
    humans = engine('picks', run.table);
    lookahead();
  }
}

/** 新しく始める。番号がなければ、無作為に選ぶ */
function start(mode, table = Math.floor(Math.random() * tables[mode])) {
  shut();
  if (mode === 'draft') {
    begin({ mode, table, picks: [], view: 'draft', main: [], lands: null });
    advance();
  } else {
    begin({ mode, table, picks: engine('pool', table), view: 'deck', main: [], lands: null });
    render();
  }
  scrollTo(0, 0);
}

/** 遊び方を選んで始める。途中のものがあれば、その続き。last なら、前回の結果 */
function enter(mode, last) {
  const run = own[mode];
  if (!last && !unfinished(run) || !run) return start(mode);
  shut();
  begin(run);
  render();
  scrollTo(0, 0);
}

/** 保存した遊びを読む。今のデータで続けられなければ undefined */
function restored(mode, saved) {
  try {
    const { table, picks, view, main, lands } = saved, sealed = mode === 'sealed';
    if (!(table < tables[mode]) || !Array.isArray(picks)) return undefined;
    if (sealed ? String(picks) !== String(engine('pool', table)) : picks.length > TURNS) return undefined;
    if (!sealed && picks.length) {
      const last = engine('pack', table, picks.slice(0, -1));
      if (last.length ? !last.includes(picks.at(-1)) : picks.at(-1) !== -1) return undefined;
    }
    const ok = Array.isArray(main) && main.every(i => cards[picks[i]]) && (!lands || lands.length === 5);
    const built = ok && (sealed || picks.length === TURNS) && ['deck', 'score'].includes(view);
    return { mode, table, picks, view: built ? view : sealed ? 'deck' : 'draft', main: ok ? main : [], lands: ok ? lands : null };
  } catch {
    return undefined;
  }
}

/** 取れるカードがない手番を飛ばす。最後まで取っていたら、デッキ作成に進む */
function advance() {
  selected = null;
  while (state.picks.length < TURNS && !engine('pack', state.table, state.picks).length) state.picks.push(-1);
  if (state.picks.length === TURNS) {
    outline();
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

/* ---- アドレス。#t123 は卓123、#s123 はシールドのプール123。採点の画面では #t123-英数字 で、英数字にピックとデッキが入る ---- */

/** 最後の3文字ほどに入れる、確かめるための数。途切れや書き間違いのほか、データが変わって別のカードを指すときも、合わなくなる */
const CHECK = 36n ** 3n - 1n, check = (n, { table, picks }) => (n + BigInt(table + sum(picks))) % CHECK;

/** 採点したデッキを英数字にする。[値, 値の種類の数] の並びを、1つの数にまとめる。ドラフトでは、パックの何番目を取ったかも入れる */
function encode(run) {
  const { mode, table, picks, main } = run;
  const packs = mode === 'draft' ? picks.map((id, turn) => engine('pack', table, picks.slice(0, turn))) : [];
  const values = [
    ...packs.map((pack, turn) => [pack.indexOf(picks[turn]), pack.length]).filter(([, size]) => size),
    ...picks.map((id, i) => [+main.includes(i), 2]),
    ...deck(run).lands.map(n => [n, LANDS[1] + 1]),
  ];
  const n = values.reduceRight((n, [value, size]) => n * BigInt(size) + BigInt(value), 0n);
  return (n * CHECK + check(n, run)).toString(36);
}

/** 英数字を、採点したデッキに戻す。正しくなければ null */
function decode(mode, table, text) {
  let n = [...text].reduce((n, c) => n * 36n + BigInt(parseInt(c, 36)), 0n);
  const next = size => {
    const value = n % BigInt(size);
    n /= BigInt(size);
    return Number(value);
  };
  const told = BigInt(next(CHECK)), whole = n, picks = mode === 'draft' ? [] : engine('pool', table);
  while (mode === 'draft' && picks.length < TURNS) {
    const pack = engine('pack', table, picks);
    picks.push(pack.length ? pack[next(pack.length)] : -1);
  }
  const main = picks.flatMap((id, i) => (next(2) && id >= 0 ? [i] : []));
  const run = { mode, table, picks, main, lands: COLORS.map(() => next(LANDS[1] + 1)), view: 'score' };
  return !n && told === check(whole, run) && scorable(deck(run).ids) ? run : null;
}

const address = () => (ARENA ? '#arena' : `#${LETTERS[state.mode]}${state.table}${state.view === 'score' ? `-${encode(state)}` : ''}`);

/** アドレスの示す結果か、卓かプールを開く。自分の結果か同じ番号なら、その続きを開く。結果を読めないリンクでも、自分の遊びは消さない */
function follow() {
  const [, letter, n, text] = /^#([ts])(\d+)(?:-([0-9a-z]+))?/.exec(location.hash) ?? []; // あとに余計な文字が付いていても読む
  const mode = letter ? Object.keys(LETTERS).find(mode => LETTERS[mode] === letter) : state?.mode ?? 'draft';
  const mine = own[mode], table = +n < tables[mode] ? +n : undefined;
  const result = table !== undefined && text ? decode(mode, table, text) : null;
  const same = result && (mode === 'sealed' || mine?.picks.length === TURNS) && mine && encode(mine) === text;
  if (result && !same) begin(result, false);
  else if (mine && (text || (table ?? mine.table) === mine.table)) begin(same ? { ...mine, view: 'score' } : mine);
  else return start(mode, table);
  render();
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
      const fits = colors.filter(c => card.colors.includes(c)).length > 1; // デッキの色のうち、2色以上を出せる土地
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

/** 組み始めの形にする。最も推定勝率の高い組み方に使う色のカードを、全部入れる */
function outline() {
  state.main = [];
  state.lands = null;
  const best = engine('deck', pool().map(x => x.card.id)).deck;
  const count = list => COLORS.map(c => [c, sum(list.map(card => (needs(card).some(n => n === c) ? 1 : 0)))]);
  const top = count(best ? best.map(id => cards[id]) : pool().map(x => x.card)).sort((a, b) => b[1] - a[1]);
  // 多い2色のほか、組めるデッキで4枚以上のカードに要る色も、初めから入れる
  top.forEach(([color, n], k) => { if (k < 2 ? n : best && n > 3) toggleColor(color, true); });
}

/** i 番目のカードを、デッキに入れるか外す。使わないカードを入れたときは、その並びを画面の同じ高さに保つ */
function move(i) {
  const inside = state.main.includes(i), top = () => $('#rest').getBoundingClientRect().top, before = top();
  state.main = inside ? state.main.filter(x => x !== i) : [...state.main, i].sort((a, b) => a - b);
  selected = null;
  render();
  if (!inside) scrollBy(0, top() - before);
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
  const { table, picks } = state, sealed = state.mode === 'sealed', done = picks.length;
  const full = sealed || done === TURNS, ready = full && scorable(deck().ids);
  if (state.view === 'score' && !ready) state.view = 'deck';
  save();
  const hash = address();
  if (location.hash !== hash) location.replace(hash);
  $('#registry').textContent = `TRK-${ARENA ? 'ARENA' : `${sealed ? 'S' : ''}${String(table).padStart(4, '0')}`}`;
  $('#windows').hidden = sealed;
  $('#windows').innerHTML = Array.from({ length: TURNS }, (_, k) => `<i class="${k < done ? 'lit' : k === done ? 'now' : ''}"></i>`).join('');
  $('#windows').setAttribute('aria-label', t.progress(done, TURNS));
  for (const button of document.querySelectorAll('nav button')) {
    const { view } = button.dataset;
    button.hidden = sealed && view === 'draft';
    button.disabled = shared() ? view !== 'score' : view === 'deck' && !full || view === 'score' && !ready;
    button.setAttribute('aria-current', view === state.view ? 'step' : 'false');
  }
  $('#losing').hidden = !unfinished(own[state.mode]);
  for (const section of document.querySelectorAll('section')) {
    section.hidden = section.id !== state.view;
    section.replaceChildren();
  }
  peek();
  still = true;
  ({ draft: renderDraft, deck: renderDeck, score: renderScore })[state.view]();
  paintSmall();
}

/** ヘッダーの、画面ごとのボタン。右端は、もう一方の言語にするボタンで、どの言語の人にも分かるように、いつも「Language」と出す */
function tools(buttons) {
  const mini = ARENA && window.documentPictureInPicture
    ? `<button class="toggle" id="small" title="${t.small[1]}" aria-pressed="${!!small}">${t.small[0]}</button>` : '';
  $('#tools').innerHTML = `${buttons}${mini}<button id="lang" lang="en" title="${t.other}">Language</button>`;
}

/** 値を出すかを切り替えるボタン。about は、出すものの見出しと説明 */
const infoButton = about => `<button class="toggle" id="info" title="${about.map(lines => lines.join(': ')).join('\n')}" aria-pressed="${settings.info}">${t.info}</button>`;

function renderDraft() {
  const turn = state.picks.length, own = pool().map(x => x.card), on = turn < TURNS;
  shown = on && !state.problem ? pack() : [];
  const counts = COLORS.map(c => [c, own.filter(card => card.cost && card.colors.includes(c)).length]).filter(([, n]) => n);
  tools(`
    ${ARENA ? '' : `<button id="undo" ${turn ? '' : 'disabled'}>${t.undo}</button>`}
    ${on ? infoButton([ARENA ? t.figures.ai : t.tags.human, t.figures.win, t.figures.rate]) : ''}`);
  $('#draft').innerHTML = `
    ${!on ? '' : ARENA && !shown.length ? waiting() : `<div class="pack ${turn >= PACK && turn < 2 * PACK ? 'back' : ''}">${shown.map((card, i) => tile(card, i, `${ARENA ? '' : `<span class="take">${t.take}</span>`}<span class="marks"></span>`)).join('')}</div>`}
    ${turn ? `<div class="bar"><h2>${t.taken}</h2><p class="counts">${counts.map(([c, n]) => `<span>${symbol(`{${c}}`)}${n}</span>`).join('')}</p></div>
      ${columns(curve(taken()), ({ card }) => `<div class="strip" ${frame(card)}>${strip(card)}</div>`)}` : ''}`;
  if (on && !ARENA) outlook(turn, 1); // 画面には出さないが、振り返りで使うので、取る間に進めておく
  paintMarks();
  if (turn + 1 < TURNS && !ARENA) preload();
}

/** 次の手番のパックの画像を、先に読んでおく。中身は、今どのカードを取っても変わらない */
function preload() {
  ahead = engine('pack', state.table, [...state.picks, shown[0].id])
    .map(id => Object.assign(new Image(), { fetchPriority: 'low', src: cards[id].image }));
}

/** 今のパックのカードごとの値と、値の名前と値から、パックの中で最も高いかを答える関数。並びは shown と同じ。
    AI予想は、同期のときだけ、取る前に出す */
function readings() {
  const turn = state.picks.length, share = shares(turn), ai = ARENA && hopes(turn);
  const values = shown.map(card => ({ ...(ai && { ai: ai(card.id) }), ...figures(card, share) }));
  return [values, (name, value) => value === Math.max(...values.map(v => v[name] ?? -Infinity))];
}

/** 手番 turn のパックのカードの、AI予想を答える関数。見込みを比べないカード（基本土地など）は null、計算中なら undefined */
function hopes(turn) {
  const rows = outlook(turn, 0), wins = new Map(rows);
  return id => rows && (wins.has(id) ? wins.get(id) - overall : null);
}

/** パックの札に、選んでいる印と情報を付ける。値は、パックの中で最も高いものを目立たせる */
function paintMarks() {
  if (!shown.length) return;
  const [values, high] = readings(), human = humans?.[state.picks.length];
  for (const button of document.querySelectorAll('.pack button')) {
    const i = +button.dataset.i;
    button.setAttribute('aria-pressed', i === selected);
    $('.marks', button).innerHTML = settings.info ? tags(shown[i].id === human ? ['human'] : []) + marks(values[i], high) : '';
  }
}

/** 今の画面の i 番目のカードを選ぶ。null なら、選ぶのをやめる。x は押した位置 */
function select(i, x) {
  const draft = state.view === 'draft';
  selected = i;
  peek(i === null ? null : draft ? shown[i] : cards[state.picks[i]], x);
  if (draft) paintMarks();
  else for (const button of document.querySelectorAll('#deck [data-i]')) button.setAttribute('aria-pressed', +button.dataset.i === i);
  if (i !== null) $('section [data-i][aria-pressed=true]').scrollIntoView({ block: 'nearest' });
}

const wide = () => matchMedia('(min-width: 1000px)').matches; // カードを大きく見せても、残りが十分に見える幅

/** デッキの画面で、押したらすぐに出し入れしてよいか。シールドでは、初めて見るカードの文面を読めるよう、
    マウスを重ねて大きく見られる画面のほかは、1度目で選び、2度目で出し入れする */
const quick = () => state.mode === 'draft' || wide() && matchMedia('(hover: hover)').matches;

/** 選んだカードを、画像の代わりに、読みやすい文面と、取るか出し入れするボタンの欄で見せるか */
const sheet = () => (state.view === 'draft' ? !wide() : state.view === 'deck' && !quick());

/** カードを大きく見せる。画像は、押したかマウスを重ねた位置 x と反対の側に、sheet なら画面の下に出す。card がなければ閉じる */
function peek(card, x = 0) {
  const box = $('#peek'), low = sheet(), key = card ? `${card.id} ${low}` : '';
  if (card) box.className = low ? 'sheet' : x > innerWidth / 2 ? 'left' : '';
  const act = state.view === 'draft' ? t.take : state.main.includes(selected) ? t.cut : t.add;
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  box.innerHTML = card ? `<div class="card" ${frame(card)}>${face(card, false)}${low ? '' : image(card)}</div>${low && !ARENA ? `<button class="main" id="take">${act}</button>` : ''}` : '';
  document.body.style.setProperty('--sheet', `${card && low ? box.offsetHeight : 0}px`); // 選んだカードが、この欄に隠れないようにする
}

function renderDeck() {
  const now = deck(), form = shape(now.ids), colors = deckColors(), { pictures, info } = settings, fit = landsFit(form.lands), draft = state.mode === 'draft';
  const over = card => (draft || !info ? '' : `<span class="marks">${marks(figures(card))}</span>`);
  const rest = pool().filter(x => !state.main.includes(x.i)), piece = ({ i, card }) => (pictures ? tile : tag)(card, i, over(card)), look = pictures ? 'image' : '';
  tools(`
    <div class="colors" role="group" aria-label="${t.byColor}">${COLORS.map((c, k) =>
    `<button data-color="${c}" aria-label="${t.colors[k]}" aria-pressed="${colors.includes(c)}">${symbol(`{${c}}`)}</button>`).join('')}</div>
    ${draft ? `<button id="auto">${t.auto}</button>` : infoButton([t.figures.win, t.figures.rate])}
    <button class="toggle" id="pictures" aria-pressed="${pictures}">${t.pictures}</button>`);
  $('#deck').innerHTML = `
    <p id="message" role="status"></p>
    ${now.ids.length ? columns(curve(now.list), piece, look, now.lands) : ''}
    <h2 id="rest">${t.rest}</h2>
    ${columns((draft ? curve : palette)(rest), piece, `${look} ${draft ? 'rest' : ''}`)}
    <div class="tally">
      <p class="total ${[0, DECK].includes(now.ids.length) ? '' : 'off'}"><b class="numerals">${now.ids.length}</b> / ${DECK}</p>
      <p class="facts">${now.ids.length ? `<span class="${fit ? '' : 'off'}">${t.lands} ${form.lands}${fit ? '' : t.needed(...LANDS)}</span><span>${t.creatures} ${form.creatures}</span><span>${t.average(form.average.toFixed(1))}</span>` : ''}</p>
      <button class="main" id="submit" ${scorable(now.ids) ? '' : 'disabled'}>${t.submit}</button>
    </div>`;
}

/* ---- 採点 ---- */

/** 採点の結果。デッキと推定勝率の組で、mine は組んだデッキ、same は同じカードの最善（ドラフトだけ）、ai（ドラフトだけ）、human、best は
    時間のかかる計算の答え。open は、中身を開いているデッキの名前 */
let report;

/** 17Lands の利用者のデッキの、推定勝率の分布。シールドでは、プールの強さで勝率が大きく変わるので、理論最善デッキとの差の分布を、
    このプールの理論最善デッキに当てはめる。まだ分からなければ undefined */
function crowd() {
  if (state.mode === 'draft') return decks.draft;
  return report.best && { ...decks.sealed, from: decks.sealed.from + report.best.win };
}

/** 分布のうち、推定勝率が win より低いものの割合 */
function below(win, { from, step, counts }) {
  const at = (win - from) / step;
  return sum(counts.map((n, k) => n * Math.min(1, Math.max(0, at - k)))) / sum(counts);
}

function renderScore() {
  const { ids } = deck(), { mode, table, picks } = state, mine = own[mode];
  report = { mine: { deck: ids, win: engine('score', ids).win }, open: new Set() };
  if (mode === 'draft') {
    const same = engine('deck', pool().map(x => x.card.id));
    report.same = same.win > report.mine.win ? same : report.mine; // 探さない4色以上のデッキなどが、見つかった最善を上回ることがある
    for (let turn = 0; turn < TURNS; turn++) if (picks[turn] >= 0) outlook(turn, 3);
  }
  // シェアされた結果では、自分の遊びが途中か同じ番号なら、そこに戻る。ほかは、同じ番号を始める
  const next = !shared() ? 'random' : unfinished(mine) || mine?.table === table ? 'back' : 'here';
  const text = encodeURIComponent(t.message(t.title, $('#registry').textContent, report.mine.win.toFixed(1))), url = encodeURIComponent(link());
  tools(ARENA ? '' : `
    <button ${shared() ? 'class="main"' : ''} id="next" data-next="${next}">${t[next]}</button>
    <details id="share">
      <summary><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M15 4 5 10l10 6" fill="none"/><circle cx="15" cy="4" r="2"/><circle cx="5" cy="10" r="2"/><circle cx="15" cy="16" r="2"/></svg>${t.share}</summary>
      <div>${Object.entries(SNS).map(([name, post]) => `<a href="${esc(post(text, url))}" target="_blank">${t.post(name)}</a>`).join('')}<button id="link">${t.link}</button></div>
    </details>
    <span id="shared" role="status"></span>`);
  $('#score').innerHTML = '<div id="result"></div><div id="review"></div>';
  paintScore();
}

/** 比べるデッキのうち、時間のかかる計算で求めるもの。MTG Arena のドラフトには、比べる17Lands の利用者がいない。
    パックの記録が欠けていれば、理論最善デッキとAI予想のデッキも求められない */
const rivals = () => ({
  ...(whole() && { best: rival('best', 1), ...(state.mode === 'draft' && { ai: lookahead() }) }), ...(!ARENA && { human: rival('human', 1) }),
});

/** 時間のかかる計算の答えが届くたびに、関わるところを描き直す */
function paintScore() {
  const others = rivals();
  const known = Object.values(others).filter(Boolean).length;
  if (known !== report.known) {
    const focus = document.activeElement;
    Object.assign(report, others, { known });
    paintResult();
    refocus(focus);
  }
  if (!$('#review > div')) (state.mode === 'draft' ? paintReview : paintChanges)();
}

function paintResult() {
  const { mine, open } = report, odd = unusual(mine.deck), spread = crowd();
  const rows = ['best', 'ai', 'same', 'mine', 'human'].filter(name => name in report).map(name => [name, report[name]]).sort(([, a], [, b]) => (b?.win ?? 0) - (a?.win ?? 0));
  const wins = rows.map(([, answer]) => answer?.win).filter(Boolean);
  const low = Math.min(44, Math.floor(Math.min(...wins)) - 1), high = Math.max(72, Math.ceil(Math.max(...wins)) + 1);
  const x = win => (win - low) / (high - low) * 100, you = x(mine.win);
  const hill = ({ from, step, counts }) => {
    const peak = Math.max(...counts), points = counts.map((n, k) => [x(from + (k + .5) * step), 100 - n / peak * 92]).filter(([at]) => at >= 0 && at <= 100);
    return `<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d="M${points[0][0]} 100L${points.map(p => p.map(v => v.toFixed(2)).join(' ')).join('L')}L${points.at(-1)[0]} 100z"/></svg>`;
  };
  const area = spread ? hill(spread) : '', top = spread && Math.max(1, Math.round((1 - below(mine.win, spread)) * 100));
  const row = ([name, answer]) => {
    const { win, wins, losses } = answer ?? {}, at = win ? x(win) : you;
    const inside = `<b>${t.rows[shared() && name === 'mine' ? 'theirs' : name]}${wins === undefined ? '' : ` <small>${t.record(wins, losses)}</small>`}</b><span class="lane">${win ? `<i class="gap" style="left:${Math.min(at, you)}%;width:${Math.abs(at - you)}%"></i><i class="dot" style="left:${at}%"></i>` : ''}</span>
        <span class="value">${win ? `<b>${win.toFixed(1)}%</b>${name === 'mine' ? '' : ` ${signed(win - mine.win)}`}` : answer ? t.none : t.working}</span>`;
    return win ? `<details class="${name}" ${open.has(name) ? 'open' : ''}><summary class="row" data-deck="${name}">${inside}</summary>${open.has(name) ? contents(name) : ''}</details>` : `<p class="row">${inside}</p>`;
  };
  $('#result').innerHTML = `
    <h2 class="verdict">${t.estimate} <b class="numerals">${mine.win.toFixed(1)}<small>%</small></b></h2>
    ${odd.length ? `<p class="odd">${t.odd}: ${odd.join(t.comma)}</p>` : ''}
    <div class="scale" style="--you:${you}%">
      <p class="row spread"><b>${t.spread}</b><span class="lane">${area}<span class="beaten">${area}</span></span><span class="value">${spread ? `${t.top} <b>${top}%</b>` : t.working}</span></p>
      ${rows.map(row).join('')}
      <p class="row axis"><span class="lane">${[50, 60, 70].map(v => `<span style="left:${x(v)}%">${v}%</span>`).join('')}</span></p>
    </div>`;
}

/** デッキ a にあって b にないカード。同じカードは、多い枚数の分だけ */
function extra(a, b) {
  const rest = [...b];
  return a.filter(id => {
    const at = rest.indexOf(id);
    if (at >= 0) rest.splice(at, 1);
    return at < 0;
  });
}

/** 同じカードをまとめた一覧。{ card, n } で、n は枚数 */
const grouped = ids => [...new Set(ids)].map(id => ({ card: cards[id], n: ids.filter(x => x === id).length }));
const times = n => (n > 1 ? `<em>×${n}</em>` : '');

/** 開いたデッキの中身: カードと1枚ごとの点数、推定勝率の内訳。同じカードの最善は、組んだデッキとの違いも */
function contents(name) {
  const { mine, same } = report, ids = report[name].deck, { points, parts } = engine('score', ids), worth = new Map(points);
  const swap = (title, items) => `<div><h3>${title}</h3>${items.map(id => cards[id]).sort(byCost).map(card => `<div class="strip" ${frame(card)}>${strip(card)}</div>`).join('') || '—'}</div>`;
  const widest = Math.max(1, ...parts.map(p => Math.abs(p.points)));
  return `<div class="contents">
    ${name === 'same' && same.win - mine.win >= .05 ? `<div class="swap">${swap(t.add, extra(ids, mine.deck))}${swap(t.cut, extra(mine.deck, ids))}</div>${shared() ? '' : `<button class="main" id="apply">${t.apply}</button>`}` : ''}
    ${columns(curve(grouped(ids)), ({ card, n }) => `<div class="strip" ${frame(card)}>${strip(card, `${worth.has(card.id) ? `<em>${signed(worth.get(card.id))}</em>` : ''}${times(n)}`)}</div>`)}
    <div class="parts"><p><b>${t.mean}</b><i></i><span>${overall.toFixed(1)}%</span></p>${parts.map(p =>
    `<p><b>${esc(t.parts[p.name] ?? p.name)}</b><i class="${p.points < 0 ? 'minus' : ''}" style="--size:${Math.abs(p.points) / widest * 50}%"></i><span>${signed(p.points)}</span></p>`).join('')}</div>
    ${name === 'mine' ? `<div><button id="copy">${t.copy}</button> <span id="copied" role="status"></span></div>` : ''}</div>`;
}

function paintReview() {
  const turns = state.picks.map((id, turn) => ({ id, turn, rows: id < 0 ? [] : outlook(turn, 3) }));
  const ready = turns.filter(x => x.rows).length, title = `<h2>${t.review}</h2>`;
  if (ready < TURNS || whole() && !report.best) {
    $('#review').innerHTML = `${title}<p>${t.working} ${ready} / ${TURNS}</p>`;
    return;
  }
  for (const x of turns) {
    x.loss = x.rows.find(([id]) => id === x.id)?.[2] ?? null; // 見込みを比べないカード（基本土地など）なら null
    const best = report.best?.picks[x.turn];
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

/** シールドの振り返り: 組んだデッキを理論最善デッキにするために入れるカードと外すカード。勝率の高い順で、基本土地は最後 */
function paintChanges() {
  const { mine, human, best } = report, win = ({ card }) => figures(card).win ?? -100;
  const list = (title, ids) => {
    const rows = grouped(ids).sort((a, b) => (a.card.kind === 'basic') - (b.card.kind === 'basic') || win(b) - win(a));
    return `<div><h3>${title} <span>${ids.length}</span></h3><table><tr><th></th><th></th><th>${t.figures.win[0]}</th><th>${t.figures.rate[0]}</th></tr>${rows.map(({ card, n }) =>
      `<tr data-card="${card.id}"><td><span class="strip" ${frame(card)}>${strip(card, times(n))}</span></td><td>${card.kind !== 'basic' && human.deck.includes(card.id) ? tags(['human']) : ''}</td>${Object.entries(figures(card)).map(([name, value]) => `<td>${written(name, value)}</td>`).join('')}</tr>`).join('')}</table></div>`;
  };
  const add = best && extra(best.deck, mine.deck), cut = best && extra(mine.deck, best.deck);
  $('#review').innerHTML = `<h2>${t.review}</h2>${!best || !human ? `<p>${t.working}</p>` : add.length ? `<div class="changes">${list(t.add, add)}${list(t.cut, cut)}</div>` : `<p>${t.equal}</p>`}`;
}

/** カードに付ける印。names は印の名前の一覧で、文字と説明は text.js の tags */
const tags = names => names.map(name => `<em class="${name}" title="${t.tags[name][1]}">${t.tags[name][0]}</em>`).join(' ');

/** 手番のパックの、カードごとの情報。見込みのよい順で、見込みを比べないカード（基本土地）は最後 */
function candidates(turn) {
  const order = outlook(turn, 0).map(([id]) => id), ai = hopes(turn), share = shares(turn), picks = { human: humans, best: report.best?.picks };
  return `<table><tr><th></th>${Object.values(t.figures).map(([label, about]) => `<th title="${about}">${label}</th>`).join('')}</tr>${[...new Set([...order, ...share.keys()])].map(id => {
    const values = { ai: ai(id), ...figures(cards[id], share) };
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

/** 言語と遊び方に合わせて、いつも出ている文字を替える。残りの文字は、描き直したときに替わる */
function speak() {
  const { lang } = settings, { modes, ...text } = TEXT[lang], here = modes[state?.mode ?? 'draft'];
  t = { ...text, ...here, figures: { ...text.figures, rate: here.rate }, tags: { ...text.tags, human: here.human } };
  cards = data.map(card => ({ ...card, ...card[lang] }));
  document.documentElement.lang = lang;
  document.title = `${t.title} | TRK`;
  $('#cover [lang]').title = t.other;
  $('#latin').media = lang === 'en' ? 'all' : 'not all';
  for (const node of document.querySelectorAll('[data-text]')) node.textContent = t[node.dataset.text];
  for (const node of document.querySelectorAll('[data-label]')) node.setAttribute('aria-label', t[node.dataset.label]);
  for (const button of document.querySelectorAll('[data-mode]')) {
    const { mode } = button.dataset;
    button.textContent = t[unfinished(own[mode]) ? 'resume' : 'enter'][mode];
  }
  $('#tables summary').title = t.change;
  $('#number').placeholder = t.number;
}

/** 言語を替える。採点の画面で開いているところは、開いたままにする */
function translate(lang) {
  const open = [...document.querySelectorAll('section details[open] > summary')]
    .map(({ dataset, parentElement }) => (dataset.deck ? `[data-deck="${dataset.deck}"]` : `[data-turn="${parentElement.dataset.turn}"] summary`));
  settings.lang = lang;
  speak();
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

function click({ target, clientX }) {
  const button = target.closest('button'), summary = target.closest('summary');
  shut(target);
  if (!state) return;
  if (state.view === 'score') peek(target.closest('summary, #peek') ? null : cards[target.closest('[data-card]')?.dataset.card], clientX);
  else if (selected !== null && !target.closest('.pack, [data-i], #peek, #info')) select(null);
  if (summary) unfold(summary);
  if (!button) return;
  const { dataset, id } = button;
  if (dataset.view) show(dataset.view);
  else if (dataset.mode) enter(dataset.mode);
  else if (dataset.next === 'back') {
    begin(own[state.mode]);
    show(state.view);
  } else if (id === 'again' || dataset.next === 'here') start(state.mode, state.table);
  else if (id === 'random' || id === 'next') start(state.mode);
  else if (id === 'undo') undo();
  else if (id === 'small') toggleSmall();
  else if (id === 'take') state.view === 'draft' ? take(shown[selected]) : move(selected);
  else if (id === 'info') {
    settings.info = !settings.info;
    if (state.view === 'draft') {
      button.setAttribute('aria-pressed', settings.info);
      save();
      paintMarks();
    } else render();
  } else if (button.closest('.pack')) {
    const i = +dataset.i;
    if (i !== selected) select(i, clientX);
    else if (ARENA) select(null);
    else take(shown[i]);
  } else if (button.closest('#deck .curve') && dataset.i) {
    const i = +dataset.i;
    if (quick() || i === selected) move(i);
    else select(i, clientX);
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
    settings.pictures = !settings.pictures;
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
  else if (id === 'lang') translate(settings.lang === 'ja' ? 'en' : 'ja');
  refocus(button);
}

/** 描き直しで消えた部品と同じものに、フォーカスを戻す。なければパックの先頭のカードか、画面そのもの */
function refocus(old) {
  if (old.isConnected || document.activeElement !== document.body) return;
  const same = old.id ? `#${old.id}` : Object.entries(old.dataset).map(([k, v]) => `[data-${k}="${v}"]`).join('');
  const now = 'section:not([hidden])';
  ($(`:is(#tools, ${now}) ${same}:not(:disabled)`) ?? $(`${now} .pack button`) ?? $(now)).focus({ preventScroll: true });
}

/** 描き直してから、マウスがまだ動いていないか。押した場所に来たカードが、ひとりでに大きくなって、画面を隠さないようにする */
let still = false;

/** マウスを重ねたカードを、大きく見せる。カードの間のすき間では、そのままにする */
function hover({ target, pointerType, clientX }) {
  if (still || pointerType !== 'mouse' || !state || !wide() || sheet() || target.closest('#peek') || target.matches('.pack, .group')) return;
  peek(cards[target.closest('[data-card]')?.dataset.card], clientX);
}

/** マウスが動いた。描き直したあとの初めの動きなら、重なっているカードを、大きく見せる */
function moved(event) {
  if (!still || event.movementX === 0 && event.movementY === 0) return;
  still = false;
  hover(event);
}

/** 採点の画面で、押した見出しの中身を作る。開け閉めは、このあとブラウザがする */
function unfold({ dataset: { deck: name }, parentElement: box }) {
  if (box.matches('.turn') && !$('table', box)) box.insertAdjacentHTML('beforeend', candidates(+box.dataset.turn));
  if (!name) return;
  report.open[box.open ? 'delete' : 'add'](name);
  if (!$('.contents', box)) box.insertAdjacentHTML('beforeend', contents(name));
}

/* ---- MTG Arena との同期 ---- */

/** ドラフトに画面を合わせる。scripts/arena_sync.py が、変わるたびに全体を送ってくる。取り終わったら、自動で組んだデッキで
    デッキ作成に進む。saved は保存した状態で、同じドラフトなら、組みかけのデッキを続ける */
function sync(saved) {
  const { name, picks = [], view = 'draft', main = [], lands = null } = saved ?? {};
  state = own.draft = { mode: 'draft', name, picks, view, main, lands, packs: [] };
  $('#tables').inert = true;
  const source = new EventSource('arena');
  source.onmessage = ({ data }) => {
    const { name, picks = [], packs = [], problem } = JSON.parse(data);
    const same = name === state.name && String(picks) === String(state.picks);
    if (!picks.length) jobs.clear(); // 前のドラフトの計算は、もう使わない
    Object.assign(state, { name, picks, packs, problem });
    selected = null;
    if (!same) {
      const done = picks.length === TURNS;
      Object.assign(state, { view: done ? 'deck' : 'draft', main: [], lands: null });
      if (done && !autoBuild()) outline();
      scrollTo(0, 0);
      small?.scrollTo(0, 0);
    }
    render();
    lookahead();
  };
  source.onerror = () => { // 自動でつなぎ直し、つながれば、また全体が届く
    if (state.problem === 'closed') return;
    state.problem = 'closed';
    if (state.view === 'draft') render();
  };
}

/** 42手のパックとピックの記録がそろっているか。サイトの卓とプールでは、いつもそろっている */
const whole = () => !ARENA || state.packs.length === TURNS && state.packs.every((pack, turn) => pack.includes(state.picks[turn]));

/** パックを出せない間の知らせ */
const waiting = () => `<p class="wait" role="status">${t.arena[state.problem ?? 'next']}</p>`;

/** 小窓を開くか、閉じる。中身は、画面を描き直すたびに paintSmall が描く */
async function toggleSmall() {
  if (small) {
    small.close();
    return;
  }
  small = await documentPictureInPicture.requestWindow({ width: 280, height: 600 });
  small.document.head.innerHTML = [...document.querySelectorAll('link[rel=stylesheet]')]
    .map(({ href, media }) => `<link rel="stylesheet" href="${esc(href)}" media="${esc(media)}">`).join('');
  small.document.body.className = 'small';
  small.document.body.innerHTML = '<main></main>';
  small.addEventListener('pagehide', () => {
    small = null;
    $('#small').setAttribute('aria-pressed', false);
  });
  $('#small').setAttribute('aria-pressed', true);
  paintSmall();
}

/** 小窓の中身。取っている間は今のパック、取り終わったら、MTG Arena で同じデッキを組めるように、カードと枚数を出す */
function paintSmall() {
  if (!small) return;
  const ids = state.picks.length === TURNS && deck().ids;
  small.document.documentElement.lang = settings.lang;
  $('main', small.document).innerHTML = ids ? `<h2>${t.deck} ${ids.length} / ${DECK}</h2>
    ${columns(curve(grouped(ids)), ({ card, n }) => `<div class="strip" ${frame(card)}><b>${esc(card.name)}</b>${times(n)}</div>`)}`
    : shown.length ? listing() : waiting();
}

/** 今のパックの一覧。カードは MTG Arena に出ているので、名前と値だけを、AI予想の高い順に並べる。計算中は、勝率の高い順 */
function listing() {
  const [values, high] = readings(), by = values[0].ai === undefined ? 'win' : 'ai', worth = i => values[i][by] ?? -Infinity;
  return `<table><tr><th></th>${Object.keys(values[0]).map(name => `<th>${t.figures[name][0]}</th>`).join('')}</tr>${[...shown.keys()].sort((a, b) => worth(b) - worth(a)).map(i =>
    `<tr><td><div class="strip" ${frame(shown[i])}><b>${esc(shown[i].name)}</b></div></td>${Object.entries(values[i]).map(([name, value]) =>
      `<td class="${high(name, value) ? 'high' : ''}">${written(name, value)}</td>`).join('')}</tr>`).join('')}</table>`;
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

/** 表紙。始めるボタンが押されるまで待ち、[遊び方, 前回の結果を開くか] を返す。読み込みはその間も進み、押したときに終わって
    いなければ、続きは次の画面で待つ。リンクを開いたときは、待たずに [] を返す。last は、最後に開いた遊び方 */
function cover(last) {
  const root = document.documentElement, scored = [last, 'draft', 'sealed'].find(mode => own[mode]?.view === 'score');
  $('#last').hidden = !scored;
  $('#cover [lang]').onclick = () => {
    settings.lang = settings.lang === 'ja' ? 'en' : 'ja';
    speak();
  };
  return new Promise(leave => {
    const open = (...choice) => {
      if (root.className === 'cover') {
        root.className = 'opened';
        scrollTo(0, 0);
        $('main').focus({ preventScroll: true });
      }
      leave(choice);
    };
    for (const button of document.querySelectorAll('#cover [data-mode]')) button.onclick = () => open(button.dataset.mode);
    $('#last').onclick = () => open(scored, true);
    if (root.className === 'cover') addEventListener('hashchange', () => open(), { once: true });
    else leave([]);
  });
}

async function boot() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(SAVE)); } catch { /* 保存がなければ新しく始める */ }
  // 初めて開いたら、日本語を使うブラウザなら日本語、ほかは英語。初めは、カードに情報を重ねる
  const { info = true, pictures = false, lang, sealed, last } = saved ?? { lang: navigator.languages.some(l => /^ja\b/.test(l)) ? 'ja' : 'en' };
  settings = { info: !!info, pictures: !!pictures, lang: lang === 'en' ? lang : 'ja' };
  Object.assign(own, { draft: saved, sealed });
  const opened = cover(last);
  speak();
  try {
    const json = async url => JSON.parse(await new Response(await read(url, () => {})).text());
    const wasm = read('draft.wasm', size => { $('#bytes').textContent = `${(size / 1e6).toFixed(1)}MB`; });
    const all = await Promise.all([wasm.then(bytes => WebAssembly.compile(bytes)), json('cards.json'), json('decks.json')]);
    [, data, decks] = all;
    speak();
    engine = await connect(all[0]);
    worker = new Worker('worker.js', { type: 'module' });
    worker.onmessage = finished;
    worker.postMessage(all[0]);
    tables = { draft: engine('tables'), sealed: engine('pools') };
    overall = engine('average');
    basics = COLORS.map(c => cards.findIndex(card => card.kind === 'basic' && card.colors === c));
  } catch (error) {
    console.error(error);
    $('#loading').textContent = t.failed(error.message);
    return;
  }
  for (const mode in LETTERS) own[mode] = restored(mode, own[mode]);
  const [mode, result] = await opened;
  $('#loading').hidden = true;
  $('header .wide').inert = false;
  if (ARENA) sync(saved);
  else if (mode) enter(mode, result);
  else follow();
  document.addEventListener('click', click);
  document.addEventListener('pointerover', hover);
  document.addEventListener('pointermove', moved);
  document.addEventListener('error', ({ target }) => { if (target.matches?.('.card img')) target.remove(); }, true);
  document.addEventListener('keydown', ({ key }) => {
    if (key !== 'Escape') return;
    shut();
    if (selected !== null) select(null);
    else peek();
  });
  $('#choose').addEventListener('submit', event => {
    event.preventDefault();
    start(state.mode, +$('#number').value);
    $('#number').value = '';
  });
  addEventListener('hashchange', () => {
    if (location.hash === address()) return;
    if (ARENA || location.hash === '#arena') { // 同期するかどうかは、開いたときに決まる
      location.reload();
      return;
    }
    follow();
    scrollTo(0, 0);
  });
}

boot();
