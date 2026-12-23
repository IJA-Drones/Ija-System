const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('app/static/js/azul-help.js', 'utf8');
class Element {
  dispatchEvent(event) { return this.events[event.type]?.(event); }
  constructor(tag = '') {this.tagName=tag.toUpperCase();this.style={};this.children=[]; this.dataset={}; this.events={}; this.value=''; this.hidden=true;}
  set innerHTML(value) {throw new Error('Unsafe HTML');}
  set textContent(value) {this.text=value;}
  append(...values) {this.children.push(...values);}
  replaceChildren() {this.children=[];}
  addEventListener(name, fn) {this.events[name]=fn;}
  setAttribute(name,value) {this[name]=value;}
  focus() {}
}
function setup(fetcher, storage, chatKey, page = false, identity = {}, screens) {
  const root=new Element(); root.dataset={url:'/api/azul/ajuda',page:'/admin',csrf:'token',chatKey,...identity};
  const parts=Object.fromEntries(['.azul-panel','[data-toggle]','[data-messages]','form','input','[data-status]','[data-profile]','[data-clear]','[data-close]'].map(key=>[key,new Element()]));
  if (screens) parts['[data-azul-navigation]']={textContent:JSON.stringify(screens)};
  parts['[data-new]']=new Element();
  root.contains=node=>Object.values(parts).includes(node);
  if (page) {
    root.dataset.view='page';
    parts.textarea = new Element();
    parts['[data-stop]'] = new Element();
    parts['[data-count]'] = new Element();
    parts['[data-toggle]'] = null;
    parts['[data-close]'] = null;
    parts['.azul-panel'].hidden = false;
  }
  const copied=[];
  const send=new Element(); const chip=new Element();chip.dataset.question='Meus acessos?';
  parts.form.querySelector=()=>send;
  root.querySelector=key=>parts[key];root.querySelectorAll=()=>[chip];
  const requests=[], visits=[];
  const document=Object.assign(new Element(),{hidden:false,querySelectorAll:()=>[root],createElement:tag=>new Element(tag)});
  const window={location:{origin:'http://localhost:5002',assign:path=>visits.push(path)},matchMedia:()=>({matches:false})};
  vm.runInNewContext(source,{document,window,Event,
    navigator:{clipboard:{writeText:async text=>copied.push(text)}},sessionStorage:storage,URL,AbortController,setTimeout,clearTimeout,
    CustomEvent:class{constructor(type,options={}){this.type=type;this.detail=options.detail;}},
    fetch:async(url,options)=>{requests.push(options);return fetcher(url,options);}});
  return {root,parts,send,chip,requests,copied,document,window,visits};
}
const settle=()=>new Promise(resolve=>setImmediate(resolve));

test('renders model text literally, filters unsafe links, sends CSRF and bounded history', async()=>{
  const env=setup(async()=>({ok:true,json:async()=>({answer:'<img src=x onerror=alert(1)>',mode:'ia',profile:'dev',links:[
    {label:'Allowed',url:'/admin'}, {label:'Bad',url:'javascript:alert(1)'},{label:'Bad',url:'//evil.com'}, {label:'Bad',url:'/\\evil.com'}]})}));
  await env.chip.events.click(); await settle();
  const bubble=env.parts['[data-messages]'].children.at(-1);
  assert.equal(bubble.children[1].text,'<img src=x onerror=alert(1)>');
  assert.equal(bubble.children[2].children.length,1);
  assert.equal(bubble.children[2].children[0].href,'/admin');
  assert.equal(env.requests[0].headers['X-CSRFToken'],'token');
  assert.equal(JSON.parse(env.requests[0].body).page,'/admin');
  for(let i=0;i<8;i++){await env.chip.events.click();await settle();}
  assert.equal(JSON.parse(env.requests.at(-1).body).history.length,12);
});

test('clearing in flight discards stale replies and double submits',async()=>{
  let resolve;
  const env=setup(()=>new Promise(done=>{resolve=done;}));
  env.chip.events.click();env.chip.events.click();
  assert.equal(env.requests.length,1);
  env.parts['[data-clear]'].events.click();
  assert.equal(env.requests[0].signal.aborted,true);
  resolve({ok:true,json:async()=>({answer:'stale',mode:'ia'})});
  await settle();
  assert.equal(env.parts['[data-messages]'].children.length,1);
  assert.equal(env.send.disabled,false);
});

test('HTTP failures restore composer and show a safe error',async()=>{
  const env=setup(async()=>({ok:false,json:async()=>({answer:'Acesso negado.'})}));
  await env.chip.events.click();await settle();
  assert.equal(env.send.disabled,false);
  assert.equal(env.parts['[data-messages]'].children.at(-1).children[1].text,'Acesso negado.');
});

test('export preview requires a separate confirmation request',async()=>{
  const preview={title:'Solicitações municipais',format:'excel',total:2,filters:{Período:'2026'},columns:['Solicitação'],notice:'Confira.',token:'signed',url:'/api/azul/exportar'};
  const env=setup(async(url)=>url==='/api/azul/exportar'
    ? {ok:false,json:async()=>({error:'Os dados mudaram. Peça nova prévia.'})}
    : {ok:true,json:async()=>({answer:'Confira',mode:'ia',links:[],export_preview:preview})});
  await env.chip.events.click();await settle();
  assert.equal(env.requests.length,1);
  const card=env.parts['[data-messages]'].children.at(-1).children.at(-1);
  const confirm=card.children.find(child=>child.text==='Confirmar e baixar');
  assert.ok(confirm);
  await confirm.events.click();await settle();
  assert.equal(env.requests.length,2);
  assert.deepEqual(JSON.parse(env.requests[1].body),{token:'signed',confirm:true});
  assert.equal(card.children.at(-1).text,'Os dados mudaram. Peça nova prévia.');
});

test('canceling a preview does not generate a file',async()=>{
  const env=setup(async()=>({ok:true,json:async()=>({answer:'Confira',mode:'ia',links:[],export_preview:{title:'OS',format:'pdf',total:1,filters:{},columns:[],notice:'',token:'signed',url:'/api/azul/exportar'}})}));
  await env.chip.events.click();await settle();
  const card=env.parts['[data-messages]'].children.at(-1).children.at(-1);
  card.children.find(child=>child.text==='Cancelar').events.click();
  assert.equal(env.requests.length,1);
  assert.equal(card.text,'Geração cancelada.');
});

test('starting a report clears previous report choices from sent history', async()=>{
  const env=setup(async()=>({ok:true,json:async()=>({answer:'Qual relatório e quais filtros?',mode:'guided',links:[]})}));
  await env.chip.events.click();await settle();
  env.chip.dataset.intent='start_report';
  env.chip.dataset.question='Quero gerar um relatório.';
  await env.chip.events.click();await settle();
  const start=JSON.parse(env.requests.at(-1).body);
  assert.equal(start.intent,'start_report');
  assert.deepEqual(start.history,[]);
  env.parts.input.value='Solicitações, Excel, todo o período, todos os bairros e status';
  env.parts.form.events.submit({preventDefault(){}});await settle();
  const followup=JSON.parse(env.requests.at(-1).body);
  assert.equal(followup.history.length,2);
  assert.equal(followup.history[0].content,'Quero gerar um relatório.');
  assert.equal(followup.intent,undefined);
});

function memoryStorage() {
  const values=new Map();
  return {get length(){return values.size;},key:index=>[...values.keys()][index],getItem:key=>values.get(key)||null,setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key)};
}

test('report choices given separately survive the final answer and navigation',async()=>{
  const storage=memoryStorage();
  const fetcher=async()=>({ok:true,json:async()=>({answer:'Qual a próxima escolha?',mode:'guided',links:[]})});
  const env=setup(fetcher,storage,'report-session',true);
  env.chip.dataset.intent='start_report';
  env.chip.dataset.question='Quero gerar um relatório.';
  await env.chip.events.click();await settle();
  const choices=['OS municipais','Excel','Outubro de 2026','Centro','Todos os status'];
  for(const choice of choices) {
    env.parts.textarea.value=choice;
    env.parts.form.events.submit({preventDefault(){}});await settle();
  }
  const last=JSON.parse(env.requests.at(-1).body);
  assert.equal(last.message,'Todos os status');
  assert.deepEqual(last.history.filter(item=>item.role==='user').map(item=>item.content),
    ['Quero gerar um relatório.',...choices.slice(0,-1)]);
  const restored=setup(fetcher,storage,'report-session');
  restored.parts.input.value='Pode preparar a prévia.';
  restored.parts.form.events.submit({preventDefault(){}});await settle();
  assert.deepEqual(JSON.parse(restored.requests[0].body).history.filter(item=>item.role==='user').map(item=>item.content),
    ['Quero gerar um relatório.',...choices]);
});

test('long exchanges are trimmed within a total budget without orphan replies',async()=>{
  const storage=memoryStorage();
  const fetcher=async()=>({ok:true,json:async()=>({answer:'ç'.repeat(3000),mode:'ia',links:[]})});
  const env=setup(fetcher,storage,'bounded-session');
  for(let index=0;index<8;index++) {
    env.parts.input.value=String(index)+('ã'.repeat(1499));
    env.parts.form.events.submit({preventDefault(){}});await settle();
  }
  const restored=setup(fetcher,storage,'bounded-session',true);
  await restored.chip.events.click();await settle();
  const history=JSON.parse(restored.requests[0].body).history;
  assert.ok(history.length<=12);
  assert.ok(history.reduce((total,item)=>total+item.content.length,0)<=18000);
  assert.equal(history[0].role,'user');
  assert.equal(history.at(-1).role,'assistant');
  assert.equal(history.at(-2).content[0],'7');
});

test('follow-up report format changes retain preview filters without its token',async()=>{
  const storage=memoryStorage();
  const summary='Prévia de OS municipais em Excel.\nPeríodo: 01/10/2026 até 31/10/2026\nBairro: Centro\nStatus da solicitação: Todos';
  const env=setup(async()=>({ok:true,json:async()=>({answer:summary,mode:'ia',export_preview:{
    title:'OS municipais',format:'excel',total:1,filters:{Bairro:'Centro'},columns:[],notice:'',
    token:'secret-preview-token',url:'/api/azul/exportar'}})}),storage,'preview-session');
  await env.chip.events.click();await settle();
  env.parts.input.value='Agora o mesmo em PDF';
  env.parts.form.events.submit({preventDefault(){}});await settle();
  const followup=JSON.parse(env.requests.at(-1).body);
  assert.equal(followup.history.at(-1).content,summary);
  assert.ok(!env.requests.at(-1).body.includes('secret-preview-token'));
  assert.ok(!storage.getItem('azul-chat:preview-session').includes('secret-preview-token'));
  const restored=setup(()=>{throw Error('Must not request');},storage,'preview-session',true);
  assert.ok(restored.parts['[data-messages]'].children.some(bubble=>bubble.children[1]?.text.includes(summary)));
  assert.ok(restored.parts['[data-messages]'].children.every(bubble=>bubble.children.every(child=>child.className!=='azul-export')));
});

test('navigation restores messages, safe links, open state and conversation context',async()=>{
  const storage=memoryStorage();
  const first=setup(async()=>({ok:true,json:async()=>({answer:'38 solicitações',links:[{label:'Abrir lista',url:'/admin?bairro=Centro'}]})}),storage,'user-session');
  await first.chip.events.click();await settle();
  const second=setup(async()=>({ok:true,json:async()=>({answer:'Continuando'})}),storage,'user-session');
  assert.equal(second.parts['.azul-panel'].hidden,false);
  const restored=second.parts['[data-messages]'].children.at(-1);
  assert.equal(restored.children[1].text,'38 solicitações');
  assert.equal(restored.children[2].children[0].href,'/admin?bairro=Centro');
  await second.chip.events.click();await settle();
  assert.equal(JSON.parse(second.requests[0].body).history.length,2);
});

test('another login cannot restore messages and clearing survives reload',async()=>{
  const storage=memoryStorage();
  const fetcher=async()=>({ok:true,json:async()=>({answer:'Mensagem privada'})});
  const first=setup(fetcher,storage,'user-session');
  await first.chip.events.click();await settle();
  const other=setup(fetcher,storage,'other-session');
  assert.equal(other.parts['[data-messages]'].children.length,1);
  first.parts['[data-clear]'].events.click();
  const restored=setup(fetcher,storage,'user-session');
  assert.equal(restored.parts['[data-messages]'].children.length,1);
});

test('restoring a report never replays a confirmation token',async()=>{
  const storage=memoryStorage();
  const first=setup(async()=>({ok:true,json:async()=>({answer:'Confira',export_preview:{title:'OS',format:'pdf',total:1,filters:{},columns:[],notice:'',token:'private-signed-token',url:'/api/azul/exportar'}})}),storage,'session');
  await first.chip.events.click();await settle();
  assert.ok(!storage.getItem('azul-chat:session').includes('private-signed-token'));
  const restored=setup(()=>{throw Error('Must not request');},storage,'session');
  assert.equal(restored.requests.length,0);
  assert.match(restored.parts['[data-messages]'].children.at(-1).children[1].text,/nova prévia/);
});


test('page supports multiline entry, copy and a fresh conversation',async()=>{
  const env=setup(async()=>({ok:true,json:async()=>({answer:'Resposta da Azul',links:[]})}),memoryStorage(),'page-session',true);
  assert.equal(env.root.dataset.conversation,'0');
  env.parts.textarea.value='Primeira linha\nSegunda linha';
  env.parts.textarea.events.keydown({key:'Enter',shiftKey:true});
  assert.equal(env.requests.length,0);
  env.parts.textarea.events.keydown({key:'Enter',isComposing:true});
  assert.equal(env.requests.length,0);
  env.parts.textarea.events.keydown({key:'Enter',preventDefault(){}});
  await settle();
  assert.equal(JSON.parse(env.requests[0].body).message,'Primeira linha\nSegunda linha');
  assert.equal(env.root.dataset.conversation,'1');
  const bubble=env.parts['[data-messages]'].children.at(-1);
  await bubble.children.find(child=>child.className==='azul-copy').events.click();
  assert.deepEqual(env.copied,['Resposta da Azul']);
  env.parts['[data-clear]'].events.click();
  assert.equal(env.parts['[data-messages]'].children.length,0);
  assert.equal(env.root.dataset.conversation,'0');
});

test('page stop ignores late responses and allows another request',async()=>{
  let resolve;
  const env=setup(()=>new Promise(done=>{resolve=done;}),memoryStorage(),'page-session',true);
  env.chip.events.click();
  assert.equal(env.parts['[data-stop]'].hidden,false);
  env.parts['[data-stop]'].events.click();
  assert.equal(env.requests[0].signal.aborted,true);
  assert.equal(env.send.disabled,false);
  assert.equal(env.parts['[data-stop]'].hidden,true);
  resolve({ok:true,json:async()=>({answer:'Resposta antiga'})});
  await settle();
  assert.equal(env.parts['[data-messages]'].children.at(-1).children[1].text,'Resposta interrompida. Você pode enviar outra pergunta.');
  env.chip.events.click();
  assert.equal(env.requests.length,2);
  env.parts['[data-stop]'].events.click();
  resolve({ok:true,json:async()=>({answer:'Outra resposta antiga'})});
  await settle();
});

test('page continues a closed widget conversation and keeps it available to the widget',async()=>{
  const storage=memoryStorage();
  const fetcher=async()=>({ok:true,json:async()=>({answer:'Conversa compartilhada',links:[]})});
  const widget=setup(fetcher,storage,'shared');
  await widget.chip.events.click();await settle();
  widget.parts['[data-close]'].events.click();
  const page=setup(fetcher,storage,'shared',true);
  assert.equal(page.parts['.azul-panel'].hidden,false);
  assert.equal(page.root.dataset.conversation,'1');
  await page.chip.events.click();await settle();
  assert.equal(JSON.parse(page.requests[0].body).history.length,2);
  const restored=setup(fetcher,storage,'shared');
  assert.equal(restored.parts['[data-messages]'].children.length,5);
});


for (const status of [401,403,409]) {
  test(`access change (${status}) clears private transcript and disables stale page`,async()=>{
    const storage=memoryStorage();
    let changed=false;
    const env=setup(async()=>changed
      ? {ok:false,status,json:async()=>({code:status===409?'access_changed':undefined})}
      : {ok:true,json:async()=>({answer:'Dados privados anteriores'})},storage,'same-login',true);
    await env.chip.events.click();await settle();
    assert.ok(storage.getItem('azul-chat:same-login').includes('Dados privados anteriores'));
    changed=true;
    await env.chip.events.click();await settle();
    assert.equal(storage.getItem('azul-chat:same-login'),null);
    assert.equal(env.parts['[data-messages]'].children.length,1);
    assert.match(env.parts['[data-messages]'].children[0].children[1].text,/acesso ou sessão mudou/);
    assert.equal(env.parts.textarea.disabled,true);
    assert.equal(env.send.disabled,true);
    assert.equal(env.root.dataset.pending,'0');
    env.parts['[data-clear]'].events.click();
    await env.chip.events.click();await settle();
    assert.equal(env.requests.length,2);
  });
}

test('a new account or access scope removes prior chat storage in the tab',async()=>{
  const storage=memoryStorage();
  const fetcher=async()=>({ok:true,json:async()=>({answer:'Privado'})});
  const first=setup(fetcher,storage,'user1:session:old-scope');
  await first.chip.events.click();await settle();
  setup(fetcher,storage,'user1:session:new-scope',true);
  assert.equal(storage.getItem('azul-chat:user1:session:old-scope'),null);
});

test('access revoked during download clears the old preview and conversation',async()=>{
  const storage=memoryStorage();
  const preview={title:'OS',format:'pdf',total:1,filters:{},columns:[],notice:'',token:'signed',url:'/api/azul/exportar'};
  const env=setup(async url=>url==='/api/azul/exportar'
    ? {ok:false,status:409,json:async()=>({code:'access_changed',error:'Acesso mudou'})}
    : {ok:true,json:async()=>({answer:'Prévia privada',export_preview:preview})},storage,'old-scope',true);
  await env.chip.events.click();await settle();
  const card=env.parts['[data-messages]'].children.at(-1).children.at(-1);
  await card.children.find(child=>child.text==='Confirmar e baixar').events.click();await settle();
  assert.equal(storage.getItem('azul-chat:old-scope'),null);
  assert.equal(env.parts['[data-messages]'].children.length,1);
  assert.match(env.parts['[data-messages]'].children[0].children[1].text,/acesso ou sessão mudou/);
  assert.equal(env.send.disabled,true);
});


test('Azul and IJA Fly keep separate transcripts within one verified login', async () => {
  const storage=memoryStorage();
  const fetcher=async()=>({ok:true,json:async()=>({answer:'Resposta permitida'})});
  const azul=setup(fetcher,storage,'same-user');
  azul.parts.input.value='Pergunta municipal';
  await azul.parts.form.events.submit({preventDefault(){}});
  const identity={agentId:'ija-fly',agentName:'IJA Fly',agentWelcome:'Olá! Sou o IJA Fly.'};
  const fly=setup(fetcher,storage,'same-user',false,identity);
  assert.equal(fly.parts['[data-messages]'].children.length,1);
  fly.parts.input.value='Pergunta Agro';
  await fly.parts.form.events.submit({preventDefault(){}});
  assert.ok(storage.getItem('azul-chat:same-user').includes('Pergunta municipal'));
  assert.ok(!storage.getItem('azul-chat:same-user:ija-fly').includes('Pergunta municipal'));
  assert.ok(storage.getItem('azul-chat:same-user:ija-fly').includes('Pergunta Agro'));
  setup(fetcher,storage,'new-user');
  assert.equal(storage.getItem('azul-chat:same-user'),null);
  assert.equal(storage.getItem('azul-chat:same-user:ija-fly'),null);
});

test('prospecting displays business sources while health keeps its domain restriction', async()=>{
  for (const mode of ['prospeccao', 'saude']) {
    const env=setup(async()=>({ok:true,json:async()=>({answer:'Confira as fontes.',mode,parts:[
      {url:'https://www.cooperrita.com.br/lojas',title:'CooperRita'},
      {url:'javascript:alert(1)',title:'Unsafe'},
      {url:'https://www.gov.br/saude',title:'Saúde'}]})}));
    await env.chip.events.click(); await settle();
    const bubble=env.parts['[data-messages]'].children.at(-1);
    const sources=bubble.children.find(child=>child.className==='azul-links');
    assert.equal(sources.children.length,mode==='prospeccao'?2:1);
    assert.equal(sources.children.at(-1).href,'https://www.gov.br/saude');
    assert.equal(sources.children[0].rel,'noopener noreferrer');
  }
});

test('long prospecting results and their safe sources survive navigation',async()=>{
  const storage=memoryStorage();
  const answer='Parceiros verificados. '.repeat(400);
  const first=setup(async()=>({ok:true,json:async()=>({answer,mode:'prospeccao',parts:[
    {url:'https://cooperrita.com.br/lojas',title:'[1] CooperRita'},
    {url:'javascript:alert(1)',title:'Unsafe'}]})}),storage,'fly-sources',true,{agentId:'ija-fly'});
  await first.chip.events.click(); await settle();
  const restored=setup(()=>{throw Error('No request expected');},storage,'fly-sources',true,{agentId:'ija-fly'});
  const bubble=restored.parts['[data-messages]'].children.at(-1);
  assert.equal(bubble.children[1].text,answer);
  const sources=bubble.children.find(child=>child.className==='azul-links');
  assert.equal(sources.children.length,1);
  assert.equal(sources.children[0].href,'https://cooperrita.com.br/lojas');
});


test('partner selection only saves chosen rows after an explicit click',async()=>{
  const preview={token:'signed-partners',rows:[{name:'Unidade A',city:'Itajubá'},{name:'Unidade B',city:'Pouso Alegre'}],save_url:'/agro/parceiros/importar-pesquisa',export_url:'/agro/parceiros/exportar-pesquisa',list_url:'/agro/parceiros'};
  const env=setup(async(url)=>({ok:true,json:async()=>url==='/api/azul/ajuda'?{answer:'Parceiros',mode:'prospeccao',partner_preview:preview}:{message:'1 parceiro salvo.'}}));
  await env.chip.events.click(); await settle();
  assert.equal(env.requests.length,1);
  const card=env.parts['[data-messages]'].children.at(-1).children.find(c=>c.className==='azul-export');
  card.children[3].children[0].checked=false;
  await card.children.find(c=>c.text==='Salvar selecionados no sistema').events.click(); await settle();
  const sent=JSON.parse(env.requests.at(-1).body);
  assert.deepEqual(sent,{token:'signed-partners',selected:[0]});
  assert.equal(env.requests.at(-1).headers['X-CSRFToken'],'token');
  assert.ok(card.children.some(c=>c.text==='1 parceiro salvo.'));
});

test('partner actions reject external destinations from restored data',async()=>{
 const env=setup(async()=>({ok:true,json:async()=>({answer:'Parceiros',partner_preview:{token:'x',rows:[{}],list_url:'https://evil.example',export_url:'/agro/parceiros/exportar-pesquisa'}})}));
 await env.chip.events.click(); await settle();
 assert.ok(env.parts['[data-messages]'].children.at(-1).children.every(c=>c.className!=='azul-export'));
});


function descendants(node) { return [node, ...node.children.flatMap(descendants)]; }
function renderedText(node) { return (node.text || '') + node.children.map(renderedText).join(''); }

test('assistant Markdown uses semantic headings, lists, emphasis and code without HTML execution',async()=>{
  const answer='## Visão geral\n\n**22 erros** em 24h.\n\n- Rota `main.upload`\n- <img src=x onerror=alert(1)>\n\n1. Conferir logs\n2. Testar correção\n\n```html\n<script>alert(1)</script>\n```';
  const env=setup(async()=>({ok:true,json:async()=>({answer,mode:'ia'})}));
  await env.chip.events.click();await settle();
  const content=env.parts['[data-messages]'].children.at(-1).children[1];
  const nodes=descendants(content);
  assert.equal(content.className,'azul-rich-text');
  assert.equal(nodes.filter(n=>n.tagName==='H3').length,1);
  assert.equal(nodes.filter(n=>n.tagName==='UL').length,1);
  assert.equal(nodes.filter(n=>n.tagName==='OL').length,1);
  assert.equal(nodes.filter(n=>n.tagName==='LI').length,4);
  assert.ok(nodes.some(n=>n.tagName==='STRONG' && n.text==='22 erros'));
  assert.ok(nodes.some(n=>n.tagName==='CODE' && n.text==='main.upload'));
  assert.ok(nodes.some(n=>n.tagName==='CODE' && n.text==='<script>alert(1)</script>'));
  assert.ok(!nodes.some(n=>['IMG','SCRIPT','A'].includes(n.tagName)));
  assert.ok(!renderedText(content).includes('##'));
  assert.ok(!renderedText(content).includes('**'));
});

test('formatted answers survive navigation while user Markdown remains literal',async()=>{
  const storage=memoryStorage(), answer='\\## Atenção\n\n\\- **Upload**\n\n1\\. Verificar `rota`';
  const env=setup(async()=>({ok:true,json:async()=>({answer,mode:'ia'})}),storage,'formatting',true);
  env.parts.textarea.value='## minha mensagem';
  env.parts.form.events.submit({preventDefault(){}});await settle();
  const user=env.parts['[data-messages]'].children.find(n=>n.className==='azul-message azul-user');
  assert.equal(user.children[0].text,'## minha mensagem');
  const restored=setup(()=>{throw Error('No request expected');},storage,'formatting',true);
  const content=restored.parts['[data-messages]'].children.at(-1).children[1];
  assert.ok(descendants(content).some(n=>n.tagName==='H3'));
  assert.ok(descendants(content).some(n=>n.tagName==='UL'));
  assert.ok(descendants(content).some(n=>n.tagName==='OL'));
  assert.ok(!renderedText(content).includes('##'));
});

test('board follow-ups only forward the filters, not private messages, draft links or titles',async()=>{
  const storage=memoryStorage();
  const response={mode:'kanban',answer:'Resumo reservado',kanban:{titulo:'Sprint privada'},
    kanban_context:{periodo:'atual',minhas:'1'},links:[{label:'Revisar',url:'/suporte-interno/quadro/nova?rascunho=secret'}]};
  const env=setup(async()=>({ok:true,json:async()=>response}),storage,'dev:1');
  env.chip.dataset.question='Tarefas de uma pessoa';
  await env.chip.events.click();await settle();
  assert.ok(!storage.getItem('azul-chat:dev:1').includes('rascunho=secret'));
  const same=setup(async()=>({ok:true,json:async()=>({mode:'local',answer:'Oi!'})}),storage,'dev:1');
  await same.chip.events.click();await settle();
  const payload=JSON.parse(same.requests[0].body);
  assert.deepEqual(payload.kanban_context,response.kanban_context);
  assert.deepEqual(payload.history,[]);
  assert.ok(!same.requests[0].body.includes('reservado'));
  await same.chip.events.click();await settle();
  assert.equal(JSON.parse(same.requests[1].body).kanban_context,undefined);
  const other=setup(async()=>({ok:true,json:async()=>({answer:'Oi!'})}),storage,'comum:2');
  assert.equal(storage.getItem('azul-chat:dev:1'),null);
  assert.ok(!JSON.stringify(other.parts['[data-messages]']).includes('privada'));
});

const pilot = {agentId:'azul'};
const screens = {dev_dashboard:'/dev'};
const openDev = {mode:'navigation',chat_key:'dev:1',answer:'Abrindo o painel.',open_screen:'dev_dashboard',
  links:[{label:'Painel DEV',url:'/dev'}]};
const reply = data => ({ok:true,json:async()=>({...data})});
const ask = (env, message='Abre o painel dev', options={}) => env.root.dispatchEvent({type:'azul:ask',detail:{message,...options}});

test('a current voice command stops the call and saves the mobile chat closed before opening the authorized screen once', async()=>{
  const storage=memoryStorage(), events=[];
  const env=setup(async()=>reply(openDev),storage,'dev:1',true,pilot,screens);
  env.window.matchMedia=()=>({matches:true});
  env.window.location.assign=path=>{
    const saved=JSON.parse(storage.getItem('azul-chat:dev:1'));
    assert.equal(saved.opened,false);
    assert.equal(saved.interrupted,false);
    assert.equal(saved.history.at(-1).content,openDev.answer);
    events.push(path);
  };
  env.root.azulVoice={isActive:()=>true,stop:()=>events.push('stop')};
  env.root.addEventListener('azul:reply',()=>events.push('speech'));
  env.document.events.input({target:env.parts.textarea});
  await ask(env,undefined,{voice:true});
  assert.deepEqual(events,['stop','/dev']);
  assert.equal(JSON.parse(env.requests[0].body).voice,true);
  const restored=setup(()=>{throw Error('No replay expected');},storage,'dev:1',false,pilot,screens);
  assert.equal(restored.parts['.azul-panel'].hidden,true);
  assert.equal(restored.requests.length,0);
  assert.deepEqual(restored.visits,[]);
  assert.ok(!storage.getItem('azul-chat:dev:1').includes('open_screen'));
});

test('the chat never auto-opens an arbitrary link, mismatched identity, unsupported response, or non-canonical path', async()=>{
  const badPaths=['https://evil.com','//evil.com','/\\evil.com','/path/../dev','/dev//x','/%2e%2e/dev','/dev?x=1','/dev#section','/api/dev'];
  for (const [data, map, identity=pilot, options={}] of [
    [{...openDev,mode:'ia'},screens], [{...openDev,chat_key:'other'},screens], [openDev,undefined],
    [openDev,screens,{agentId:'ija-fly'}], [openDev,screens,pilot,{intent:'kanban'}],
    [{...openDev,open_screen:'toString'},screens], [openDev,{dev_dashboard:'/other'}],
    [{...openDev,links:[]},screens], [{...openDev,links:openDev.links.concat(openDev.links)},screens],
    ...badPaths.map(url=>[{...openDev,links:[{label:'Dev',url}]},{dev_dashboard:url}])
  ]) {
    const env=setup(async()=>reply(data),memoryStorage(),'dev:1',false,identity,map);
    await ask(env,undefined,options);
    assert.deepEqual(env.visits,[]);
  }
});

test('an interrupted, hidden or closed chat and an ended call cannot move the tab on a late response', async()=>{
  for (const action of ['interrupt','hide','close','end']) {
    let release;
    const env=setup(()=>new Promise(resolve=>{release=resolve;}),memoryStorage(),'dev:1',false,pilot,screens);
    let active=true;
    env.root.azulVoice={isActive:()=>active,stop:()=>{active=false;}};
    const result=ask(env,undefined,{voice:true});
    if (action==='interrupt') env.root.dispatchEvent({type:'azul:interrupt'});
    if (action==='hide') { env.document.hidden=true; env.document.events.visibilitychange(); env.document.hidden=false; }
    if (action==='close') { env.parts['[data-close]'].events.click(); env.root.dispatchEvent({type:'azul:open'}); }
    if (action==='end') active=false;
    release(reply(openDev)); await result;
    assert.deepEqual(env.visits,[],action);
  }
});

test('editing another form keeps the current screen and shows an explicit shortcut instead', async()=>{
  const env=setup(async()=>reply(openDev),memoryStorage(),'dev:1',false,pilot,screens);
  env.document.events.change({target:{form:{}}});
  await ask(env);
  assert.deepEqual(env.visits,[]);
  const bubble=env.parts['[data-messages]'].children.at(-1);
  assert.match(renderedText(bubble),/salve/);
  assert.equal(descendants(bubble).find(n=>n.tagName==='A').href,'/dev');
});

test('a spoken command preserves an unsent draft and offers the link without changing screens', async()=>{
  const env=setup(async()=>reply(openDev),memoryStorage(),'dev:1',false,pilot,screens);
  env.parts.input.value='Rascunho privado';
  env.root.azulVoice={isActive:()=>true,stop(){}};
  await ask(env,undefined,{voice:true});
  assert.equal(env.parts.input.value,'Rascunho privado');
  assert.ok(!env.requests[0].body.includes('Rascunho privado'));
  assert.deepEqual(env.visits,[]);
  assert.match(renderedText(env.parts['[data-messages]'].children.at(-1)),/mensagem por enviar/);
});

test('navigation choices stay in memory for just the next turn in the same conversation', async()=>{
  const question={mode:'navigation',chat_key:'dev:1',answer:'Qual painel?',navigation_context:'private-choice',links:openDev.links};
  for (const action of ['followup','reset','thread','intent','reload']) {
    const storage=memoryStorage();
    let first=true;
    let env=setup(async()=>{
      if (!first) return reply(openDev);
      first=false;
      return reply(question);
    },storage,'dev:1',false,pilot,screens);
    let detail;
    env.root.addEventListener('azul:reply',event=>{detail=event.detail;});
    await ask(env,'Abre o painel');
    assert.equal(detail.navigationQuestion,question.answer);
    assert.ok(!storage.getItem('azul-chat:dev:1').includes('private-choice'));
    assert.deepEqual(env.visits,[]);
    if (action==='reset') env.parts['[data-clear]'].events.click();
    if (action==='thread') env.parts['[data-new]'].events.click();
    if (action==='reload') env=setup(async()=>reply(openDev),storage,'dev:1',false,pilot,screens);
    await ask(env,'A primeira',action==='intent'?{intent:'attention_today'}:{});
    if (action==='followup') {
      assert.equal(JSON.parse(env.requests.at(-1).body).navigation_context,'private-choice');
      assert.deepEqual(env.visits,['/dev']);
      await ask(env,'Painel DEV');
    }
    assert.equal(JSON.parse(env.requests.at(-1).body).navigation_context,undefined);
  }
});

test('a voice command arms the verified destination before loading it and skips ordinary stop', async()=>{
  const env=setup(async()=>reply(openDev),memoryStorage(),'dev:1',true,pilot,screens);
  const events=[];
  env.root.azulVoice={isActive:()=>true,stop:()=>events.push('stop'),
    prepareNavigation(path){ events.push('continue '+path);return true; }};
  env.window.location.assign=path=>events.push('visit '+path);
  await ask(env,undefined,{voice:true});
  assert.deepEqual(events,['continue /dev','visit /dev']);
});

function withReader(page=false) {
  const storage=memoryStorage();
  let active=false, captures=0;
  const env=setup(async(_,options)=>{
    const {message,screen,intent}=JSON.parse(options.body);
    if (message==='Abre o painel dev') return reply(openDev);
    if (screen || intent) return reply({answer:'Indicador temporário',mode:'screen',chat_key:'dev:1',links:[]});
    return reply({answer:'Em modo comum',mode:'guided'});
  },storage,'dev:1',page,pilot,screens);
  env.root.azulScreen={
    enabled:()=>active,
    setEnabled(value) { active=value; if (!value) env.root.dispatchEvent({type:'azul:screen-off'}); },
    snapshot() { return {lines:['Painel '+ ++captures]}; }
  };
  return Object.assign(env,{storage,last:()=>JSON.parse(env.requests.at(-1).body),captures:()=>captures});
}

test('opt-in is explicit and fresh screen data and follow-ups stay out of storage, threads and regular history', async()=>{
  const env=withReader();
  await ask(env,'Como cadastrar um item?');
  assert.equal(env.last().screen,undefined);
  await ask(env,'Como posso ler a tela?');
  assert.equal(env.captures(),0);
  await ask(env,'O que você está vendo na minha tela?');
  assert.equal(env.last().intent,'screen_help');
  assert.equal(env.last().screen,undefined);
  await ask(env,'Ei Azul, lê essa tela pra mim!',{voice:true});
  assert.deepEqual(env.last().screen,{lines:['Painel 1']});
  assert.equal(env.last().voice,true);
  assert.deepEqual(env.last().history,[]);
  await ask(env,'Quantos registros aparecem?');
  assert.deepEqual(env.last().screen,{lines:['Painel 2']});
  assert.equal(env.last().screen_question,'Ei Azul, lê essa tela pra mim!');
  assert.equal(env.last().kanban_context,undefined);
  assert.ok(renderedText(env.parts['[data-messages]']).includes('Indicador temporário'));
  await ask(env,'Azul, para de ler a tela.',{voice:true});
  assert.equal(env.last().intent,'stop_screen');
  assert.equal(env.last().screen,undefined);
  assert.equal(env.captures(),2);
  await ask(env,'O que posso acessar?');
  assert.equal(env.last().screen,undefined);
  assert.ok(env.last().history.some(item=>item.content==='Como cadastrar um item?'));
  assert.doesNotMatch(JSON.stringify(env.last()),/Indicador temporário|registros aparecem|Painel 2/);
  env.parts['[data-new]'].events.click();
  assert.doesNotMatch(env.storage.getItem('azul-chat:dev:1'),/Indicador temporário|registros aparecem|Painel 2|lê essa tela/);
});

test('turning off, closing, clearing or changing a thread ends access to the previous question',async()=>{
  for(const action of ['[data-close]','[data-clear]','[data-new]','toggle']) {
    const env=withReader();
    await ask(env,'Ative a leitura da tela');
    assert.equal(env.root.azulScreen.enabled(),true);
    if(action==='toggle') env.root.azulScreen.setEnabled(false);
    else env.parts[action].events.click();
    assert.equal(env.root.azulScreen.enabled(),false,action);
    await ask(env,'Azul, leia a minha tela');
    assert.equal(env.last().screen_question,'');
    await ask(env,'Desligue a leitura de tela');
    assert.equal(env.last().intent,'stop_screen');
  }
});

test('reader never collects the chat itself and keeps authorized navigation available',async()=>{
  const env=withReader(true);
  await ask(env,'Azul, leia a tela');
  assert.equal(env.captures(),0);
  assert.deepEqual(env.last().screen,{lines:[]});
  await ask(env,'Abre o painel dev');
  assert.deepEqual(env.visits,['/dev']);
  assert.equal(env.captures(),0);
});

test('missing permission or a different identity cannot enable a reader injected in the DOM',async()=>{
  for(const identity of [pilot,{agentId:'ija-fly'}]) {
    const env=setup(async()=>reply({answer:'Resposta',mode:'guided'}),memoryStorage(),'dev:1',false,
      identity,identity===pilot ? undefined : screens);
    env.root.azulScreen={setEnabled:()=>assert.fail('reader enabled'),enabled:()=>true,
      snapshot:()=>assert.fail('captured')};
    await ask(env,'Azul, leia a tela');
    assert.equal(JSON.parse(env.requests[0].body).screen,undefined);
  }
});

function actionChat(result) {
  const storage=memoryStorage(),events=[];
  const env=setup(async()=>reply({mode:'action',chat_key:'dev:1',answer:'Comando concluído.'}),
    storage,'dev:1',false,{agentId:'azul',actionPage:'estoque_listar',page:'/estoque'},
    {estoque_listar:'/estoque',estoque_novo:'/estoque/novo',dev_dashboard:'/dev'});
  env.root.dispatchEvent({type:'azul:open'});
  const voiceTurn=message=>env.root.dispatchEvent({type:'azul:ask',detail:{message,voice:true},owned:true});
  env.root.azulVoice={isActive:()=>true, ownsTurn:event=>event.owned===true,
    prepareNavigation:path=>{events.push(path);return true;},stop(){}};
  env.root.azulCommands={handle(){events.push('handle');return result;},cancel(){}};
  env.root.addEventListener('azul:reply',event=>events.push(event.detail.mode));
  return {...env,events,storage,voiceTurn};
}

test('only the original microphone turn can operate a control and no field value reaches chat or screen reading',async()=>{
  const env=actionChat({code:'filled',message:'Campo preenchido.'});
  await ask(env,'Preencha o modelo com texto',{voice:true});
  await ask(env,'Preencha o modelo com texto');
  assert.ok(!env.events.includes('handle'));
  env.root.azulScreen={enabled:()=>true,snapshot:()=>assert.fail('no screen data on an action')};
  await env.voiceTurn('Preencha o modelo com RASCUNHO PRIVADO');
  assert.deepEqual(env.events.slice(-2),['handle','action']);
  const sent=JSON.parse(env.requests.at(-1).body);
  assert.equal(sent.message,'Comando de voz');
  assert.equal(sent.intent,'voice_action');
  assert.equal(sent.feedback,'filled');
  assert.deepEqual(sent.history,[]);
  assert.equal(sent.screen,undefined);
  assert.doesNotMatch(JSON.stringify(sent),/PRIVADO/);
  assert.doesNotMatch(env.storage.getItem('azul-chat:dev:1'),/PRIVADO|Campo preenchido|Comando de voz/);
});

test('filter handoff keeps query on the destination only and protects unrelated edits',async()=>{
  const response={navigate:'/estoque?q=H%C3%A9lice',code:'selected',message:'Aplicando filtros.'};
  const env=actionChat(response);
  env.document.events.input({target:{form:{method:'get'}}});
  await env.voiceTurn('Filtre por Hélice');
  assert.deepEqual(env.visits,[response.navigate]);
  assert.deepEqual(env.events,['handle','/estoque']);
  assert.equal(env.requests.length,0);
  assert.doesNotMatch(env.storage.getItem('azul-chat:dev:1'),/Hélice|%C3/);
  for(const change of ['draft','other']) {
    const blocked=actionChat(response);
    if(change==='draft') blocked.parts.input.value='draft';
    else blocked.document.events.input({target:{form:{method:'post'}}});
    await blocked.voiceTurn('Clique em Filtrar');
    assert.deepEqual(blocked.visits,[]);
    assert.equal(JSON.parse(blocked.requests[0].body).feedback,'draft');
  }
});

test('only a reviewed create link can change paths and replies from chat can never operate controls',async()=>{
  const valid=actionChat({navigate:'/estoque/novo'});
  await valid.voiceTurn('Clique em nova peça');
  assert.deepEqual(valid.visits,['/estoque/novo']);
  for (const path of ['https://example.org/estoque','//evil.invalid','/estoque/novo?admin=1','/dev','/logout','/api/azul']) {
    const env=actionChat({navigate:path});
    await env.voiceTurn('Clique no botão');
    assert.deepEqual(env.visits,[]);
    assert.equal(JSON.parse(env.requests[0].body).feedback,'changed');
  }
});
