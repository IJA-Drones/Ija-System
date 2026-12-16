const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../app/static/js/quadro-avisos.js"), "utf8");
const snapshot = (id, usuario = 1) => ({
  usuario, total: id ? 1 : 0,
  ultimo: id ? { id, titulo: "Revisão", mensagem: "Tarefa " + id, url: `/notificacoes/${id}/ler` } : null,
});

function browser({ initial = snapshot(0), others = 0, storage = new Map(), hidden = false, board = false } = {}) {
  const document = new EventTarget(), box = new EventTarget(), close = new EventTarget();
  const link = {}, title = {}, message = {}, pending = {};
  const menu = {
    setAttribute(name, value) { this[name] = value; },
    closest: () => null,
    querySelector() { return this.badge; },
    append(badge) { this.badge = badge; badge.remove = () => delete this.badge; },
  };
  box.hidden = true;
  box.matches = () => false;
  box.querySelector = selector => ({
    button: close, "[data-quadro-abrir]": link, "[data-quadro-titulo]": title, "[data-quadro-mensagem]": message,
  })[selector];
  document.hidden = hidden;
  document.getElementById = () => ({
    textContent: JSON.stringify(initial),
    dataset: { notificacoes: String(others + initial.total), url: "/suporte-interno/quadro/avisos" },
  });
  document.createElement = () => ({});
  document.querySelectorAll = () => [menu];
  document.querySelector = selector => ({
    "[data-quadro-aviso]": box, "[data-quadro-pendentes]": pending, "[data-sup-quadro]": board,
  })[selector];
  const timers = new Set(), requests = [];
  let response;
  vm.runInNewContext(source, {
    document, window: new EventTarget(), navigator: {}, AbortController,
    localStorage: { getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value) },
    setTimeout(fn, delay) {
      const timer = { fn, delay };
      timers.add(timer);
      return timer;
    },
    clearTimeout: timer => timers.delete(timer),
    fetch: async url => { requests.push(url); return response; },
  });
  function poll(data, delay = 8000) {
    const timer = [...timers].find(item => item.delay === delay);
    assert.ok(timer, `expected poll in ${delay} ms`);
    timers.delete(timer);
    response = Response.json(data);
    return timer.fn();
  }
  return { document, box, close, link, title, message, pending, menu, requests, timers, poll };
}

test("closing the notice leaves it unread and keeps unrelated notifications in the counter", async () => {
  const page = browser({ initial: snapshot(7), others: 1 });
  assert.equal(page.box.hidden, false);
  assert.equal(page.title.textContent, "Revisão");
  assert.equal(page.message.textContent, "Tarefa 7");
  assert.equal(page.link.href, "/notificacoes/7/ler");
  page.close.dispatchEvent(new Event("click"));
  assert.equal(page.box.hidden, true);
  assert.deepEqual(page.requests, []);
  assert.equal(page.pending.textContent, 1);
  assert.equal(page.menu.badge.textContent, 2);
  await page.poll(snapshot(0));
  assert.equal(page.pending.hidden, true);
  assert.equal(page.menu.badge.textContent, 1);
  assert.equal(page.menu["aria-label"], "Notificações (1 não lida)");
});

test("another tab shares only the latest ID and suppresses duplicate notices per user", () => {
  const storage = new Map();
  const open = user => browser({ storage, initial: snapshot(8, user) });
  assert.equal(open(1).box.hidden, false);
  assert.deepEqual([...storage.values()], ["8"]);
  const second = open(1);
  assert.equal(second.box.hidden, true);
  assert.equal(second.pending.textContent, 1);
  assert.equal(open(2).box.hidden, false);
});

test("the board refreshes on a new ID even when the count stays at one", async () => {
  const page = browser({ initial: snapshot(7), board: true });
  const signal = detail => page.document.dispatchEvent(Object.assign(new Event("ija:quadro-avisos"), { detail }));
  signal("1:7");
  assert.ok([...page.timers].every(timer => timer.delay === 10000));
  signal("1:8");
  await page.poll(snapshot(8), 0);
  assert.equal(page.link.href, "/notificacoes/8/ler");
  assert.equal(page.box.hidden, false);
  signal("0:0");
  await page.poll(snapshot(0), 0);
  assert.equal(page.box.hidden, true);
  assert.equal(page.menu.badge, undefined);
});

test("a hidden tab waits for a fresh snapshot and stops when the session changes", async () => {
  const page = browser({ hidden: true, initial: snapshot(5) });
  assert.equal(page.box.hidden, true);
  assert.equal(page.timers.size, 0);
  page.document.hidden = false;
  page.document.dispatchEvent(new Event("visibilitychange"));
  await page.poll(snapshot(6), 0);
  assert.equal(page.message.textContent, "Tarefa 6");
  await page.poll(snapshot(7, 2));
  assert.equal(page.box.hidden, true);
  assert.notEqual(page.message.textContent, "Tarefa 7");
  assert.equal(page.timers.size, 0);
});
