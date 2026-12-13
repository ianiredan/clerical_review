export default function({setStateValue, parentElement, data}) {
  if (data?.ticket) {
    try {
      sessionStorage.setItem('pairwise.resume:' + location.pathname, data.ticket);
    } catch { /* The user can still sign in without tab storage. */ }
    return;
  }
  const host = parentElement.host ?? parentElement;
  if (host.readTicket) return;
  host.readTicket = true;
  let ticket = '';
  try {
    // A newly opened tab can inherit a copy of its opener's sessionStorage.
    const key = 'pairwise.resume:' + location.pathname;
    if (performance.getEntriesByType('navigation')[0]?.type === 'reload') {
      ticket = sessionStorage.getItem(key) || '';
    }
    sessionStorage.removeItem(key);
  } catch { /* Storage blocked. The regular sign-in form remains available. */ }
  setStateValue('ticket', ticket);
}
