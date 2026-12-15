// An incomplete snapshot would make people appear to leave the office.
function validateSnapshot(data) {
  const observed = typeof data?.observed_at === 'string' ? Date.parse(data.observed_at) : NaN;
  if (!Number.isFinite(observed) || !Array.isArray(data.users) || data.tracked_count !== data.users.length) {
    throw new Error('invalid_presence_snapshot');
  }
  const ids = new Set();
  const counts = {online: 0, away: 0, offline: 0};
  for (const user of data.users) {
    if (!Number.isSafeInteger(user?.user_id) || user.user_id <= 0 || ids.has(user.user_id)
        || typeof user.status !== 'string' || !Object.hasOwn(counts, user.status)) {
      throw new Error('invalid_presence_user');
    }
    ids.add(user.user_id);
    counts[user.status]++;
  }
  for (const status of Object.keys(counts)) {
    if (data[status + '_count'] !== counts[status]) throw new Error('invalid_presence_count');
  }
  return observed;
}

export function createPresenceFeed({url, onData, onState, intervalMs = 15000, fetcher = fetch}) {
  let active = false;
  let unauthorized = false;
  let current = null;
  let timer;
  let delay = intervalMs;
  let lastObserved = -Infinity;

  async function read(signal) {
    const response = await fetcher(url, {
      signal, cache: 'no-store', redirect: 'manual', mode: 'same-origin', credentials: 'same-origin',
      headers: {Accept: 'application/json'},
    });
    // Browsers hide the Location of a manual redirect behind an opaque response.
    if (response.type === 'opaqueredirect' || response.redirected || [301, 302, 303, 307, 308, 401, 403].includes(response.status)
        || /\/login(?:[/?#]|$)/.test(response.url)) return null;
    if (!response.ok || !/^application\/json\b/i.test(response.headers.get('Content-Type'))) {
      throw new Error('presence_unavailable');
    }
    const data = await response.json();
    return {data, observed: validateSnapshot(data)};
  }

  async function poll(request) {
    const startedAt = Date.now();
    const {controller} = request;
    const {signal} = controller;
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
      const canceled = new Promise((_, reject) => {
        signal.addEventListener('abort', () => reject(signal.reason), {once: true});
      });
      const snapshot = await Promise.race([read(signal), canceled]);
      if (current !== request) return;
      if (!snapshot) {
        unauthorized = true;
        stop();
        onState('unauthorized');
        return;
      }
      if (snapshot.observed < lastObserved) throw new Error('stale_presence_snapshot');
      lastObserved = snapshot.observed;
      delay = intervalMs;
      onData(snapshot.data);
      if (current === request) onState('live');
    } catch {
      if (current !== request) return;
      delay = Math.min(delay * 2, Math.max(intervalMs, 30000));
      onState('offline');
    } finally {
      clearTimeout(timeout);
      // A paused request must never reschedule itself over a newer session.
      if (current === request) {
        current = null;
        // Measure the interval between starts, without running requests in parallel.
        const elapsed = Math.max(0, Date.now() - startedAt);
        timer = setTimeout(refresh, Math.max(0, delay - elapsed));
      }
    }
  }

  function refresh() {
    if (!active) return;
    if (current) return current.promise;
    clearTimeout(timer);
    const request = {controller: new AbortController()};
    current = request;
    request.promise = poll(request);
    return request.promise;
  }

  function start() {
    if (unauthorized || active) return current?.promise;
    active = true;
    delay = intervalMs;
    onState('connecting');
    return refresh();
  }

  function stop() {
    active = false;
    clearTimeout(timer);
    const pending = current;
    current = null;
    pending?.controller.abort();
  }

  return {start, stop, refresh};
}
