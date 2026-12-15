const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../app/static/js/login-reformulada.js'), 'utf8');

function login(fetchReply) {
  const elements = new Map();
  function element(selector) {
    if (!elements.has(selector)) {
      elements.set(selector, {
        dataset: {}, listeners: {}, textContent: '', value: '',
        addEventListener(name, fn) { this.listeners[name] = fn; },
        querySelector: element, getContext: () => null, focus() {}, setAttribute() {}, removeAttribute() {},
      });
    }
    return elements.get(selector);
  }
  const form = element('[data-chat-form]');
  const input = element('[data-chat-input]');
  const window = element('window');
  form.action = '/login/azul';
  form.dataset.csrfToken = 'page-token';
  element('[data-password]').value = 'private-field-sentinel';
  const requests = [];
  async function fetch(url, options) {
    assert.equal(url, '/login/azul');
    assert.equal(options.headers['X-CSRFToken'], 'page-token');
    requests.push(JSON.parse(options.body));
    const data = await fetchReply(options.signal);
    return {ok: true, json: async () => data};
  }
  vm.runInNewContext(script, {document: {getElementById: element}, window, fetch, AbortController, setTimeout, clearTimeout});
  return {
    element, requests, window,
    ask(question) {
      input.value = question;
      return form.listeners.submit({preventDefault() {}});
    },
  };
}

test('follow-ups send only public topics and leave no context after refusal, clear or navigation', async () => {
  const allowed = {answer: 'Orientação pública', topics: ['cidadao'], mode: 'ia'};
  const replies = [allowed, {answer: 'Apenas assuntos públicos', topics: [], mode: 'escopo'}, allowed, allowed, allowed];
  const ui = login(() => replies.shift());
  await ui.ask('Onde entro?');
  await ui.ask('E depois?');
  await ui.ask('Outra dúvida');
  ui.element('[data-chat-clear]').listeners.click();
  await ui.ask('Começar de novo');
  ui.window.listeners.pagehide();
  await ui.ask('Nova visita');
  assert.deepEqual(ui.requests, [
    {message: 'Onde entro?'}, {message: 'E depois?', previous_topics: ['cidadao']},
    {message: 'Outra dúvida'}, {message: 'Começar de novo'}, {message: 'Nova visita'},
  ]);
  assert.equal(ui.element('[data-chat-send]').disabled, false);
});

test('clearing a pending reply prevents its text or topics from reappearing', async () => {
  let finish;
  let signal;
  const ui = login(requestSignal => {
    signal = requestSignal;
    return new Promise(resolve => { finish = resolve; });
  });
  const pending = ui.ask('Como funciona?');
  assert.equal(ui.element('[data-chat-send]').disabled, true);
  ui.element('[data-chat-clear]').listeners.click();
  assert.equal(signal.aborted, true);
  finish({answer: 'Resposta já descartada', topics: ['empresa'], mode: 'ia'});
  await pending;
  assert.equal(ui.element('[data-chat-answer]').textContent, '');
  assert.equal(ui.element('[data-chat-clear]').hidden, true);
  assert.equal(ui.element('[data-chat-send]').disabled, false);
});

test('network errors preserve the pending question for a retry and reset the answer scroll', async () => {
  let attempts = 0;
  const ui = login(() => {
    if (++attempts === 1) throw new Error('network');
    return { answer: 'Resposta pública', topics: ['empresa'], mode: 'ia' };
  });
  const answer = ui.element('[data-chat-answer]');
  answer.scrollTop = 120;
  await ui.ask('O que faz a empresa?');
  assert.equal(answer.scrollTop, 0);
  assert.equal(ui.element('[data-chat-send]').disabled, false);
  assert.equal(ui.element('[data-chat-input]').value, 'O que faz a empresa?');
  await ui.ask(ui.element('[data-chat-input]').value);
  assert.equal(answer.textContent, 'Resposta pública');
  assert.equal(ui.element('[data-chat-input]').value, '');
});
