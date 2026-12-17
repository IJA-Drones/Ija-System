const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../app/static/js/suporte-interno.js"), "utf8");

test("a triagem exige uma nova escolha do card apenas ao concluir o chamado", () => {
  const status = Object.assign(new EventTarget(), { value: "em_analise", options: [], selectedOptions: [] });
  const fields = {
    status, categoria: new EventTarget(), estimativa_dias: new EventTarget(),
    responsavel_id: {}, resumo: {}, duplicado_de_id: {}, justificativa: {},
  };
  const choices = [{}, {}];
  const card = { querySelectorAll: () => choices };
  const triage = {
    elements: fields, dataset: { statusAtual: status.value },
    querySelector: selector => selector === '[data-sup-field="card"]' ? card : {},
  };
  const document = {
    getElementById: () => null,
    querySelector: selector => selector === "[data-sup-triagem]" ? triage : null,
  };
  vm.runInNewContext(source, { document });
  assert.ok(card.hidden && card.disabled);
  status.value = "concluido";
  status.dispatchEvent(new Event("change"));
  assert.ok(!card.hidden && !card.disabled && choices.every(choice => choice.required && !choice.checked));
  choices[0].checked = true;
  status.value = "em_andamento";
  status.dispatchEvent(new Event("change"));
  assert.ok(card.hidden && card.disabled && choices.every(choice => !choice.required && !choice.checked));
});

const changed = (perfil = "dev-1") => Response.json(
  { perfil, colunas: "Em revisão", progresso: "<progress></progress>", pendencias: { revisao: 1, encerrar: 0 } },
  { headers: { ETag: '"v2"' } },
);

function browser() {
  const element = () => Object.assign(new EventTarget(), {
    innerHTML: "Anterior",
    replaceChildren() { this.innerHTML = ""; },
  });
  const board = element(), progress = element(), notice = element();
  const counters = ["revisao", "encerrar"].map(key => ({
    dataset: { supContagemPendencia: key }, textContent: "0",
  }));
  const shortcuts = { querySelectorAll: () => counters };
  board.dataset = {
    revisao: "v1", perfil: "dev-1", pagina: "/quadro?minhas=1", atualizacoes: "/quadro/atualizacoes?minhas=1",
  };
  board.querySelector = selector => selector === "details[open]" && board.open;
  progress.querySelector = () => progress.innerHTML.includes("<progress");
  const document = new EventTarget(), window = new EventTarget();
  document.getElementById = () => null;
  document.querySelector = selector => ({
    "[data-sup-quadro]": board, "[data-sup-progresso]": progress,
    "[data-sup-aviso-quadro]": notice, ".sup-quadro-expandir": element(),
    "[data-sup-pendencias]": shortcuts,
  })[selector];
  window.location = { replace(url) { this.href = url; } };
  const timers = new Set();
  let request;
  vm.runInNewContext(source, {
    window, document, AbortController,
    setTimeout(fn, delay) {
      const timer = { fn, delay };
      timers.add(timer);
      return timer;
    },
    clearTimeout: timer => timers.delete(timer),
    fetch: (url, options) => new Promise(resolve => { request = { url, ...options, resolve }; }),
  });
  function poll(delay = 2000) {
    const timer = [...timers].find(item => item.delay === delay);
    assert.ok(timer, `expected poll in ${delay} ms`);
    timers.delete(timer);
    request = null;
    const done = timer.fn();
    const pending = request;
    assert.ok(pending);
    return { ...pending, reply(response) { pending.resolve(response); return done; } };
  }
  function hide(hidden) {
    document.hidden = hidden;
    document.dispatchEvent(new Event("visibilitychange"));
  }
  return { board, progress, notice, shortcuts, counters, window, timers, poll, hide };
}

test("a 304 keeps the board and a change updates the fragments, counts, and next ETag", async () => {
  const { board, progress, counters, poll } = browser();
  const first = poll();
  assert.equal(first.url, board.dataset.atualizacoes);
  assert.equal(first.headers["If-None-Match"], '"v1"');
  await first.reply(new Response(null, { status: 304 }));
  assert.equal(board.innerHTML, "Anterior");
  assert.deepEqual(counters.map(counter => counter.textContent), ["0", "0"]);
  const next = poll();
  assert.equal(next.headers["If-None-Match"], '"v1"');
  await next.reply(changed());
  assert.equal(board.innerHTML, "Em revisão");
  assert.equal(progress.hidden, false);
  assert.equal(progress.innerHTML, "<progress></progress>");
  assert.deepEqual(counters.map(counter => counter.textContent), ["1", "0"]);
  const last = poll();
  assert.equal(last.headers["If-None-Match"], '"v2"');
  await last.reply(new Response(null, { status: 304 }));
});

test("hiding the tab cancels the request and a late response cannot undo a fresh snapshot", async () => {
  const { board, hide, poll, timers } = browser();
  const stale = poll();
  hide(true);
  assert.ok(stale.signal.aborted);
  hide(false);
  await poll(0).reply(changed());
  await stale.reply(changed("other-user"));
  assert.equal(board.innerHTML, "Em revisão");
  assert.equal(timers.size, 1);
  hide(true);
  assert.equal(timers.size, 0);
});

test("opening a card menu during a request defers changes without consuming the new ETag", async () => {
  const { board, poll, timers } = browser();
  const first = poll();
  board.open = true;
  await first.reply(changed());
  assert.equal(board.innerHTML, "Anterior");
  assert.equal(timers.size, 0);
  board.open = false;
  board.dispatchEvent(new Event("toggle"));
  const next = poll(0);
  assert.equal(next.headers["If-None-Match"], '"v1"');
  await next.reply(changed());
  assert.equal(board.innerHTML, "Em revisão");
});

test("a changed session or denied access clears private content and stops polling", async () => {
  for (const response of [changed("other-user"), new Response(null, { status: 403 }), { type: "opaqueredirect" }]) {
    const { board, progress, shortcuts, poll, window, timers } = browser();
    await poll().reply(response);
    assert.equal(board.innerHTML, "");
    assert.equal(progress.innerHTML, "");
    assert.equal(shortcuts.hidden, true);
    assert.equal(window.location.href, board.dataset.pagina);
    assert.equal(timers.size, 0);
  }
});

test("a temporary failure preserves cards and backs off until recovery", async () => {
  const { board, notice, poll } = browser();
  await poll().reply(new Response(null, { status: 503 }));
  assert.equal(board.innerHTML, "Anterior");
  assert.equal(notice.hidden, false);
  await poll(4000).reply(changed());
  assert.equal(notice.hidden, true);
  assert.equal(board.innerHTML, "Em revisão");
  await poll().reply(new Response(null, { status: 304 }));
});
