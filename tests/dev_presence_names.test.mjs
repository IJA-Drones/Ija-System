import assert from 'node:assert/strict';
import test from 'node:test';
import { presenceNames } from '../app/static/js/dev-presence-names.js';

test('the roster uses the registered name and the map uses the given name', () => {
  for (const [rawName, profile] of [
    ['Dev Ana Souza', 'dev'], ['Piloto - Ana Souza', 'piloto'],
    ['SUPERVISORA DE VEÍCULOS Ana Souza', 'sup_veiculos'],
    ['Agente de endemias Ana Souza', 'agente_endemias'], [' Ana  Souza ', 'admin'],
  ]) {
    assert.deepEqual(presenceNames(rawName, profile, 'ana.s', 3), {name:'Ana Souza', label:'Ana'});
  }
  assert.equal(presenceNames('Devanir Silva', 'dev', 'ds', 4).label, 'Devanir');
});

test('the office identifies the unit or team behind a shared account', () => {
  assert.deepEqual(presenceNames('Operacional - UVIS Vila Nova', 'equipe_uvis', 'setor', 5),
    {name:'UVIS Vila Nova', label:'Vila Nova'});
  assert.equal(presenceNames('Prefeitura de São Pedro', 'uvis', 'pref', 2).label, 'São Pedro');
  assert.equal(presenceNames('Ploa 07', 'equipe_oceano', 'ploa.07', 7).label, 'Ploa 07');
  assert.equal(presenceNames('Coordenador Norte', 'regional', 'regiao', 9).label, 'Norte');
  assert.equal(presenceNames('Gestor de TI e Sistemas', 'gestor_ti', 'ti', 10).label, 'TI e Sistemas');
  assert.equal(presenceNames('COVISA', 'covisa', 'covisa', 12).label, 'COVISA');
});

test('a missing personal name does not turn a technical role into a person', () => {
  assert.equal(presenceNames('Piloto', 'piloto', 'ana.souza', 1).label, 'ana.souza');
  assert.equal(presenceNames('ADMIN', 'admin', 'admin', 2).label, 'Conta 2');
  assert.equal(presenceNames('Usuário Financeiro', 'financeiro', 'Simulação 012', 12).label, 'Conta 12');
  assert.equal(presenceNames(' ', 'dev', '', 4).label, 'Conta 4');
});
