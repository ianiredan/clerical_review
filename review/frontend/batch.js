// The reference and score order can change. Only the original pair position
// identifies a decision, even when two pairs have the same endpoints.
export default function({parentElement: root, data: d, setTriggerValue}) {
  const get = selector => root.querySelector(selector);
  const host = root.host ?? root;
  if (host.batch?.key !== d.key) {
    host.batch = {key:d.key, selected:new Set(), none:false, reveal:false, differences:false};
  }
  const state = host.batch;
  const {selected} = state;
  const save = get('#save'), none = get('#none'), scores = get('#scores');
  const grid = get('.cluster-grid'), head = get('thead'), body = get('tbody');
  const available = d.choices.filter(item => !item.status).length;
  const controls = new Map(), records = new Map();
  const reference = d.rows[0].index;

  // All uploaded values, field names and hints enter the DOM as text.
  function add(parent, tag, text, className = '') {
    const node = document.createElement(tag);
    node.textContent = text;
    node.className = className;
    parent.append(node);
    return node;
  }

  head.replaceChildren();
  body.replaceChildren();
  const headings = head.insertRow();
  add(headings, 'th', d.readonly ? 'Record / pair' : 'Match / record').scope = 'col';
  for (const name of d.labels) add(headings, 'th', name).scope = 'col';
  const differing = new Set();
  for (const member of d.rows) {
    const base = member.index === reference;
    const row = (base ? head : body).insertRow();
    row.dataset.record = 'R' + (member.index + 1);
    const title = add(row, 'th', '', 'identity');
    title.scope = 'row';
    const line = add(title, 'div', '', 'record');
    add(line, 'b', row.dataset.record + (base ? ' · Reference' : ''));
    if (member.source) add(line, 'span', member.source);
    records.set(member.index, {row, title});
    member.cells.forEach((field, i) => {
      const cell = row.insertCell();
      cell.className = field.status;
      if (!base && !['exact', 'empty'].includes(field.status)) differing.add(i + 1);
      renderValue(cell, field.value, field.edits, 2);
      if (field.hint) add(cell, 'small', field.hint);
    });
  }

  // Keep each original link visible, including links between two non-reference
  // members. Only clicking its label or checkbox toggles that particular pair.
  for (const item of d.choices) {
    const {title} = records.get(item.member);
    const box = add(title, 'div', '', 'choice');
    const line = add(box, item.status ? 'div' : 'label', '', 'pair');
    let input = null;
    if (!item.status) {
      input = add(line, 'input', '');
      input.type = 'checkbox';
      input.setAttribute('aria-label', 'Match pair ' + (item.pos + 1));
      input.onchange = () => {
        if (input.checked) selected.add(item.pos);
        else selected.delete(item.pos);
        state.none = false;
        preview();
      };
    }
    add(line, 'span', item.name);
    const badge = add(line, 'span', item.status, 'badge ' + item.kind);
    if (item.detail) add(box, 'small', item.detail);
    if (d.note && !item.excluded) {
      add(box, 'small', 'Probability ' + (item.match_probability ?? '—') +
          '  ·  Weight ' + (item.match_weight ?? '—'), 'score');
    }
    controls.set(item.pos, {box, input, badge, member:item.member});
  }

  function preview() {
    const ready = selected.size > 0 || state.none;
    none.checked = state.none;
    for (const [pos, {input, badge}] of controls) {
      if (!input) continue;
      input.checked = selected.has(pos);
      badge.className = 'badge ' + (!ready ? '' : input.checked ? 'match' : 'non_match');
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
    get('#highest').hidden = d.readonly || !state.reveal || d.leader == null;
    grid.classList.toggle('revealed', state.reveal);
    // A record with multiple links takes the rank of its best pair. Keep the
    // reference pinned and include context records without an internal pair.
    const order = new Set();
    const orderByScore = new Set([...d.ranking, ...controls.keys()]);
    if (state.reveal && d.ranking.length) {
      for (const pos of d.ranking) order.add(controls.get(pos).member);
    }
    for (const index of records.keys()) order.add(index);
    for (const index of order) if (index !== reference) body.append(records.get(index).row);
    const pairs = state.reveal && d.ranking.length ? orderByScore : controls.keys();
    for (const pos of pairs) {
      const {box, member} = controls.get(pos);
      records.get(member).title.append(box);
    }
    grid.scrollTop = 0;
  }

  function filterFields() {
    for (const row of get('table').rows) {
      for (let i = 1; i < row.cells.length; i++) {
        row.cells[i].hidden = state.differences && !differing.has(i);
      }
    }
    grid.scrollLeft = 0;
  }

  const filter = get('#differences');
  filter.checked = state.differences;
  filter.disabled = differing.size === d.labels.length;
  filter.onchange = () => { state.differences = filter.checked; filterFields(); };
  scores.onclick = () => { state.reveal = !state.reveal; reveal(); };
  get('#highest').onclick = () => { selected.add(d.leader); state.none = false; preview(); };
  none.onchange = () => { state.none = none.checked; selected.clear(); preview(); };
  save.onclick = () => {
    save.disabled = true;
    setTriggerValue('commit', {key:d.key, matches:[...selected], none:state.none});
  };
  get('footer').hidden = !available;
  if (d.readonly) get('header strong').textContent = 'Cluster records';
  const guide = d.readonly ? 'Open a reviewed pair to make a supervisor decision.'
    : available ? 'Check each matching pair. All other available pairs will be saved as non-matches.'
    : d.choices.length ? 'All pairs are saved or locked.' : 'No pairs have both records in this cluster.';
  get('#guide').textContent = 'Colours compare each record with R' + (reference + 1) + '. ' + guide;
  preview();
  reveal();
  filterFields();
}
