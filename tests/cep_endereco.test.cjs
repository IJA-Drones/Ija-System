const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('app/static/js/cep-endereco.js', 'utf8');
const cadastro = fs.readFileSync('app/templates/cadastro.html', 'utf8');
const geo = fs.readFileSync('app/templates/consultar_endereco_geolocalizacao.html', 'utf8');
const result = {ok: true, cep: '01001000', logradouro: 'Praça da Sé', cidade: 'São Paulo', bairro: 'Sé', uf: 'SP'};
const reply = (data, status = 200) => ({ok: status === 200, status, json: async () => data});

function setup(template, fetch) {
  const fields = {};
  for (const [id, value] of Object.entries({
    endereco: 'Praça   da Sé', logradouro: 'Praça   da Sé', cidade: 'São Paulo',
    uf: 'sp', bairro: 'Se', numero: '100', cep: '01234-500',
    'btnBuscarCepEndereco': '', 'cep-endereco-status': '', 'cep-error': '',
  })) {
    fields[id] = {value, innerHTML: 'Descobrir CEP', disabled: false, textContent: '',
      classList: {add() {}, remove() {}, toggle() {}}, focus() {},
      addEventListener(type, callback) {
        const previous = this[type];
        this[type] = () => { previous?.(); return callback.call(this); };
      }};
  }
  const calls = [];
  let geocodes = 0;
  const context = vm.createContext({
    window: {}, document: {getElementById(id) { return fields[id]; }},
    fetch: async (...args) => { calls.push(args); return fetch(...args); },
    cepInput: fields.cep, enderecoInput: fields.endereco, bairroInput: fields.bairro,
    cidadeInput: fields.cidade, ufInput: fields.uf, numeroInput: fields.numero,
    limparLatLng() {}, agendarGeocode() {}, consultarGeocode() { geocodes++; },
  });
  vm.runInContext(source, context);
  const start = template === cadastro ? template.indexOf('if (cepInput) {') : template.indexOf('window.initCepPorEndereco');
  const end = template.indexOf('\n    });', template.indexOf('window.initCepPorEndereco'));
  const js = template.slice(start, end + 8)
      .replace("{{ url_for('main.api_cep_by_address') }}", '/api/cep/busca-endereco');
  vm.runInContext(js, context);
  return {fields, calls, geocodes: () => geocodes, btn: fields.btnBuscarCepEndereco,
          message: () => fields['cep-endereco-status'].textContent};
}

for (const [name, template] of [['cadastro', cadastro], ['geolocalização', geo]]) {
  test(name + ' consulta uma vez, preenche e usa a resposta só na tela correta', async () => {
    const app = setup(template, () => reply(result));
    await Promise.all([app.btn.click(), app.btn.click()]);
    assert.equal(app.calls.length, 1);
    const [url, options] = app.calls[0];
    assert.equal(url, '/api/cep/busca-endereco');
    assert.equal(options.method, 'POST');
    assert.equal(JSON.parse(options.body).logradouro, 'Praça da Sé');
    assert.equal(app.fields.cep.value, '01001-000');
    assert.equal(app.fields.bairro.value, template === geo ? 'Sé' : 'Se');
    assert.equal(app.geocodes(), template === geo ? 1 : 0);
    assert.equal(app.btn.disabled, false);
  });

  test(name + ' preserva os dados e mostra a orientação quando a consulta vem vazia ou falha', async () => {
    for (const [fetch, message] of [
      [() => reply({ok: false, matches: 0, error: 'Nenhum CEP encontrado.'}), /Nenhum CEP/],
      [() => reply({ok: false, error: 'Sem resultados'}, 404), /Sem resultados/],
      [() => reply({}, 502), /indisponível/],
      [() => { throw new Error('network'); }, /indisponível/],
      [() => reply({}, 401), /sessão/],
      [() => reply({...result, cep: ''}), /indisponível/],
    ]) {
      const app = setup(template, fetch);
      await app.btn.click();
      assert.equal(app.fields.cep.value, '01234-500');
      assert.equal(app.fields.bairro.value, 'Se');
      assert.equal(app.geocodes(), 0);
      assert.equal(app.btn.disabled, false);
      assert.match(app.message(), message);
    }
  });
}

test('validação local bloqueia pesquisa incompleta sem chamar o servidor', async () => {
  const app = setup(cadastro, () => reply(result));
  app.fields.endereco.value = 'Se';
  await app.btn.click();
  assert.match(app.message(), /3 caracteres/);
  assert.equal(app.calls.length, 0);
});

test('resposta tardia não sobrescreve a edição do usuário', async () => {
  const app = setup(geo, () => reply(result));
  const pending = app.btn.click();
  app.fields.cidade.value = 'Outra';
  await pending;
  assert.equal(app.fields.cep.value, '01234-500');
  assert.equal(app.fields.cidade.value, 'Outra');
  assert.equal(app.geocodes(), 0);
});

test('digitar o CEP manualmente em caso de falha mantém o endereço preenchido', async () => {
  const app = setup(cadastro, () => reply({}, 502));
  app.fields.cep.input();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(app.calls.length, 1);
  assert.equal(app.fields.endereco.value, 'Praça   da Sé');
  assert.equal(app.fields.cidade.value, 'São Paulo');
  assert.equal(app.fields.cep.disabled, false);
});
