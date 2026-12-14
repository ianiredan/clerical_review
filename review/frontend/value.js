// Both review screens receive edit ranges indexed by Unicode code point.
function renderValue(cell, text, edits, offset) {
  if (text === null) {
    cell.classList.add('blank');
    cell.textContent = '—';
    cell.setAttribute('aria-label', 'Missing');
    return;
  }
  const chars = Array.from(text);
  let cursor = 0;
  for (const edit of edits) {
    const start = edit[offset], end = edit[offset + 1];
    cell.append(chars.slice(cursor, start).join(''));
    const mark = document.createElement('mark');
    mark.textContent = chars.slice(start, end).join('');
    cell.append(mark);
    cursor = end;
  }
  cell.append(chars.slice(cursor).join(''));
}
