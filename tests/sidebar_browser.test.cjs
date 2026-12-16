const assert = require('node:assert/strict');
const test = require('node:test');
const { matches, searchIndex, shortcuts, resultKeys, defaultLayout, orderedKeys, moveItem } =
  require('../app/static/js/sidebar.js');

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

test('cada perfil começa na sua própria sequência, sem agrupamento ou atalhos automáticos', () => {
  const initial = defaultLayout();
  assert.deepEqual(initial, { agrupar: false, mostrar_frequentes: false, ordem: [] });
  for (const keys of [
    ['guia-pratico', 'treinamentos', 'dashboard', 'menuManutencao', 'agenda'],
    ['guia-pratico', 'treinamentos', 'ortomosaicos'],
    ['treinamentos', 'dashboard', 'menuComercialAgro'],
  ]) {
    assert.deepEqual(orderedKeys(new Set(keys), initial.ordem), keys);
  }
});

test('a edição não modifica o padrão, não cria itens e respeita os limites', () => {
  const menu = new Set(['guia-pratico', 'agenda', 'menuPilotos']);
  const original = defaultLayout().ordem;
  const first = moveItem(menu, original, 'agenda', -1);
  assert.deepEqual(first, ['agenda', 'guia-pratico', 'menuPilotos']);
  assert.deepEqual(original, []);
  assert.equal(moveItem(menu, first, 'agenda', -1), first);
  assert.equal(moveItem(menu, first, 'menuPilotos', 1), first);
  assert.equal(moveItem(menu, first, 'relatorios', -1), first);
  assert.deepEqual(orderedKeys(new Set(['guia-pratico', 'mapas']), first), ['guia-pratico', 'mapas']);
});

test('lista e grupos conservam as respectivas ordens ao alternar e após revogar um acesso', () => {
  const menu = new Set(['agenda', 'mapas', 'relatorios']);
  const groups = new Set(['grupo.operacao', 'grupo.territorio']);
  const first = moveItem(menu, [], 'relatorios', -1);
  const both = moveItem(groups, first, 'grupo.territorio', -1);
  const next = moveItem(new Set(['agenda', 'mapas']), both, 'mapas', -1);
  assert.deepEqual(orderedKeys(menu, next), ['mapas', 'relatorios', 'agenda']);
  assert.deepEqual(orderedKeys(groups, next), ['grupo.territorio', 'grupo.operacao']);
});
