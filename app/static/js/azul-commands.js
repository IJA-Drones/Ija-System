/* A single, explicit voice command against the current page's reviewed controls.
   Work from the original utterance for field values. Never act on rendered text. */
(() => {
  'use strict';
  const fold = text => text.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
  const words = text => fold(text).match(/[a-z0-9]+/g) || [];
  const name = text => words(text).join(' ');
  const aliases = {
    'filtros':['filtro','filtros de busca','filtros de pesquisa','mostrar filtros'],
    'limpar filtros':['limpar','limpar filtro','limpa filtros'],
    'nova peca':['adicionar peca','cadastrar peca'], 'nova tarefa':['nova tarefa interna','adicionar tarefa'],
    'buscar peca ou modelo':['busca','buscar','pesquisa','nome da peca'],
    'prateleira local':['prateleira','local','localizacao'],
    'modelo da peca':['modelo','nome da peca'], 'quantidade':['qtd','quantia'],
    'codigo dji':['codigo','part number'], 'observacoes':['observacao','obs'],
    'o que fazer':['descricao','descricao da tarefa'], 'titulo':['titulo da tarefa'],
    'como conferir a entrega':['criterios','criterios de aceite'],
    'origem da demanda':['canal','origem'], 'tipo de tarefa':['tipo','origem'],
    'pendencias':['pendencia'], 'responsavel':['atribuicao'], 'status':['situacao'],
    'data agendamento de':['de','data inicial','data de inicio','inicio'],
    'data agendamento ate':['ate','data final','data de fim','fim'],
    'aba erros':['erros'], 'aba presenca':['presenca'], 'aba operacao':['operacao'],
    'aba infra':['infra','infraestrutura','aba infraestrutura'],
    'proximo':['proximo mes','mes seguinte'], 'anterior':['mes anterior']
  };
  function names(item) {
    const label = name(item.label);
    return [label, ...(aliases[label] || []), ...(item.kind === 'filter' ?
      ['filtrar','aplicar','aplicar filtros','aplicar filtro','aplicar os filtros','buscar'] : [])];
  }
  const units = 'zero um dois tres quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis dezessete dezoito dezenove'.split(' ');
  const tens = 'vinte trinta quarenta cinquenta sessenta setenta oitenta noventa'.split(' ');
  function number(value) {
    const key = name(value).replace(/^uma$/, 'um').replace(/^duas$/, 'dois');
    if (/^\d+$/.test(value)) return value;
    const unit = units.indexOf(key);
    if (unit >= 0) return String(unit);
    if (key === 'cem') return '100';
    const [ten, one, extra] = key.split(' e ');
    if (extra !== undefined || !tens.includes(ten) || (one && !units.slice(1,10).includes(one))) return '';
    return String((tens.indexOf(ten) + 2) * 10 + (one ? units.indexOf(one) : 0));
  }
  function date(value) {
    const relative = {hoje:0, ontem:-1, amanha:1};
    const key = name(value);
    if (Object.hasOwn(relative,key)) {
      const day = new Date();
      day.setDate(day.getDate() + relative[key]);
      return [day.getFullYear(),day.getMonth()+1,day.getDate()].map(n => String(n).padStart(2,'0')).join('-');
    }
    const parts = value.match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/);
    return parts ? parts[3]+'-'+parts[2].padStart(2,'0')+'-'+parts[1].padStart(2,'0') : value;
  }
  const greeting = /^(?:(?:ah+|eh+|e|hum+|hm+|olha|entao|ok|ei|oi|ola|azul|por favor) )+/;
  const prefix = /^(?:(?:voce |vc )?(?:pode|poderia|consegue|da pra|tem como) |(?:eu )?(?:quero|queria|preciso|gostaria) que (?:voce|vc) )?(?:me )?/;
  const verbs = /^(clic(?:a|ar)|clique|apert[ae]|pression[ae]|toc[ae]|toque|acion[ae]|preench[ae]|preencher|digit[ae]|escrev[ae]|coloc[ae]|coloque|colocar|poe|bota|defin[ae]|selecione|seleciona|selecionar|escolh[ae]|marque|marca|desmarque|desmarca|filtr[ae]|filtrar|aplic[ae]|aplique|aplicar|busc[ae]|busque|pesquis[ae]|limp[ae])(?: |$)/;
  const dangerous = /^(?:salv[ae]|salvar|confirmar e criar|cadastr[ae]|envie|enviar|envi[ae]|exclu[ai]|excluir|apague|apagar|apaga|delet[ae]|remov[ae]|publicar|publique|export[ae]|exportar|baix[ae]|baixar|transferir|pagar|finaliz[ae])(?: |$)/;
  const confirmation = /^(?:confirmo a substituicao|confirmar substituicao|pode substituir|sim pode substituir|substituir o valor)$/;
  const cancelled = /^(?:nao|cancelar|cancela|cancele|deixa pra la|nao substitua)$/;
  // A new request must not become the value of the last field.
  const newRequest = /^(?:(?:eu )?(?:quero|queria|preciso|gostaria de) )?(?:me )?(?:abr[ae]|abrir|abrisse|acess[ae]|acessar|lev[ae]|levar|va|vai|ir|entr[ae]|entrar|mostr[ae]|mostrar|coloc[ae]|colocar|naveg[ae]|navegar)\b/;
  const failures = {
    missing:'Não encontrei esse controle disponível nesta tela.',
    invalid:'Confira o valor ou as opções do campo e tente novamente.',
    ambiguous:'Há mais de uma opção. Diga o nome completo do campo ou botão.',
    manual:'O envio, a exclusão e o download ficam com você. Posso preencher o formulário.',
    changed:'O controle mudou ou está indisponível. Peça novamente.',
    single:'Faça um pedido por vez, indicando o campo ou o botão.',
    expired:'Não há uma substituição pendente. Faça o pedido novamente.',
    cancelled:'Tudo bem, mantive o valor anterior.'
  };
  const feedback = (code, message) => ({code, message:message || failures[code]});
  // Skip matched words without lowercasing, transliterating or rewriting the dictated value.
  function skip(text, count) {
    if (!count) return text;
    const run = Array.from(text.matchAll(/[\p{L}\d]+/gu))[count-1];
    return run ? text.slice(run.index + run[0].length).replace(/^[\s,:=]+/,'') : '';
  }
  function parse(text) {
    const raw = text.normalize('NFC').trim().replace(/[.!?]+$/,'').replace(/[, ]+(?:por favor|pra mim|para mim)$/i,'').trim();
    const original = name(raw);
    if (confirmation.test(original.replace(/^(?:azul )?/,''))) return {body:'confirmo a substituicao'};
    const body = original.replace(greeting, '').replace(prefix, '');
    if (/^(?:quais (?:comandos|botoes|campos)|o que (?:eu )?posso (?:preencher|clicar|filtrar)|comandos de voz|como (?:eu )?posso interagir)\b/.test(body) ||
        /^(?:vamos )?preench(?:a|e|er) (?:o |esse |este )?formulario$/.test(body)) return {code:'help'};
    if (dangerous.test(body)) return {code:'manual'};
    const verb = body.match(verbs)?.[1];
    const filters = /^(?:abr[ae]|abrir|mostr[ae]|expand[ae]|exib[ae]) (?:os? )?filtros?(?: de busca)?$/.test(body);
    if (!verb && !filters) return {body,raw};
    if (filters) return {kind:'button', target:'filtros', expand:true};
    if (/\b(?:e depois|e (?:clique|clica|salve|salva|envie|apague|preencha|coloque|selecione|aplique)|se voce|caso|nao (?:clique|preencha))\b/.test(body)) return {code:'single'};
    if (/^(?:limp)/.test(verb)) {
      return /^(?:limp[ae]) (?:os? )?filtros?$/.test(body) ? {kind:'button',target:'limpar filtros'} : {code:'manual'};
    }
    let target = body.slice(verb.length).trim();
    if (/^(?:clic|cliq|apert|pression|toc|toque|acion)/.test(verb)) {
      target = target.replace(/^(?:em |no |na |o |a )?(?:botao (?:de |do |da )?)?(?:o |a )?/,'');
      return dangerous.test(target) ? {code:'manual'} : {kind:'button', target};
    }
    if (/^(?:des)?mar/.test(verb)) return {kind:'check', target:target.replace(/^(?:a |o )?(?:opcao |modelo )?/,''), value:String(!verb.startsWith('des'))};
    const filter = /^(?:filtr|apli|bus|pesq)/.test(verb);
    const search = /^(?:bus|pesq)/.test(verb);
    if (filter && !search && /^(?:(?:(?:os?|um) )?filtros?)?$/.test(target)) return {kind:'filter'};
    if (/^(?:coloc|coloq|poe|bota)/.test(verb) && /^(?:na|no|pra|para|em|na tela|no painel) /.test(target)) return {body,raw};
    const rest = skip(raw,words(original).length - words(body).length + 1);
    const trimmed = target.replace(/^(?:o estoque |as tarefas |os itens |a tabela )?(?:o |os |a |as |um )?(?:filtros? )?(?:por |de |do |da |pela |pelo |no |na |em )?(?:so |apenas )?(?:os |as |o |a )?(?:campo |opcao )?/,'');
    return {kind:'input',filter,search, target:trimmed, raw:skip(rest,words(target).length-words(trimmed).length)};
  }
  function optionsFor(item, value) {
    let key = name(value).replace(/^(?:opcao |pecas |itens )/,'')
      .replace(/^reservad[ao]s?$/,'reservada').replace(/^disponiveis$/,'disponivel')
      .replace(/^indisponiveis$/,'indisponivel').replace(/^baixad[ao]s?$/,'baixada');
    if (item.label === 'Mês') {
      const month = 'janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro'.split(' ').indexOf(key);
      if (month >= 0) key = String(month+1);
      if (/^\d{1,2}$/.test(key)) key = key.padStart(2,'0');
    }
    return item.options.filter(label => name(label) === key);
  }
  function findField(cmd, controls) {
    const fields = controls.filter(c => ['field','select'].includes(c.kind) && (!cmd.filter || c.filter));
    const matches = [];
    for (const item of fields) {
      for (const label of names(item)) {
        let value;
        if (cmd.target === label || cmd.target.startsWith(label+' ')) {
          value = skip(cmd.raw,words(label).length).replace(/^(?:com(?: o valor| o texto)?|para|como|igual a|em|por|valor)\s+/i,'');
        } else {
          const suffix = [' no ',' na ',' em ',' para ',' no campo ',' na opcao ',' em campo '].find(part => cmd.target.endsWith(part+label));
          if (!suffix) continue;
          const count = words(cmd.target).length - words(suffix + label).length;
          const first = Array.from(cmd.raw.matchAll(/[\p{L}\d]+/gu))[count];
          value = cmd.raw.slice(0, first?.index).trim();
        }
        matches.push({item,value,weight:label.length});
      }
    }
    if (matches.length) {
      const best = matches.sort((a,b) => b.weight-a.weight)[0];
      return matches.some(m => m.weight === best.weight && m.item !== best.item) ? feedback('ambiguous') : best;
    }
    const byOption = fields.filter(c => c.kind === 'select' && optionsFor(c,cmd.target).length);
    if (byOption.length > 1) return feedback('ambiguous');
    if (byOption.length) return {item:byOption[0],value:cmd.target};
    const searches = fields.filter(c => c.type === 'search');
    if (cmd.search && searches.length === 1 && cmd.raw) return {item:searches[0], value:cmd.raw};
    return feedback('missing');
  }

  for (const root of document.querySelectorAll('[data-azul-help]')) {
    const ui = root.azulActions;
    if (!ui || !root.dataset.actionPage || root.dataset.agentId !== 'azul') continue;
    let pending = null, timer = null, version = 0;
    function cancel() {
      version++;
      clearTimeout(timer);
      pending = null;
      ui.clear();
    }
    function waitFor(entry, code, message) {
      pending = entry;
      timer = setTimeout(cancel, 30000);
      return feedback(code, message);
    }
    function perform(item, plan) {
      const result = ui.execute(plan);
      const code = item.kind === 'button' ? 'clicked' : item.kind === 'field' ? 'filled' : 'selected';
      return {code:result.ok ? code : 'changed', message:result.message, navigate:result.ok && result.navigate};
    }
    function fill(item, value, apply) {
      if (!value) return waitFor({item,apply},'value','Qual valor devo colocar em “'+item.label+'”?');
      if (item.kind === 'select') {
        const options = optionsFor(item,value);
        if (options.length !== 1) return feedback(options.length ? 'ambiguous' : 'invalid');
        value = options[0];
      }
      if (item.type === 'number') value = number(value.replace(/^(?:o )?(?:valor|número|numero) /i,''));
      if (item.type === 'date') value = date(value);
      if (!value || /[<>@\\]|\b(?:senha|password|cpf|cnpj|token|api.key|https?)\b/i.test(value)) return feedback('invalid');
      const plan = {id:item.id, value, ...(apply ? {apply:true} : {})};
      if (item.occupied) return waitFor({item,plan},'confirm','“'+item.label+'” já tem conteúdo. Diga “confirmo a substituição” ou “cancelar”.');
      return perform(item,plan);
    }
    function handle(text, expanded = false) {
      const current = ++version;
      const cmd = parse(text);
      const previous = pending;
      pending = null;
      clearTimeout(timer);
      try {
        if (previous && cancelled.test(cmd.body)) return feedback('cancelled');
        if (confirmation.test(cmd.body)) return previous?.plan ? perform(previous.item, previous.plan) : feedback('expired');
        if (cmd.code === 'help') {
          const labels = ui.catalog().filter(item => item.kind !== 'check').map(item => item.label);
          return feedback('help',labels.length ? 'Você pode usar ' + labels.slice(0,8).join(', ') + '.' : undefined);
        }
        if (cmd.code) return feedback(cmd.code);
        if (!cmd.kind) {
          if (!previous) return null;
          if (previous.plan) return feedback('cancelled');
          if (!cmd.raw || newRequest.test(cmd.body) || /^(?:nao|sim|como|qual|quais|onde|leia|o que|por que)\b/.test(cmd.body)) return feedback('cancelled');
          return fill(previous.item,cmd.raw,previous.apply);
        }
        let controls = ui.catalog();
        if (cmd.search && !controls.some(item => item.type === 'search')) return null;
        const expander = controls.find(item => item.expand);
        if (expander && (cmd.filter || cmd.kind === 'filter')) {
          if (expanded) return feedback('changed');
          const opened = ui.execute({id:expander.id});
          if (!opened.ok) return feedback('changed', opened.message);
          if (opened.ready) {
            const href = window.location.href;
            return opened.ready.then(shown => {
              if (current !== version) return null;
              if (!shown || href !== window.location.href || root.dataset.voiceState !== 'waiting') return feedback('changed');
              return handle(text,true);
            });
          }
          controls = ui.catalog();
        }
        if (cmd.kind === 'input') {
          const match = findField(cmd,controls);
          if (match.code) return match;
          return fill(match.item,match.value,cmd.filter);
        }
        const matches = controls.filter(item => cmd.kind === 'filter' ? item.kind === 'filter'
          : (item.kind === cmd.kind || cmd.kind === 'button' && item.kind === 'filter') && names(item).includes(cmd.target));
        if (matches.length !== 1) return feedback(matches.length ? 'ambiguous' : 'missing');
        const item = matches[0];
        if (cmd.expand && !item.expand) return feedback('changed','Os filtros já estão abertos.');
        return perform(item, {id:item.id, ...(cmd.kind === 'check' ? {value:cmd.value} : {})});
      } catch (_) {
        return feedback('changed');
      } finally {
        if (!pending) ui.clear();
      }
    }
    root.addEventListener('azul:access-changed',cancel);
    root.addEventListener('azul:close',cancel);
    window.addEventListener('pagehide',cancel);
    root.azulCommands = {handle,cancel};
  }
})();
