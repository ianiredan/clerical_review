export default function({parentElement: root, data: d, setTriggerValue}) {
  const get = selector => root.querySelector(selector);
  const host = root.host ?? root;
  if (host.batch?.key !== d.key) {
    host.batch = {key:d.key, selected:new Set(), none:false, reveal:false};
  }
  const state = host.batch;
  const {selected} = state;
  const save = get('#save'), none = get('#none'), scores = get('#scores');
  const available = d.rows.filter(row => !row.status).length;
  const rows = new Map();
  const body = get('tbody');
  body.replaceChildren();
  for (const item of d.rows) {
    const row = body.insertRow();
    const choice = row.insertCell();
    const name = row.insertCell();
    name.append(item.name);
    if (item.detail) {
      const detail = document.createElement('small');
      detail.textContent = '  ·  ' + item.detail;
      name.append(detail);
    }
    for (const value of [item.match_probability, item.match_weight]) {
      const cell = row.insertCell();
      cell.className = 'score';
      cell.textContent = value ?? '—';
    }
    const badge = document.createElement('span');
    row.insertCell().append(badge);
    let input = null;
    if (item.status) {
      badge.textContent = item.status;
      badge.className = item.kind;
      choice.textContent = '—';
    } else {
      row.className = 'selectable';
      input = document.createElement('input');
      input.type = 'checkbox';
      input.setAttribute('aria-label', 'Match pair ' + (item.pos + 1));
      choice.append(input);
      row.onclick = event => { if (event.target !== input) input.click(); };
      input.onchange = () => {
        if (input.checked) selected.add(item.pos);
        else selected.delete(item.pos);
        state.none = false;
        preview();
      };
    }
    rows.set(item.pos, {row, input, badge});
  }

  function preview() {
    const ready = selected.size > 0 || state.none;
    none.checked = state.none;
    for (const [pos, {input, badge}] of rows) {
      if (!input) continue;
      input.checked = selected.has(pos);
      badge.className = !ready ? '' : input.checked ? 'match' : 'non_match';
      badge.textContent = !ready ? 'Undecided' : input.checked ? 'Match' : 'Non-match';
    }
    const count = selected.size, other = available - count;
    get('#summary').textContent = ready
      ? count + (count === 1 ? ' match' : ' matches') + ' · ' + other + (other === 1 ? ' non-match' : ' non-matches')
      : available + ' available';
    save.disabled = !ready;
    save.textContent = 'Save ' + available + (available === 1 ? ' decision' : ' decisions');
  }
  function reveal() {
    scores.hidden = !d.note;
    scores.setAttribute('aria-pressed', String(state.reveal));
    scores.textContent = state.reveal ? 'Hide scores' : 'Show scores';
    get('#ranking').textContent = state.reveal ? d.note : '';
    get('#highest').hidden = !state.reveal || d.leader == null;
    get('table').classList.toggle('revealed', state.reveal);
    const order = state.reveal && d.ranking.length ? d.ranking : d.rows.map(item => item.pos);
    for (const pos of order) body.append(rows.get(pos).row);
    get('.scroll').scrollTop = 0;
  }
  scores.onclick = () => { state.reveal = !state.reveal; reveal(); };
  get('#highest').onclick = () => { selected.add(d.leader); state.none = false; preview(); };
  none.onchange = () => { state.none = none.checked; selected.clear(); preview(); };
  save.onclick = () => {
    save.disabled = true;
    setTriggerValue('commit', {key:d.key, matches:[...selected], none:state.none});
  };
  get('footer').hidden = !available;
  if (!available) get('#guide').textContent = 'All pairs are saved or locked. No changes are available.';
  preview();
  reveal();
}
