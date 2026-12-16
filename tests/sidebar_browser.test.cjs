const assert = require('node:assert/strict');
const test = require('node:test');
const { matches, searchIndex, shortcuts, resultKeys } = require('../app/static/js/sidebar.js');

test('busca combina palavras do grupo e do item em qualquer ordem e sem acentos', () => {
  const index = searchIndex('Manutenção · Histórico de OS', 'Frota e materiais');
  for (const query of ['historico', 'FROTA manutenção', 'os  MANUT', 'servico', '']) {
    assert.ok(matches(index, query), query);
  }
  assert.equal(matches(index, 'histórico de agenda'), false);
});

test('a busca reconhece nomes de telas sem confundir mapas e relatórios', () => {
  const maps = searchIndex('Mapas', 'Território');
  assert.ok(matches(maps, 'inteligencia geografica'));
  assert.ok(matches(maps, 'territorio'));
  assert.equal(matches(maps, 'relatorio'), false);
  assert.ok(matches(searchIndex('Geolocalização', 'Território'), 'endereco'));
});

test('favoritos preservam a ordem e os mais acessados usam as três primeiras opções disponíveis', () => {
  const data = {
    favoritos: ['mapas', 'revogado', 'agenda', 'mapas'],
    frequentes: ['revogado', 'agenda', 'equipes', 'equipes', 'mapas', 'os', 'frota', 'relatorios'],
  };
  const eligible = new Set(['agenda', 'mapas', 'os', 'frota', 'relatorios', 'equipes']);
  assert.deepEqual(shortcuts(data, eligible), {
    favorites: ['mapas', 'agenda'], frequent: ['equipes', 'os', 'frota'],
  });
  eligible.delete('os');
  assert.deepEqual(shortcuts(data, eligible).frequent, ['equipes', 'frota', 'relatorios']);
});

test('as preferências salvas nunca criam destinos ausentes do menu atual', () => {
  const data = { favoritos: ['usuarios', '/admin'], frequentes: ['mapas', 'dashboard'] };
  assert.deepEqual(shortcuts(data, new Set(['agenda'])), { favorites: [], frequent: [] });
});

test('Enter prioriza o nome exato e o editor inicia pelos favoritos na ordem escolhida', () => {
  const labels = ['Manutenção · Histórico de OS', 'Histórico OS', 'Mapas', 'Agenda'];
  const items = new Map(labels.map(label => [label, { label, index: searchIndex(label, '') }]));
  assert.deepEqual(resultKeys(items, 'historico os'), ['Histórico OS', 'Manutenção · Histórico de OS']);
  const selected = new Map([['Mapas', 0], ['Agenda', 1]]);
  assert.deepEqual(resultKeys(items, '', selected), ['Mapas', 'Agenda', 'Histórico OS', 'Manutenção · Histórico de OS']);
});
