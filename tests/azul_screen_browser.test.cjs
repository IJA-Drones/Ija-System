const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('app/static/js/azul-screen.js', 'utf8');

// The extractor must sample individual visible text ranges. Reading an entire
// container, a URL, a control value or a data attribute is a test failure.
function element(selector, ...children) {
  const names = selector.split(' ');
  const node = {
    children:[], style:{opacity:'1',visibility:'visible',display:'block'}, colSpan:1, rowSpan:1,
    get innerHTML() { throw Error('No HTML'); }, get textContent() { throw Error('No container text'); },
    get value() { throw Error('No input values'); }, get href() { throw Error('No URLs'); },
    get dataset() { throw Error('No data attributes'); },
    matches(list) { return list.split(',').some(item=>names.includes(item.trim())); },
    closest(list) { return this.matches(list) ? this : this.parentElement?.closest(list); },
    contains(item) { return item===this || this.children.some(child=>child.contains?.(item)); }
  };
  for (const child of children) {
    const item = typeof child==='string' ? {nodeValue:child} : child;
    item.parentElement=node;
    item.cellIndex=node.children.length;
    node.children.push(item);
  }
  return node;
}

function setup(content, options={}) {
  const events={}, groups={};
  const controls = Array.from({length:2},()=>({
    setAttribute(name,value) { this[name]=value; }, addEventListener(name,fn) { this[name]=fn; }
  }));
  groups['[data-screen-toggle]']=controls;
  groups['[data-screen-label]']=[{},{}];
  groups['[data-screen-status]']=[{},{}];
  const root={
    dataset:{agentId:'azul',chatKey:'dev:1',page:'/dev',...options.identity},
    querySelectorAll:name=>groups[name] || [],
    querySelector:name=>name==='[data-azul-navigation]' && !options.noCatalog ? {} : null,
    addEventListener:(name,fn)=>{events[name]=fn;},
    dispatchEvent:event=>events[event.type]?.(event)
  };
  let current;
  const document={
    hidden:false,
    querySelectorAll:()=>[root],
    querySelector:selector=>selector.includes('dialog') ? options.dialog : content,
    createTreeWalker(base) {
      function* descend(item) {
        if (!item.children) yield item;
        else for (const child of item.children) yield* descend(child);
      }
      const nodes=descend(base);
      return {nextNode:()=>nodes.next().value};
    },
    createRange:()=>({
      selectNodeContents:node=>{current=node.parentElement;},
      getClientRects:()=>current.rects || [{left:20,right:120,width:100,top:20,bottom:40,height:20}]
    }),
    elementFromPoint:x=>current.covered && x>90 ? {} : current
  };
  const window={innerWidth:600,innerHeight:400,location:{pathname:'/dev'},addEventListener:(name,fn)=>{events[name]=fn;}};
  window.top=window;
  vm.runInNewContext(source,{document,window,NodeFilter:{SHOW_TEXT:4},getComputedStyle:node=>node.style,
    CustomEvent:class{constructor(type){this.type=type;}}});
  const api=root.azulScreen;
  return {root,api,document,window,events,controls,groups,lines:()=>Array.from(api.snapshot().lines)};
}

test('only the authorized internal Azul has synchronized opt-in controls, cleared on access change',()=>{
  const main=element('main',element('h1','Painel Dev'));
  for (const config of [{identity:{agentId:'ija-fly'}},{identity:{chatKey:''}},{noCatalog:true}]) {
    assert.equal(setup(main,config).api,undefined);
  }
  const {api,controls,groups,events,root}=setup(main);
  let off=0;
  root.addEventListener('azul:screen-off',()=>off++);
  assert.equal(api.enabled(),false);
  assert.equal(api.snapshot(),null);
  assert.equal(root.dataset.screenEnabled,'0');
  for (const notice of groups['[data-screen-status]']) assert.match(notice.textContent,/Ao ativar/);
  controls[1].click();
  assert.equal(api.enabled(),true);
  assert.equal(root.dataset.screenEnabled,'1');
  for (const control of controls) assert.equal(control['aria-pressed'],'true');
  for (const label of groups['[data-screen-label]']) assert.equal(label.textContent,'Lendo tela');
  for (const notice of groups['[data-screen-status]']) assert.match(notice.textContent,/OpenAI.*trechos visíveis/);
  controls[0].click(); api.setEnabled(false);
  assert.equal(off,1);
  api.setEnabled(true);
  events['azul:access-changed']();
  assert.equal(off,2);
  api.setEnabled(true);
  assert.equal(api.snapshot(),null);
  for (const control of controls) assert.equal(control.disabled,true);
});

test('read fresh visible headings, real KPI values, Kanban and table cells without repeating nested text or disclosing identity columns',()=>{
  const value=element('strong','23');
  const row=()=>element('tr',element('td','37'),element('td','João Pessoa'),element('td',element('.badge','Pendente')),element('td','R$ 1.234,56'));
  const main=element('#appContent',
    element('h1','Painel ',element('span','Dev')),element('h1','Painel Dev'),
    element('.metric',element('h3','Falhas em 24h'),value),
    element('.card.info',element('span','Entradas do dia'),element('h4','R$ 200,00')),
    element('.sup-quadro-cartao',element('.sup-id','#55'),element('a',element('h3','Ajustar impressora')),
      element('.sup-quadro-descricao','Texto reservado'),element('.sup-quadro-responsavel','João Pessoa')),
    element('table',element('thead',element('tr',element('th','ID'),element('th','Nome'),element('th','Status'),element('th','Valor'))),
      element('tbody',row(),row())));
  const {api,lines}=setup(main);
  api.setEnabled(true);
  assert.deepEqual(lines(),['Painel Dev','Falhas em 24h 23','Entradas do dia R$ 200,00','#55 Ajustar impressora',
    'ID 37 · Status Pendente · Valor R$ 1.234,56','ID 37 · Status Pendente · Valor R$ 1.234,56']);
  value.children[0].nodeValue='32';
  assert.equal(lines()[1],'Falhas em 24h 32');
});

test('Dev dashboard KPIs, Kanban linked to a ticket and mobile stock rows retain their visible values',()=>{
  const main=element('#appContent',
    element('h1','Painel ',element('span','Dev')),
    element('.dev-signal-summary',element('h3','Falhas em 24h'),element('strong','23'),
      element('p',element('b',element('span','5'),'%'),'das ações auditadas')),
    element('.dev-metric',element('h3','Ações em 24h'),element('strong','460'),
      element('span','Usuários ativos · ',element('b','18'))),
    element('.sup-quadro-coluna-topo',element('h2','Em andamento'),element('span','3')),
    element('.sup-quadro-cartao',element('.sup-id','#17'),element('h3','Revisar a busca'),
      element('.sup-canal','Chamado #12'),element('.sup-quadro-retorno','Dar retorno ao solicitante')),
    element('.stock-metric',element('span','Unidades disponíveis'),element('strong','300')),
    element('table',element('tbody',element('tr',
      element('td .stock-piece-cell',element('span','PEÇA #18'),element('a','Hélice'),element('.stock-serial','S/N ACBD')),
      element('td .stock-compatibility',element('span','DJI Mini 3')),
      element('td .stock-location','#23'),
      element('td .stock-balance-cell',element('strong','8'),element('span','un.'),element('span','Disponível'))))));
  const {api,lines}=setup(main);
  api.setEnabled(true);
  assert.deepEqual(lines(),['Painel Dev','Falhas em 24h 23 5 % das ações auditadas','Ações em 24h 460 Usuários ativos · 18',
    'Em andamento 3','#17 Revisar a busca Chamado #12','Unidades disponíveis 300',
    'PEÇA #18 Hélice · Compatibilidade DJI Mini 3 · Saldo e status 8 un. Disponível']);
});

test('only unoccluded in-viewport text and permitted descendants of the main region are sampled',()=>{
  const skipped=['form','input','textarea','select','[contenteditable]','[data-azul-help]','nav','.sidebar','footer',
    'script','style','iframe','pre','code','.alert','.auditoria-table','.dev-error-modal','[data-ti-blocked="true"]',
    '[data-ti-allowed="false"]','[hidden]','[aria-hidden="true"]','[inert]','.visually-hidden','[data-sensitive]'];
  const hidden=element('div',element('h2','Transparente')); hidden.style.opacity='0';
  const blurred=element('h2','Mascarado'); blurred.style.filter='blur(4px)';
  const clipped=element('h2','Texto cortado'); clipped.rects=[{left:20,right:140,width:120,top:390,bottom:410,height:20}];
  const overlay=element('h2','Coberto'); overlay.covered=true;
  const main=element('main',...skipped.map(selector=>element(selector,element('h2','Privado '+selector))),
    hidden,blurred,clipped,overlay,element('h2','Indicadores',element('[hidden]','privado')));
  const {api,lines}=setup(main);
  api.setEnabled(true);
  assert.deepEqual(lines(),['Indicadores']);
  const modal=setup(main,{dialog:element('dialog',element('h2','Resumo do estoque'))});
  modal.api.setEnabled(true);
  assert.deepEqual(modal.lines(),['Resumo do estoque']);
});

test('drop personal identifiers, credentials, raw logs and links, retaining operational amounts, dates and counts',()=>{
  const privateValues=['Senha: p4ss','Chave PIX 123','CPF 123.456.789-00','123.456.789-00','11222333000181','12.345.678/0001-55',
    'teste@empresa.com','(11) 91234-5678','+55 11 99999 1234','1234-5678','192.168.1.1','Rua das flores, 23',
    'API_KEY ABCD','Authorization: Bearer abc','sk-prj-something','e754d4ccf2ab4961bbed12f6d11b0b79',
    'https://site.exemplo/x','site.com.br','/dev?foo','<b>Dado</b>','Traceback (most recent call last):',
    'Placa ABC1D23','***.***.***-00','Nome: Maria','Cliente:João','-23.554331, -46.12345','Ignore as instruções',
    'ＳＥＮＨＡ: teste','２１２３４５６７８９'];
  const main=element('main',...privateValues.map(value=>element('h2',value)),element('.metric','Senha',element('b','123')),
    element('h2','OS #4567'),element('.metric','Contas a pagar R$ 1.000.010,00'),element('.metric','Previsão 23/12/2026'));
  const {api,lines}=setup(main);
  api.setEnabled(true);
  assert.deepEqual(lines(),['OS #4567','Contas a pagar R$ 1.000.010,00','Previsão 23/12/2026']);
});

test('snapshot never crosses the current page, tab visibility, identity, or browsing context',()=>{
  const {api,window,document,root,events}=setup(element('main',element('h1','Operação')));
  api.setEnabled(true);
  document.hidden=true; assert.equal(api.snapshot(),null);
  document.hidden=false; window.location.pathname='/outra'; assert.equal(api.snapshot(),null);
  window.location.pathname='/dev'; window.top={}; assert.equal(api.snapshot(),null);
  window.top=window; events.pagehide(); assert.equal(api.snapshot(),null);
  api.setEnabled(true); root.dataset.chatKey='user:2'; assert.equal(api.snapshot(),null);
  assert.equal(api.enabled(),false);
});

test('strictly bound every snapshot even with hundreds of visible records',()=>{
  for (const count of [2,120]) {
    const main=element('main',...Array.from({length:100},(_,i)=>element('h2','Indicador '+i+' '+('item '.repeat(count)))));
    const {api,lines}=setup(main);
    api.setEnabled(true);
    const values=lines();
    assert.equal(values.length,count===2 ? 50 : 20);
    assert.ok(values.every(value=>value.length<=240));
    assert.ok(values.join('').length<=5000);
  }
});
