// Knowledge map: t-SNE scatter of public knowledge embeddings, built by scripts/build_knowledge_map.py.
// Scatter shows every pair at once, so only three validated hues are used; the rest fold into grey "기타".
const COLORS = ['#338ced', '#e76624', '#00a888'], OTHER = '#57547a', PAD = 16;
const $ = (selector) => document.querySelector(selector);
const canvas = $('#map-canvas'), ctx = canvas.getContext('2d'), tip = $('#map-tip');
let data, view = 'all', focus = null, autoOnly = false, shown = [], hover = -1, size = { w: 0, h: 0 };
let engineFilter = '', genreFilter = '', selected = null; // selected: index into data.points // '' all, 'n' not engine/genre specific, else an index

function make(tag, props = {}, children = []) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

// The entity a point is coloured by: its group in the overview, its category inside a group.
const entityOf = (p) => (view === 'all' ? data.categories[p[2]][1] : p[2]);
const nameOf = (entity) => (view === 'all' ? data.groups[entity] : data.categories[entity][0]);
const inView = (p) => view === 'all' || data.categories[p[2]][1] === view;
const inScope = (p) => (engineFilter === '' || (engineFilter === 'n' ? p[7] < 0 : p[7] === +engineFilter))
  && (genreFilter === '' || (genreFilter === 'n' ? !p[8] : ((p[8] >> +genreFilter) & 1) === 1));

function ranking() {
  // Counted before the auto-only filter so a filter never repaints the survivors.
  const counts = new Map();
  for (const p of data.points) if (inView(p)) counts.set(entityOf(p), (counts.get(entityOf(p)) || 0) + 1);
  return [...counts].sort((a, b) => b[1] - a[1]);
}

function colorOf(entity, ranks) {
  const slot = ranks.findIndex(([e]) => e === entity);
  if (focus !== null) return entity === focus ? COLORS[slot < 3 ? slot : 0] : OTHER;
  return slot < 3 ? COLORS[slot] : OTHER;
}

function render() {
  const ranks = ranking();
  shown = data.points.filter((p) => inView(p) && inScope(p) && (!autoOnly || p[5] === 1));
  const ratio = window.devicePixelRatio || 1, box = canvas.getBoundingClientRect();
  size = { w: box.width, h: box.height };
  canvas.width = box.width * ratio;
  canvas.height = box.height * ratio;
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, size.w, size.h);
  // Grey first so coloured points stay on top.
  const grey = (p) => colorOf(entityOf(p), ranks) === OTHER;
  for (const p of [...shown.filter(grey), ...shown.filter((p) => !grey(p))]) {
    const color = colorOf(entityOf(p), ranks), [x, y] = place(p);
    ctx.globalAlpha = color === OTHER ? 0.45 : 0.85;
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(x, y, 3, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.globalAlpha = 1;
  if (selected !== null) {
    // Neighbours are drawn even when a filter hides them: similarity ignores the current view.
    const origin = place(data.points[selected]);
    ctx.strokeStyle = 'rgba(236, 233, 255, .55)';
    ctx.lineWidth = 1.5;
    for (const [index] of data.points[selected][9]) {
      const [x, y] = place(data.points[index]);
      ctx.beginPath();
      ctx.moveTo(...origin);
      ctx.lineTo(x, y);
      ctx.stroke();
      ring(x, y, 5, '#ece9ff');
    }
    ring(...origin, 8, '#b69cff');
  }
  if (shown[hover]) ring(...place(shown[hover]), 6, '#ece9ff');
  legend(ranks);
}

function ring(x, y, radius, color) {
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.arc(x, y, radius, 0, Math.PI * 2);
  ctx.stroke();
}

const describe = (p) => { const category = data.categories[p[2]]; return `${data.groups[category[1]]} · ${category[0]}`; };

function select(index) {
  selected = index;
  const panel = $('#map-detail');
  panel.hidden = index === null;
  if (index !== null) {
    const p = data.points[index];
    $('#map-selected').replaceChildren(link(p), make('small', { textContent: `${describe(p)} · ${method(p)}` }));
    $('#map-near').replaceChildren(...p[9].map(([near, similarity]) => {
      const q = data.points[near];
      const pick = make('button', { type: 'button', className: 'map-near-title', textContent: q[3] });
      pick.addEventListener('click', () => select(near));
      return make('li', {}, [pick, make('small', { textContent: describe(q) }),
        // E5 cosines cluster in 0.8-0.95, so a bar would look identical for every row; the number is the signal.
        make('span', { className: 'map-sim', textContent: `유사도 ${similarity.toFixed(2)}` }),
        ...(/^https:\/\//.test(q[4]) ? [make('a', { href: q[4], target: '_blank', rel: 'noopener noreferrer', textContent: '원문' })] : [])]);
    }));
  }
  render();
}

const place = (p) => [PAD + p[0] * (size.w - 2 * PAD), PAD + (1 - p[1]) * (size.h - 2 * PAD)];

function legend(ranks) {
  const visible = new Map(), auto = new Map();
  for (const p of shown) {
    visible.set(entityOf(p), (visible.get(entityOf(p)) || 0) + 1);
    if (p[5] === 1) auto.set(entityOf(p), (auto.get(entityOf(p)) || 0) + 1);
  }
  $('#map-legend').replaceChildren(...ranks.map(([entity]) => {
    const autoCount = auto.get(entity) ? ` · 자동 ${auto.get(entity).toLocaleString()}` : '';
    const button = make('button', { type: 'button', className: 'map-row', ariaPressed: String(focus === entity) }, [
      make('i', { style: `background:${colorOf(entity, ranks)}`, ariaHidden: 'true' }),
      make('span', { textContent: nameOf(entity) }),
      make('b', { textContent: `${(visible.get(entity) || 0).toLocaleString()}${autoCount}` }),
    ]);
    button.addEventListener('click', () => { focus = focus === entity ? null : entity; hover = -1; render(); });
    return button;
  }));
  // Table view of the focused entity: the accessible way to read individual items.
  const list = $('#map-list'), items = focus === null ? [] : shown.filter((p) => entityOf(p) === focus).slice(0, 50);
  list.hidden = !items.length;
  list.replaceChildren(...items.map((p) => {
    const pick = make('button', { type: 'button', className: 'map-near-title', textContent: p[3] });
    pick.addEventListener('click', () => select(p.id));
    return make('li', {}, [pick, make('small', { textContent: method(p) })]);
  }));
}

const method = (p) => (p[5] === 1 ? `임베딩 자동 분류 · 유사도 ${p[6].toFixed(2)}` : '라벨·원자료 분류');
function link(p) {
  return /^https:\/\//.test(p[4]) ? make('a', { href: p[4], target: '_blank', rel: 'noopener noreferrer', textContent: p[3] })
    : make('span', { textContent: p[3] });
}

function nearest(event) {
  const box = canvas.getBoundingClientRect(), mx = event.clientX - box.left, my = event.clientY - box.top;
  let best = -1, distance = 100; // 10px hit radius, larger than the 3px mark
  shown.forEach((p, i) => {
    const [x, y] = place(p), d = (x - mx) ** 2 + (y - my) ** 2;
    if (d < distance) { best = i; distance = d; }
  });
  return { best, mx, my };
}

canvas.addEventListener('pointermove', (event) => {
  const { best, mx, my } = nearest(event);
  if (best !== hover) { hover = best; render(); }
  tip.hidden = best < 0;
  canvas.style.cursor = best >= 0 ? 'pointer' : 'default';
  if (best < 0) return;
  const p = shown[best];
  tip.replaceChildren(make('strong', { textContent: p[3] }), make('span', { textContent: describe(p) }),
    make('span', { textContent: method(p) }), make('span', { textContent: '누르면 비슷한 자료 보기' }));
  tip.style.left = `${Math.min(mx + 14, size.w - 260)}px`;
  tip.style.top = `${my + 14}px`;
});
canvas.addEventListener('pointerleave', () => { hover = -1; tip.hidden = true; render(); });
canvas.addEventListener('click', (event) => {
  const { best } = nearest(event);
  select(best >= 0 ? shown[best].id : null);
});
$('#map-clear').addEventListener('click', () => select(null));
document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && selected !== null) select(null); });
$('#map-auto').addEventListener('change', (event) => { autoOnly = event.target.checked; hover = -1; render(); });
$('#map-engine').addEventListener('change', (event) => { engineFilter = event.target.value; hover = -1; render(); });
$('#map-genre').addEventListener('change', (event) => { genreFilter = event.target.value; hover = -1; render(); });

function scopes() {
  const options = (names, none) => [...names.map((name, i) => make('option', { value: String(i), textContent: name })),
    make('option', { value: 'n', textContent: none })];
  $('#map-engine').append(...options(data.engines, '엔진 무관'));
  $('#map-genre').append(...options(data.genres, '장르 무관'));
  const head = make('tr', {}, [make('th', { scope: 'col', textContent: '장르 \\ 엔진' }),
    ...[...data.engines, '엔진 무관', '합계'].map((name) => make('th', { scope: 'col', textContent: name }))]);
  const rows = data.coverage.map((counts, i) => make('tr', {}, [
    make('th', { scope: 'row', textContent: data.genres[i] || '장르 무관' }),
    ...[...counts, counts.reduce((a, b) => a + b, 0)].map((n) => make('td', { textContent: n.toLocaleString() }))]));
  $('#map-coverage').replaceChildren(make('thead', {}, [head]), make('tbody', {}, rows));
}
window.addEventListener('resize', () => data && render());

function tabs() {
  const options = [['all', '전체'], ...data.groups.map((name, i) => [i, name])];
  $('#map-groups').replaceChildren(...options.map(([value, label]) => {
    const button = make('button', { type: 'button', textContent: label, ariaPressed: String(view === value) });
    button.addEventListener('click', () => { view = value; focus = null; hover = -1; tabs(); render(); });
    return button;
  }));
}

function stats() {
  const s = data.stats, pct = (v) => (v == null ? '—' : `${Math.round(v * 100)}%`);
  const rows = [['전체 자료', s.records.toLocaleString()], ['이슈·포럼·개발일지', s.issues.toLocaleString()],
    ['라벨·카테고리로 분류', s.label_classified.toLocaleString()], ['임베딩 자동 분류', s.embedding_classified.toLocaleString()],
    ['분류 정확도(LOO)', `${pct(s.loo_accuracy)} · 기준선 ${pct(s.majority_baseline)}`]];
  $('#map-stats').replaceChildren(...rows.map(([term, value]) => make('div', {}, [make('dt', { textContent: term }), make('dd', { textContent: value })])));
  $('#map-meta').textContent = `${data.model} · ${data.projection} · ${data.generated} 생성. 분류 정확도는 라벨·포럼 카테고리가 있는 자료를 하나씩 빼고 중심점으로 맞힌 비율이며, 기준선은 가장 많은 분류 하나로 모두 찍었을 때입니다.`;
}

fetch('/knowledge-map.json').then((response) => {
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}).then((json) => { data = json; data.points.forEach((p, i) => { p.id = i; }); stats(); scopes(); tabs(); render(); }).catch(() => {
  $('#map-meta').textContent = '지도 데이터가 없습니다. python scripts/build_knowledge_map.py 를 먼저 실행하세요.';
});
