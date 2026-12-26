// Fixed SVG paths only. All file and reviewer content is inserted as text nodes.
const icons = {
  funnel: 'M3 4h18l-7 8v7l-4 2v-9z',
  file: 'M14 2H5v20h14V7z M14 2v6h5 M9 12h6m-6 4h6',
  upload: 'M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5',
  download: 'M12 3v13m-5-5 5 5 5-5M4 16v5h16v-5',
  left: 'M15 6l-6 6 6 6', right: 'M9 6l6 6-6 6',
  skip: 'M5 5v14l11-7zM19 5v14',
  undo: 'M4 4v7h7M4 11a8 8 0 1 1 2 7',
  group: 'M12 21v-2a5 5 0 0 0-10 0v2M10.5 7.5a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0M22 21v-2a5 5 0 0 0-7-4.6M15 4.3a3.5 3.5 0 1 1 0 6.4',
  person: 'M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21v-2c0-6 16-6 16 0v2',
  check: 'M5 12l5 5L20 6', cross: 'M6 6l12 12M18 6 6 18',
  clock: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
  tool: 'M21 6l-4 4-3-3 4-4a6 6 0 0 0-8 7L3 17a2.8 2.8 0 0 0 4 4l7-7a6 6 0 0 0 7-8z',
  eye: 'M2 12Q12-4 22 12Q12 28 2 12 M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  keyboard: 'M2 5h20v14H2z M6 9h.1M10 9h.1M14 9h.1M18 9h.1M6 12h.1M10 12h.1M14 12h.1M18 12h.1M8 15h8',
  forward: 'M3 12h16m-5-5 5 5-5 5',
  different: 'M5 9h14M5 15h14M16 4 8 20', empty: 'M5 12h14',
  missing: 'M12 5v8m0 5v.2'
};

function draw(node, name) {
  node.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="' + icons[name] + '"/></svg>';
}

function renderTable(body, fields, onlyChanges) {
  const labels = {exact:'Exact', different:'Different', missing:'One missing', empty:'Both missing'};
  body.replaceChildren();
  for (const field of fields) {
    if (onlyChanges && ['exact', 'empty'].includes(field.status)) continue;
    const row = body.insertRow();
    row.className = field.status;
    const heading = document.createElement('th');
    heading.scope = 'row';
    if (field.status === 'identifier') {
      heading.textContent = field.label;
      row.append(heading);
      row.insertCell().textContent = field.left ?? '—';
      row.insertCell().textContent = field.right ?? '—';
      continue;
    }
    const label = document.createElement('div');
    label.className = 'line';
    label.textContent = field.label;
    const icon = document.createElement('i');
    draw(icon, field.status === 'exact' ? 'check' : field.status);
    icon.title = labels[field.status];
    icon.setAttribute('role', 'img');
    icon.setAttribute('aria-label', icon.title);
    label.append(icon);
    heading.append(label);
    if (field.hint) {
      const hint = document.createElement('div');
      hint.className = 'field-hint';
      hint.textContent = field.hint;
      heading.append(hint);
    }
    row.append(heading);
    renderValue(row.insertCell(), field.left, field.edits, 0);
    renderValue(row.insertCell(), field.right, field.edits, 2);
  }
}

export default function({parentElement: root, data: d, setTriggerValue}) {
  try {
    sessionStorage.setItem('pairwise.resume:' + location.pathname, d.ticket);
  } catch { /* Browsing still works without tab storage. */ }
  const get = selector => root.querySelector(selector);
  const set = (selector, text) => { get(selector).textContent = text; };
  const button = action => get('[data-action="' + action + '"]');
  root.querySelectorAll('[data-icon]').forEach(node => draw(node, node.dataset.icon));
  set('#filename', d.name);
  set('#number', d.number.toLocaleString());
  set('#total', d.total.toLocaleString());
  set('#record-a', d.record_a);
  set('#record-b', d.record_b);
  set('#status', d.status);
  get('#status').dataset.decision = d.statusKey;
  const filtered = d.filters.length > 0;
  button('filters').hidden = !d.hasLevels;
  button('filters').classList.toggle('active', filtered);
  get('#selection').hidden = !filtered;
  set('#scope-size', d.scope.toLocaleString() + (d.scope === 1 ? ' pair' : ' pairs'));
  get('#criteria').replaceChildren();
  for (const criterion of d.filters) {
    const tag = document.createElement('span');
    tag.textContent = criterion;
    get('#criteria').append(tag);
  }
  set('.progress strong', filtered ? 'Filtered progress' : 'Review progress');
  const done = d.count === d.scope;
  const pct = Math.floor(1000 * d.count / d.scope) / 10;
  set('#percent', d.count && !pct ? '<0.1%' : pct + '%');
  get('#bar').max = d.scope;
  get('#bar').value = d.count;
  set('#reviewed', d.count.toLocaleString() + ' reviewed');
  set('#remaining', (d.scope - d.count).toLocaleString() + ' remaining');
  const completion = filtered ? 'Selection complete. ' : 'Review complete. ';
  set('#notice', (done ? completion : '') + d.notice);
  button('undo').disabled = !d.undoSize;
  button('undo').lastChild.textContent = d.undoSize > 1 ? 'Undo ' + d.undoSize : 'Undo';
  button('undo').title = d.undoSize > 1 ? 'Undo all ' + d.undoSize + ' cluster decisions (U)' : 'Undo last decision (U)';
  button('export').disabled = !d.fileCount;
  button('previous').disabled = d.number === d.firstPair;
  button('next').disabled = d.number === d.lastPair;
  button('skip').disabled = done || (d.scope - d.count === 1 && d.statusKey === 'unreviewed');
  get('#jump').disabled = d.scope === 1;
  const team = d.role !== 'solo', supervisor = d.role === 'supervisor';
  button('import').lastChild.textContent = team ? 'Queues' : 'Import';
  button('import').title = team ? 'Choose a shared review queue' : 'Import predictions';
  draw(button('import').querySelector('i'), team ? 'file' : 'upload');
  get('#filename').title = d.name;
  get('#work-state').hidden = !team;
  get('.actions').hidden = get('.also').hidden = supervisor;
  get('.hint').hidden = get('.comment span').hidden = !d.editable;
  button('undo').hidden = supervisor;
  for (const name of ['match', 'non_match', 'needs_review', 'cleanup']) {
    button(name).disabled = !d.editable;
  }
  if (team) {
    const next = supervisor ? 'Next referral' : 'Next available';
    set('[data-action=skip] span', next);
    set('#skip-shortcut', next);
    button('skip').title = next + ' (N or S)';
    button('skip').disabled = false;
    set('#account', d.actor + ' · ' + (supervisor ? 'Supervisor' : 'Reviewer'));
    set('#queue-state', 'Shared queue' +
        ' · ' + d.pending + (supervisor ? (d.pending === 1 ? ' referral' : ' referrals') : ' available'));
    let lock = 'Read only';
    if (d.owner) {
      const until = new Date(d.expires * 1000).toLocaleTimeString();
      const holder = d.owner === d.actor ? 'Locked in another tab' : 'Locked by ' + d.owner;
      lock = (d.editable ? 'Locked here' : holder) + ' until ' + until;
    } else if (d.supervisor) {
      lock = 'Final decision by ' + d.supervisor + ' · ' + d.reason;
    } else if (supervisor) {
      lock = d.reviewer ? 'Ready for a supervisor decision' : 'Awaiting reviewer decision';
    } else if (!d.reviewer || d.reviewer === d.actor) {
      lock = 'Acquire a lock to edit';
    }
    set('#lock', lock);
    button('release').hidden = !d.editable;
    button('edit').hidden = supervisor || !!d.owner || !!d.supervisor ||
      (!!d.reviewer && d.reviewer !== d.actor);
    button('edit').textContent = d.reviewer ? 'Edit review' : 'Start review';
    button('supervise').hidden = !supervisor;
    button('supervise').disabled = !d.reviewer || !!d.owner;
    button('supervise').textContent = d.supervisor ? 'Reopen decision' : 'Supervisor decision';
    set('#outcome', d.reviewer ? d.reviewer + ' · ' + d.original +
      (d.cleanup && d.original !== 'Manual cleanup' ? ' + cleanup' : '') : '');
  }
  const filter = get('#filter'), comment = get('#comment'), also = get('#also');
  comment.disabled = also.disabled = !d.editable;
  comment.value = d.comment;
  also.checked = d.cleanup;
  filter.checked = d.onlyChanges;
  filter.onchange = () => {
    renderTable(get('tbody'), d.fields, filter.checked);
    get('#nothing').hidden = filter.checked
      ? !!get('tbody tr:not(.identifier)')
      : !!get('tbody').rows.length;
  };
  filter.onchange();

  const score = get('#score'), reveal = get('#reveal');
  reveal.disabled = d.probability == null && d.weight == null;
  function showScores(visible) {
    score.hidden = !visible;
    reveal.setAttribute('aria-expanded', String(visible));
    set('#reveal span', reveal.disabled ? 'Unavailable' : visible ? 'Hide' : 'Show');
    set('#probability', visible ? (d.probability ?? 'Unavailable') : '');
    set('#weight', visible ? (d.weight ?? 'Unavailable') : '');
  }
  showScores(false);
  reveal.onclick = () => showScores(score.hidden);
  const dialog = get('dialog[aria-label="Keyboard shortcuts"]');
  get('#shortcuts').onclick = () => dialog.showModal();
  get('#close').onclick = () => dialog.close();
  let pending = false;
  function send(action, pairNumber = null, cluster = null) {
    if (pending) return;
    pending = true;
    setTriggerValue('action', {
      action, pairNumber, cluster, key: d.key, version: d.version,
      comment: comment.value, cleanup: also.checked, onlyChanges: filter.checked
    });
  }
  root.querySelectorAll('[data-action]').forEach(node => {
    node.onclick = () => send(node.dataset.action);
  });
  const links = get('#cluster-links');
  links.hidden = !d.clusters.length;
  links.replaceChildren();
  for (const {label, size, uncertain, partial} of d.clusters) {
    const row = document.createElement('div');
    const large = size > 2;
    row.className = large ? 'cluster-summary expanded' : 'cluster-summary';
    const canOpen = large || (partial && size === 2);
    const name = document.createElement(canOpen ? 'button' : 'span');
    name.textContent = (large ? 'View cluster ' : 'Cluster ') + label;
    if (canOpen) {
      name.onclick = () => send('cluster', null, label);
      if (!large) name.title = 'View the other record in this cluster';
    }
    const count = document.createElement('strong');
    count.className = 'cluster-size';
    if (large) {
      const icon = document.createElement('i');
      draw(icon, 'group');
      count.append(icon);
    }
    const unit = uncertain ? (size === 1 ? 'entry' : 'entries') : (size === 1 ? 'record' : 'records');
    count.append(size.toLocaleString() + ' ' + unit);
    row.append(name, count);
    if (large || uncertain) {
      const context = document.createElement('span');
      context.textContent = uncertain ? 'Check record IDs · distinct count uncertain' : 'Multiple potential matches';
      row.append(context);
    }
    links.append(row);
  }
  const jump = get('#jump-dialog'), destination = get('#destination');
  destination.max = d.total;
  set('#range', 'Pair number (1–' + d.total.toLocaleString() + ')' +
      (filtered ? ' · Within active filters' : ''));
  get('#jump').onclick = () => {
    destination.value = d.number;
    jump.showModal();
    destination.focus();
    destination.select();
  };
  get('#cancel-jump').onclick = () => jump.close();
  get('#jump-dialog form').onsubmit = event => {
    event.preventDefault();
    jump.close();
    send('go_to', destination.valueAsNumber);
  };
  const shortcuts = {
    '1':'match', '2':'non_match', '3':'needs_review', '4':'cleanup',
    arrowleft:'previous', arrowright:'next', s:'skip', n:'skip', u:'undo'
  };
  function keydown(e) {
    if (dialog.open || jump.open || document.querySelector('[role="dialog"]') || e.repeat ||
        e.ctrlKey || e.metaKey || e.altKey || e.isComposing || pending) return;
    const target = e.composedPath()[0];
    if (target === comment && e.key === 'Escape') comment.blur();
    if (target.isContentEditable || target.matches?.('textarea,select,input:not([type=checkbox])')) return;
    const key = e.key.toLowerCase();
    if (Object.hasOwn(shortcuts, key)) button(shortcuts[key]).click();
    else if (key === 'g') get('#jump').click();
    else if (key === 'c') comment.focus();
    else if (key === 'd') filter.click();
    else if (key === '?') dialog.showModal();
    else return;
    e.preventDefault();
  }
  // Streamlit may render again on the same component before unmounting it.
  // Only the current render should toggle the filter or trigger an action.
  const host = root.host ?? root;
  host.reviewKeys?.abort();
  const keys = new AbortController();
  host.reviewKeys = keys;
  document.addEventListener('keydown', keydown, {signal: keys.signal});
  return () => keys.abort();
}
