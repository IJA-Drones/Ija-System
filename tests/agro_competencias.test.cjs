const assert = require('node:assert/strict');
const fs = require('node:fs');
const test = require('node:test');
const vm = require('node:vm');

const script = fs.readFileSync('app/static/js/agro-competencias.js', 'utf8');

function page(modo = 'novo', {responder, confirmar} = {}) {
  const alerts = [];
  const checks = [];
  const fields = ['2026-11-15', '2026-12-01'].map(value => ({
    value, dataset: {original: value}, parentElement: {querySelector: () => ({textContent: 'Emissão'})}, focus() {}
  }));
  const state = {competencias: {'2026-11': false, '2026-12': true}, accepted: true, saved: 0};
  const saveButton = {disabled: false, hasAttribute: () => false};
  const form = {
    dataset: {modo, competenciasUrl: '/consultar?empresa=exemplo'},
    elements: {confirmar_lancamento_retroativo: {value: ''}},
    querySelectorAll: () => fields,
    addEventListener(_, listener) { this.listener = listener; },
    requestSubmit(submitter) {
      const event = {submitter, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }};
      this.listener(event);
      if (!event.defaultPrevented) state.saved++;
    }
  };
  vm.runInNewContext(script, {
    document: {querySelector: () => form}, URL, queueMicrotask,
    window: {location: {href: 'https://example.com/form'}, showLoadingState: button => {button.disabled = true;}},
    fetch: async (url, options) => {
      checks.push({url, options});
      if (responder) return responder(state);
      return {ok: true, json: async () => ({hoje: '2026-12-03', competencias: state.competencias})};
    },
    Swal: {fire: async message => {
      alerts.push(message);
      return confirmar ? confirmar(message) : {isConfirmed: state.accepted};
    }}
  });
  return {fields, checks, alerts, state, saveButton, confirmation: form.elements.confirmar_lancamento_retroativo,
          save: () => form.listener({submitter: saveButton, preventDefault() { this.defaultPrevented = true; }})};
}

test('um formulário aberto reconhece desbloqueio posterior e só envia depois de confirmar', async () => {
  const p = page();
  await p.save();
  assert.equal(p.alerts.at(-1).title, 'Data bloqueada');
  assert.equal(p.state.saved, 0);
  assert.equal(p.saveButton.disabled, false);
  p.state.competencias['2026-11'] = true;
  p.state.accepted = false;
  await p.save();
  assert.equal(p.alerts.at(-1).title, 'Lançamento retroativo detectado');
  assert.equal(p.state.saved, 0);
  assert.equal(p.saveButton.disabled, false);
  p.state.accepted = true;
  await p.save();
  assert.equal(p.confirmation.value, '1');
  assert.equal(p.state.saved, 1);
  assert.equal(p.saveButton.disabled, true);
  assert.equal(p.checks.length, 3);
  assert.equal(p.checks[0].url.searchParams.get('empresa'), 'exemplo');
  assert.deepEqual(p.checks[0].url.searchParams.getAll('mes'), ['2026-11', '2026-12']);
  assert.equal(p.checks[0].options.cache, 'no-store');
  assert.deepEqual(p.fields.map(field => field.value), ['2026-11-15', '2026-12-01']);
});

test('um dia anterior do mês atual pede confirmação e o dia atual segue normalmente', async () => {
  const p = page();
  p.fields[0].value = '';
  await p.save();
  assert.equal(p.alerts.at(-1).title, 'Lançamento retroativo detectado');
  assert.equal(p.state.saved, 1);
  p.fields[1].value = '2026-12-03';
  await p.save();
  assert.equal(p.alerts.length, 1);
  assert.equal(p.confirmation.value, '');
  assert.equal(p.state.saved, 2);
});

test('na edição a comparação usa a data gravada inclusive após um erro no formulário', async () => {
  const p = page('editar');
  await p.save();
  assert.equal(p.checks.length, 0);
  p.fields[1].value = '2026-12-02';
  await p.save();
  assert.equal(p.alerts.at(-1).title, 'Lançamento retroativo detectado');
  assert.equal(p.confirmation.value, '1');
  assert.equal(p.state.saved, 1);
});


test('falha de conexão permite salvar o mesmo formulário quando o serviço volta', async () => {
  let disponivel = false;
  const p = page('novo', {responder: async () => {
    if (!disponivel) throw new Error('Sem conexão');
    return {ok: true, json: async () => ({hoje: '2026-12-03', competencias: {'2026-11': true, '2026-12': true}})};
  }});
  await p.save();
  assert.equal(p.alerts.at(-1).title, 'Não foi possível consultar as competências');
  assert.equal(p.state.saved, 0);
  assert.equal(p.confirmation.value, '');
  assert.equal(p.saveButton.disabled, false);
  disponivel = true;
  await p.save();
  assert.equal(p.state.saved, 1);
  assert.equal(p.confirmation.value, '1');
});

test('clique duplo durante a consulta dispara apenas um envio e um alerta', async () => {
  let responderConsulta;
  const p = page('novo', {responder: () => new Promise(resolve => { responderConsulta = resolve; })});
  const primeiroEnvio = p.save();
  await p.save();
  assert.equal(p.checks.length, 1);
  assert.equal(p.state.saved, 0);
  responderConsulta({ok: true, json: async () => ({hoje: '2026-12-03', competencias: {'2026-11': true, '2026-12': true}})});
  await primeiroEnvio;
  assert.equal(p.alerts.length, 1);
  assert.equal(p.state.saved, 1);
});

test('alterar a data enquanto o alerta está aberto invalida a confirmação e reconsulta o mês', async () => {
  let responderAlerta;
  const p = page('novo', {confirmar: message => message.showCancelButton
    ? new Promise(resolve => { responderAlerta = resolve; })
    : {isConfirmed: true}});
  p.state.competencias['2026-11'] = true;
  p.fields[1].disabled = true;
  const primeiroEnvio = p.save();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(p.checks[0].url.searchParams.getAll('mes'), ['2026-11']);
  p.fields[0].value = '2026-10-30';
  responderAlerta({isConfirmed: true});
  await primeiroEnvio;
  assert.equal(p.state.saved, 0);
  assert.equal(p.confirmation.value, '');
  await p.save();
  assert.equal(p.alerts.at(-1).title, 'Data bloqueada');
  assert.match(p.alerts.at(-1).text, /30\/10\/2026/);
  assert.equal(p.state.saved, 0);
});

test('na virada do ano o aviso usa o dia informado pelo servidor', async () => {
  let hoje = '2026-12-31';
  const p = page('novo', {responder: async () => ({
    ok: true, json: async () => ({hoje, competencias: {'2026-12': hoje === '2026-12-31', '2027-01': true}})
  })});
  p.fields[0].value = '2026-12-31';
  p.fields[1].value = '2027-01-01';
  await p.save();
  assert.equal(p.alerts.length, 0);
  assert.equal(p.confirmation.value, '');
  hoje = '2027-01-01';
  await p.save();
  assert.equal(p.alerts.at(-1).title, 'Data bloqueada');
  assert.match(p.alerts.at(-1).text, /31\/12\/2026/);
  assert.doesNotMatch(p.alerts.at(-1).text, /01\/01\/2027/);
  assert.equal(p.state.saved, 1);
});
