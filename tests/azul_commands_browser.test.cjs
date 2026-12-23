const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync('app/static/js/azul-commands.js','utf8');

function setup(controls,run) {
  const events = {}, timers = new Set(), plans=[];
  function on(name,fn) {events[name]=fn;}
  const root = {dataset:{actionPage:'estoque_novo',agentId:'azul',voiceState:'waiting'},addEventListener:on,
    azulActions:{catalog:()=>controls,clear(){},execute(plan){
      plans.push(JSON.parse(JSON.stringify(plan)));
      return run?.(plan) || {ok:true,message:'Feito.'};
    }}};
  const window={addEventListener:on,location:{href:'https://sistema.test/estoque'}};
  vm.runInNewContext(source,{document:{querySelectorAll:()=>[root]},window,
    setTimeout(fn){timers.add(fn);return fn;},clearTimeout(fn){timers.delete(fn);}});
  return {events,timers,plans,window,root,ask:root.azulCommands.handle};
}
const stock = [
  {kind:'button',label:'Nova peça', id:'new'},
  {kind:'filter',label:'Filtrar',id:'apply'},
  {kind:'field',label:'Buscar peça ou modelo',id:'search',type:'search',filter:true},
  {kind:'select',label:'Status',id:'status',options:['Todos os status','Disponível','Reservada','Indisponível'],filter:true},
  {kind:'field',label:'Prateleira / local',id:'local',type:'text',filter:true},
  {kind:'button',label:'Limpar filtros',id:'clear'}
];
const form = [
  {kind:'field',label:'Modelo da peça',id:'model',type:'text'},
  {kind:'field',label:'Quantidade',id:'qty',type:'number'},
  {kind:'field',label:'Observações',id:'note',type:'textarea'},
  {kind:'check',label:'DJI T30',id:'check'},
];
test('spoken filters use exact, unique labels or options and distinguish selecting from applying',()=>{
  const {ask,plans}=setup(stock);
  for (const [phrase,plan] of [
    ['Azul, filtre o estoque por status reservada.',{id:'status',value:'Reservada',apply:true}],
    ['É... Azul, eu quero que você filtre por status reservada.',{id:'status',value:'Reservada',apply:true}],
    ['Ah, Azul, consegue clicar em Filtrar?',{id:'apply'}],
    ['Filtre apenas as peças disponíveis',{id:'status',value:'Disponível',apply:true}],
    ['Aplica o filtro de status indisponível',{id:'status',value:'Indisponível',apply:true}],
    ['Aplique um filtro por prateleira A2',{id:'local',value:'A2',apply:true}],
    ['Selecione a opção Reservada',{id:'status',value:'Reservada'}],
    ['Pesquise por Hélice DJI',{id:'search',value:'Hélice DJI',apply:true}],
    ['Clique em Nova peça',{id:'new'}],
    ['Azul, pode clicar no botão Filtrar?',{id:'apply'}],
    ['Aplique os filtros',{id:'apply'}],
    ['Limpa os filtros',{id:'clear'}]
  ]) {
    const before=plans.length;
    ask(phrase);
    assert.equal(plans.length,before+1,phrase);
    assert.deepEqual(plans.at(-1),plan,phrase);
  }
});

test('fills preserve punctuation, accents and case, accept spoken numbers and never submit',()=>{
  const {ask,plans}=setup(form);
  for (const [phrase,plan] of [
    ['Azul, preencha o campo modelo da peça com Hélice DJI T-30.',{id:'model',value:'Hélice DJI T-30'}],
    ['Ah, eu quero que você preencha observações com É a Hélice A1',{id:'note',value:'É a Hélice A1'}],
    ['Coloque três em quantidade',{id:'qty',value:'3'}],
    ['Preencha quantidade com vinte e cinco',{id:'qty',value:'25'}],
    ['Põe 12 no campo quantidade',{id:'qty',value:'12'}],
    ['Escreva em observações',{id:'note',value:'Lote 22, com avaria'}],
    ['Marque o modelo DJI T30',{id:'check',value:'true'}],
    ['Desmarque DJI T30',{id:'check',value:'false'}]
  ]) {
    const before=plans.length;
    const outcome=ask(phrase);
    if (phrase==='Escreva em observações') {
      assert.equal(outcome.code,'value');
      ask('Lote 22, com avaria');
    }
    assert.equal(plans.length,before+1,phrase);
    assert.deepEqual(plans.at(-1),plan,phrase);
  }
});

test('hesitations on commands never strip a dictated value or put navigation in the pending field',()=>{
  const {ask,plans}=setup(form);
  for (const phrase of ['Ah, Azul, abra o Kanban', 'Eu gostaria que você abrisse o Kanban',
    'Quero abrir o Kanban', 'Me mostra o Kanban', 'Me coloca na agenda']) {
    assert.equal(ask('Escreva em observações').code,'value');
    assert.equal(ask(phrase).code,'cancelled',phrase);
  }
  assert.equal(ask('Ah, Azul, abra o Kanban'),null);
  assert.equal(ask('Escreva em observações').code,'value');
  ask('É a peça do estoque');
  assert.deepEqual(plans,[{id:'note',value:'É a peça do estoque'}]);
});

test('ordinary chat, questions, negations, ambiguous or dangerous commands never activate controls',()=>{
  const {ask,plans}=setup([...form,...stock,{kind:'select',id:'other',label:'Situação atual',options:['Reservada'],filter:true}]);
  for(const phrase of ['Como filtrar por status?', 'Não clique em Filtrar', 'Azul, abre o Kanban', 'Azul, leia a tela',
    'Qual o estoque?', 'Me leva para a Agenda','Obrigado!']) assert.equal(ask(phrase),null,phrase);
  for(const phrase of ['Clique no botão Salvar','Clique em excluir peça', 'Envie o formulário','Clique em exportar']) {
    assert.equal(ask(phrase).code,'manual',phrase);
  }
  assert.equal(ask('Filtre por reservada').code,'ambiguous');
  assert.equal(ask('Preencha observações com senha 1234').code,'invalid');
  assert.equal(ask('Coloque mil em quantidade').code,'invalid');
  assert.equal(ask('Clique em Nova peça e depois salve').code,'single');
  assert.equal(ask('Quais comandos posso usar?').code,'help');
  assert.match(ask('Preencha o formulário').message,/Modelo da peça/);
  assert.equal(ask('Selecione status com pendente').code,'invalid');
  assert.equal(ask('Clique em /logout').code,'missing');
  assert.equal(plans.length,0);
});

test('replacement requires an explicit follow-up in this session before expiry',()=>{
  const controls = [{...form[1],occupied:true}];
  for (const follow of ['confirmo a substituição','sim','cancelar','timeout','azul:close','azul:access-changed','pagehide']) {
    const {ask,plans,events,timers}=setup(controls);
    assert.equal(ask('Coloca 8 na quantidade').code,'confirm');
    assert.equal(plans.length,0);
    if(follow==='timeout') [...timers][0]();
    else if(events[follow]) events[follow]();
    else ask(follow);
    assert.equal(ask('Confirmo a substituição').code,'expired');
    assert.deepEqual(plans,follow==='confirmo a substituição'?[{id:'qty',value:'8'}]:[],follow);
  }
});

test('a filter can expand its section then operate on newly available controls and never runs after cancellation',async()=>{
  for(const interrupt of ['none','close','changed']) {
    let finish;
    const ready=new Promise(resolve=>finish=resolve);
    const controls=[{id:'open',kind:'button',label:'Filtros',expand:true}];
    const env=setup(controls,plan=>plan.id==='open'?{ok:true,ready}:null);
    const pending=env.ask('Filtre por minhas tarefas');
    assert.deepEqual(env.plans,[{id:'open'}]);
    controls.splice(0,1,{kind:'select',id:'assigned',label:'Responsável',filter:true,options:['Minhas tarefas']});
    if(interrupt==='close') env.root.azulCommands.cancel();
    if(interrupt==='changed') env.window.location.href+='?q=diferente';
    finish(true);
    await pending;
    if(interrupt==='none') assert.deepEqual(env.plans[1],{id:'assigned',value:'Minhas tarefas',apply:true});
    else assert.equal(env.plans.length,1);
  }
});

test('page-specific abbreviations match agenda dates, task descriptions and DEV tabs',()=>{
  const {ask,plans}=setup([{kind:'field',id:'from',label:'Data agendamento de',type:'date',filter:true},
    {kind:'select',id:'month',label:'Mês',options:['02','03','04'],filter:true},
    {kind:'field',id:'what',label:'O que fazer',type:'textarea'},
    {kind:'button',id:'error',label:'Aba Erros'}]);
  ask('Filtre por data inicial 10/04/2026');
  ask('Filtre por mês março');
  assert.equal(ask('Pesquise sobre dengue'),null);
  ask('Preencha a descrição com Revisar a tela');
  ask('Clique na aba Erros');
  assert.deepEqual(plans,[{id:'from',value:'2026-04-10',apply:true},{id:'month',value:'03',apply:true},
    {id:'what',value:'Revisar a tela'},{id:'error'}]);
});
