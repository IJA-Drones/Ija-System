const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('app/static/js/azul-actions.js','utf8');

const paths = {estoque_listar:'/estoque', estoque_novo:'/estoque/novo', kanban:'/suporte-interno/quadro',
  nova_tarefa:'/suporte-interno/quadro/tarefas/nova', agenda:'/agenda', dev_dashboard:'/dev',
  listar_clientes:'/clientes/listar', admin_dashboard:'/admin'};
function setup(page='estoque_listar', overrides={}) {
  const events={};
  const on=(type,fn)=>events[type]=fn;
  const window={addEventListener:on,location:new URL('https://site.test'+paths[page]+'?remover=isto')};
  window.top=window;
  let active=true, pointed;
  function element(data={}) {
    return Object.assign({
      isConnected:true, attrs:{}, groups:{}, listeners:[], value:'', maxLength:-1, form:null, clicks:0,
      hasAttribute(key){return key in this.attrs;}, getAttribute(key){return this.attrs[key]??null;},
      closest(blocked){return this.disabled || this.block && blocked.split(',').includes(this.block);},
      querySelectorAll(sel){return this.groups[sel]||[];},
      getClientRects(){return this.hidden?[]:[{}];},
      getBoundingClientRect(){return {left:0,top:0,width:20,height:30};},
      scrollIntoView(){pointed=this.covered?null:this;}, contains(node){return node===this;},
      click(){this.clicks++;}, dispatchEvent(event){this.listeners.push(event.type);},
      cloneNode(){const el=this;return {get validity(){return {valid:!el.invalid};}};}
    },data);
  }
  const root=element({
    dataset:{agentId:'azul',chatKey:'dev',page:paths[page],actionPage:page,voiceCallOpen:'1',...overrides.identity},
    addEventListener:on,azulVoice:{isActive:()=>active},
    querySelector:sel=>sel==='[data-azul-navigation]' && !overrides.missing ? {textContent:JSON.stringify(paths)}:null
  });
  const main=element();
  const document={hidden:false, addEventListener:on,querySelectorAll:()=>[root],
    querySelector:sel=>sel.includes('dialog')?document.dialog:main,
    elementFromPoint:()=>pointed};
  const selectors={estoque_listar:'form.stock-filters',estoque_novo:'form.estoque-form-fields',kanban:'form#quadro-filtros',
    nova_tarefa:'form#tarefa-form',agenda:'#collapseFiltrosAgenda form',admin_dashboard:'#collapseFiltros form',
    listar_clientes:'#collapseFiltrosClientes form'};
  const form=element({elements:[], method:['estoque_novo','nova_tarefa'].includes(page)?'post':'get',
    submit(){assert.fail('No form submission');}, requestSubmit(){assert.fail('No form submission');}});
  main.groups[selectors[page]]=[form];
  function field(name,type='text',value='') {
    const el=element({name,type,value,form});
    form.elements.push(el);
    form.groups['[name="'+name+'"]']=[el];
    return el;
  }
  function select(name,pairs) {
    const el=field(name,'select-one',pairs[0][1]);
    el.options=pairs.map(([label,value])=>element({label,value}));
    return el;
  }
  const submit=element({form,type:'submit',textContent:page==='kanban'?'Aplicar':'Filtrar'});
  form.groups['button[type="submit"]']=[submit];
  vm.runInNewContext(source,{window,document,URL,URLSearchParams,Event,
    getComputedStyle:el=>({visibility:'visible',opacity:'1',...el.style})});
  const api=root.azulActions;
  const byLabel=label=>api.catalog().find(item=>item.label===label);
  const run=(label,props={})=>api.execute({id:byLabel(label)?.id,...props});
  return {element,main,form,field,select,submit,byLabel,run,api,root,window,document,events,stop(){active=false;}};
}

test('requires a pilot page, authorized path and active Azul conversation in the foreground',()=>{
  for (const config of [{missing:true},{identity:{agentId:'ija-fly'}},{identity:{chatKey:''}},
    {identity:{actionPage:'agenda'}},{identity:{actionPage:'azul_chat'}}]) {
    assert.equal(setup('estoque_listar',config).api,undefined);
  }
  for (const block of [env=>env.stop(), env=>env.window.top={}, env=>env.document.hidden=true,
    env=>env.document.dialog={}, env=>env.events['azul:access-changed'](),env=>env.root.dataset.chatKey='new']) {
    const env=setup();
    const id=env.byLabel('Filtrar').id;
    block(env);
    assert.equal(env.api.execute({id}).ok,false);
    assert.equal(env.api.catalog().length,0);
  }
});

test('stock filters send only reviewed form controls to the same GET path and never click submit',()=>{
  const env=setup();
  env.field('q','search','Hélice & motor');
  env.field('local','text','A1');
  const status=env.select('status',[['Todos os status',''],['Reservada','reservada'],['Baixada','baixada']]);
  status.options[2].disabled=true;
  env.field('redirect','hidden','/logout');
  const catalog=env.api.catalog();
  assert.doesNotMatch(JSON.stringify(catalog),/Hélice|motor|A1|logout|Baixada|reservada/);
  assert.equal(env.run('Status',{value:'Baixada',apply:true}).ok,false);
  const result=env.run('Status',{value:'Reservada',apply:true});
  assert.equal(result.navigate,'/estoque?q=H%C3%A9lice+%26+motor&local=A1&status=reservada');
  assert.equal(env.submit.clicks,0);
  assert.equal(env.run('Status',{value:'Reservada'}).ok,true);
  assert.equal(status.value,'reservada');
  assert.deepEqual(status.listeners,['input','change']);
  assert.equal(env.run('Filtrar').navigate,result.navigate);
});

test('form remapping, external destinations, POST, changed options or unsaved edits invalidate the action',()=>{
  for (const mutate of [
    env=>env.form.method='post',
    env=>env.form.target='_blank',
    env=>{env.form.attrs.action='set';env.form.action='https://other.test/estoque';},
    env=>env.submit.block='[formaction]',
    env=>env.status.options[1].value='outra',
    env=>env.status.options[1].disabled=true,
    env=>env.status.value='manual',
    env=>env.window.location.search='?other',
    env=>env.api.clear(),env=>env.api.catalog()
  ]) {
    const env=setup();
    env.status=env.select('status',[['Todas',''],['Reservada','reservada']]);
    const id=env.byLabel('Status').id;
    mutate(env);
    assert.equal(env.api.execute({id,value:'Reservada',apply:true}).ok,false);
  }
});

test('stock drafts are local only, do not expose stored text or submit, and obey value constraints',()=>{
  const env=setup('estoque_novo');
  const model=env.field('modelo_peca','text','Modelo anterior');
  const qty=env.field('quantidade','number','1');
  const notes=env.field('observacoes','textarea');
  env.field('numero_serie','text','SEGREDO');
  env.field('senha','password','Senha');
  env.field('token','hidden','TOKEN');
  const items=env.api.catalog();
  assert.equal(items.length,3);
  assert.doesNotMatch(JSON.stringify(items),/Modelo anterior|SEGREDO|Senha|TOKEN|Enviar/);
  assert.equal(env.byLabel('Modelo da peça').occupied,true);
  const id=env.byLabel('Modelo da peça').id;
  model.value='Edição mais recente';
  assert.equal(env.api.execute({id,value:'Novo modelo'}).ok,false);
  assert.equal(model.value,'Edição mais recente');
  for (const value of ['3,5','-1','NaN','0x1']) assert.equal(env.run('Quantidade',{value}).ok,false);
  qty.invalid=true;
  assert.equal(env.run('Quantidade',{value:'42'}).ok,false);
  qty.invalid=false;
  assert.equal(env.run('Quantidade',{value:'42'}).ok,true);
  assert.equal(qty.value,'42');
  assert.equal(env.run('Observações',{value:'Só uma anotação',apply:true}).ok,false);
  assert.equal(env.run('Observações',{value:'Só uma anotação'}).ok,true);
  assert.equal(notes.value,'Só uma anotação');
  assert.equal(env.submit.clicks,0);
});

test('only visible, editable, uniquely identified controls accept a single action',()=>{
  for (const mutate of [
    el=>el.hidden=true,el=>el.disabled=true,el=>el.readOnly=true,el=>el.block='[data-ti-allowed="false"]',
    el=>el.block='[onchange]',el=>el.style={opacity:'0'},el=>el.covered=true,
    el=>el.type='password',el=>el.isConnected=false,el=>el.form=null,
    (el,env)=>env.form.groups['[name="titulo"]'].push(el)
  ]) {
    const env=setup('nova_tarefa'), title=env.field('titulo');
    const id=env.byLabel('Título').id;
    mutate(title,env);
    assert.equal(env.api.execute({id,value:'Conferir estoque'}).ok,false);
    assert.equal(title.value,'');
  }
  const env=setup('nova_tarefa'), title=env.field('titulo');
  title.maxLength=14;
  assert.equal(env.run('Título',{value:'Título grande demais'}).ok,false);
  for(const value of ['<b>X</b>','CPF 999','a@b.com','https://old']) assert.equal(env.run('Título',{value}).ok,false);
  const plan={id:env.byLabel('Título').id,value:'Revisar tela'};
  assert.equal(env.api.execute(plan).ok,true);
  assert.equal(env.api.execute(plan).ok,false);
  assert.equal(title.value,'Revisar tela');
});

test('only matching internal shortcuts and explicitly reviewed local toggles are clickable',()=>{
  const env=setup('kanban');
  const toggle=env.element({attrs:{'aria-expanded':'false'}});
  const link=env.element({attrs:{href:'path'},href:paths.nova_tarefa});
  env.main.groups['button.sup-quadro-expandir[type="button"][aria-controls="quadro-filtros"]']=[toggle];
  env.main.groups['.sup-quadro-cabecalho a[aria-label="Nova tarefa interna"]']=[link];
  env.main.groups['button[data-sup-apagar]']=[env.element()];
  assert.ok(env.byLabel('Filtros').expand);
  assert.equal(env.run('Filtros',{selector:'button[data-sup-apagar]'}).ok,false);
  assert.equal(env.run('Filtros').ok,true);
  assert.equal(toggle.clicks,1);
  assert.equal(env.run('Nova tarefa').navigate,paths.nova_tarefa);
  assert.equal(link.clicks,0);
  for (const href of ['/logout','//other.test/test',paths.nova_tarefa+'?excluir=1']) {
    link.href=href;
    assert.equal(env.byLabel('Nova tarefa'),undefined);
  }
});

test('Kanban radio labels and native date filters submit canonical values without private fields',()=>{
  const board=setup('kanban');
  const radios=['','revisao','encerrar'].map(value=>board.element({type:'radio',value,form:board.form,checked:value===''}));
  board.form.groups['input[type="radio"][name="pendencia"]']=radios;
  assert.equal(board.run('Pendências',{value:'em revisao',apply:true}).navigate,paths.kanban+'?pendencia=revisao');
  board.form.elements.push(board.element({type:'select-one',form:board.form,name:'sprint',value:'atual'}));
  assert.equal(board.run('Pendências',{value:'em revisao',apply:true}).navigate,paths.kanban+'?pendencia=revisao&sprint=atual');
  const agenda=setup('agenda');
  agenda.field('data_ini','date');
  assert.equal(agenda.run('Data agendamento de',{value:'23/12/2026',apply:true}).navigate,'/agenda?data_ini=2026-12-23');
  const clients=setup('listar_clientes');
  clients.select('sort',[['Mais recentes','id_desc']]);
  clients.field('email','text','hidden@example.org');
  assert.equal(clients.byLabel('E-mail'),undefined);
  assert.equal(clients.run('Filtrar').ok,false);
});

test('stock checkboxes match public model labels and never toggle an unrelated permission',()=>{
  const env=setup('estoque_novo');
  const checkbox=env.element({type:'checkbox',labels:[env.element({textContent:'DJI T30'})],form:env.form,checked:false});
  env.form.groups['[data-compatibility-option] input[type="checkbox"][name="modelos_compativeis"]']=[checkbox];
  env.field('permissoes','checkbox');
  assert.equal(env.api.catalog().length,1);
  assert.equal(env.run('DJI T30',{value:'true'}).ok,true);
  assert.equal(checkbox.checked,true);
  assert.equal(env.run('DJI T30',{value:'false'}).ok,true);
  assert.equal(checkbox.checked,false);
});

test('the dashboard uses the filter form only, excluding editable status choices in record rows',()=>{
  const env=setup('admin_dashboard');
  env.select('status',[['Todos',''],['🟡 Em Análise','EM ANÁLISE']]);
  env.main.groups['[name="status"]']=[env.element({type:'select-one'})];
  env.main.groups['button[type="submit"]']=[env.element({textContent:'Salvar'})];
  assert.equal(env.run('Status',{value:'Em análise',apply:true}).navigate,'/admin?status=EM+AN%C3%81LISE');
  assert.equal(env.run('Status',{value:'Em análise',apply:'false'}).ok,false);
  assert.equal(env.byLabel('Salvar'),undefined);
  env.field('endereco','text','Campo não permitido');
  assert.equal(env.run('Filtrar').ok,false);
});

test('DEV tabs and local selects can change without submitting or exporting data',()=>{
  const env=setup('dev_dashboard');
  const tab=env.element();
  env.main.groups['#devDashboardTabs button#tab-erros[type="button"][data-bs-toggle="pill"][data-bs-target="#pane-erros"]']=[tab];
  env.main.groups['#devExportErrors']=[env.element({textContent:'Exportar JSON'})];
  const status=env.element({type:'select-one',options:[env.element({label:'5xx',value:'5'})]});
  env.main.groups['select#devRecentStatusFilter']=[status];
  assert.equal(env.byLabel('Exportar JSON'),undefined);
  assert.equal(env.run('Aba Erros').ok,true);
  assert.equal(tab.clicks,1);
  const result=env.run('Família HTTP',{value:'5xx',apply:true});
  assert.equal(result.ok,true);
  assert.equal(result.navigate,undefined);
  assert.equal(status.value,'5');
  assert.deepEqual(status.listeners,['input','change']);
});
