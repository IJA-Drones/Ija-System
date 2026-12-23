# Administração da AZUL

Na página **AZUL**, o perfil **dev** encontra o botão **Configurações**, que abre `/azul/configuracoes`. Os endpoints de configuração e consumo exigem login e o perfil dev no servidor; permissões da Central TI não delegam esse controle a outros perfis.

## Controles disponíveis

- **Comportamento:** som global, ditado, conversa por voz, pausa da geração paga e pesquisa nas fontes oficiais existentes.
- **Contexto:** informações complementares internas e públicas, em campos separados, com até 6.000 caracteres cada. O contexto interno não é enviado ao atendimento público de saúde. Nome AZUL, escopo, fontes e autorização continuam obrigatórios no código.
- **Modelos:** modelos de resposta interna e pública, narração, transcrição e voz. O catálogo limita as escolhas às integrações compatíveis. A chave permanece no ambiente do servidor.
- **Limites:** tokens máximos de saída, tamanho da pergunta, operações diárias por canal, operações de áudio por usuário/sessão, tempo e número de falas por ligação e duração máxima de cada fala.
- **Gastos:** teto diário e mensal estimado em reais. Zero significa ausência de um teto monetário adicional. Para quotas de operações, zero bloqueia novas gerações daquele tipo.
- **Tarifas e câmbio:** valores editáveis por modelo e data de referência. Os valores iniciais foram consultados na [tabela oficial da OpenAI](https://developers.openai.com/api/docs/pricing), nos modelos de [transcrição](https://developers.openai.com/api/docs/models/gpt-transcribe) e [transcrição mini](https://developers.openai.com/api/docs/models/gpt-4o-mini-transcribe), e na [PTAX do Banco Central](https://ptax.bcb.gov.br/ptax_internet/consultarUltimaCotacaoDolar.do). A referência inicial é 11/11/2026 para tarifas e R$ 5,5840 por dólar, PTAX de venda de 10/11/2026.

As alterações são versionadas. Salvar uma tela desatualizada retorna conflito, preservando o formulário. O histórico registra responsável, data, versão e nomes dos campos alterados, sem duplicar o conteúdo dos contextos.

## Som global

Somente **dev** e **estagiário dev** com sessão iniciada e acesso à Azul podem ouvir gravações e narrações, ditar mensagens e conversar por voz, inclusive no Portal do Cidadão. Os controles e as cotas de áudio não liberam outros perfis. O chat por texto continua disponível conforme as permissões de cada canal.

Desativar **Som do chatbot** bloqueia novas ofertas e pedidos de narração e desliga a saída de áudio da interface, incluindo gravações e guias. Chats abertos atualizam a política a cada dez segundos e também antes de iniciar ou reproduzir uma fala. A ligação ativa é interrompida; o ditado pode continuar disponível, conforme sua configuração própria. Áudio já baixado não pode ser removido de um dispositivo, mas a interface atualizada interrompe sua reprodução.

Os limites de tempo/falas chegam ao navegador pela política e também são validados nas etapas aplicáveis do servidor. As chaves `AZUL_VOICE_ENABLED=0` e `AZUL_CONVERSATION_ENABLED=0` do ambiente continuam como desligamentos de emergência, mesmo que o painel esteja habilitado.

Pausar a geração paga mantém os guias, as respostas locais e as gravações disponíveis, conforme os demais controles. Perguntas fora do escopo continuam bloqueadas antes da chamada ao modelo. Nenhuma configuração concede ferramentas, altera vínculos ou amplia o acesso do usuário a registros.

## Navegação por voz e texto no piloto DEV

Na página da Azul ou no chat lateral, use **Conversar por voz** e peça “Azul, me leva pro painel Dev” ou “Abre o Kanban”. Também é possível escrever o pedido. **Ditar mensagem** continua preenchendo o campo para revisão. Nesse modo, a tela só pode abrir depois que você enviar a mensagem.

- A Azul aguarda cerca de 1,5 segundo de pausa e dá mais tempo para uma palavra final em volume baixo. Para concluir antes, toque em **Enviar fala**.
- Se a Azul ouvir apenas “abra”, ela pergunta qual tela você quer. Responda “Kanban”, por exemplo. Se ouvir apenas um nome ou reconhecer um nome parecido, ela pede confirmação. Diga “pode abrir” ou “cancelar”.
- Se a fala continuar incerta, a Azul pede para repetir. A chamada pode exibir o trecho curto reconhecido, exceto nas telas com comandos de formulário. A narração desse pedido usa uma frase fixa e segue as cotas e o cache de áudio.
- “Em que tela eu estou?” identifica a página quando ela consta no menu autorizado. “Quais telas você consegue abrir?” traz exemplos para a conta.
- Se houver mais de uma tela com o mesmo nome, como Clientes, responda “a do Agro”, “a primeira” ou “cancelar”. A escolha vale por dois minutos, somente na sessão e no acesso que receberam as opções. A interface a descarta ao mudar de conversa ou recarregar.
- Nomes e apelidos conhecidos funcionam sem geração de texto. Para descrições como “me leva na parte do sistema que mostra se os serviços estão funcionando”, a IA pode sugerir uma tela autorizada. Só depois de uma confirmação, como “pode abrir”, a Azul navega. A transcrição, a narração e as sugestões com IA continuam sujeitas aos controles e cotas existentes.
- A tela abre na mesma aba. Se detectar edição em outro formulário ou uma mensagem por enviar, a Azul mostra um atalho para você decidir quando sair.

O piloto exige login como DEV ou estagiário DEV e acesso à Azul. A Central de TI e os vínculos de cada módulo continuam valendo. A Azul pode levar a uma página do Agro quando autorizada. O IJA Fly, o login e o Portal do Cidadão ficam fora do piloto.

O servidor usa o catálogo de telas do guia prático e os destinos adicionais revisados em `navigation_catalog.py`. A interface confere o identificador e o caminho com o menu recebido no carregamento. A navegação só abre páginas internas por GET. A Azul não executa instruções do modelo, envia formulários de cadastro, altera registros ou inicia downloads. Não há nova tabela nem gravação de áudio para aprender a voz do usuário.

### Conversa entre telas

Durante uma chamada, peça “Azul, abre o Kanban” ou siga um link interno do catálogo na mesma aba. A captura pausa enquanto a página carrega. Aguarde **Estou ouvindo** antes de voltar a falar. A Azul confere o destino, a sessão, o acesso e a política de áudio, retoma a escuta e mantém o tempo e o número de falas que restavam. Se o navegador exigir uma interação, toque em **Retomar**.

Toque em **Silenciar** para desligar o microfone sem encerrar a conversa. A Azul descarta a fala em andamento e ignora uma transcrição que ainda não chegou ao chat. Se ela já estiver respondendo, você continuará ouvindo a resposta. O microfone fica silenciado mesmo ao mudar de tela. Toque em **Reativar** para falar de novo. O tempo da chamada continua contando.

A retomada usa um marcador de uso único com validade de 20 segundos na própria aba. Ele contém os caminhos de origem e destino sem parâmetros, identificadores da sessão e da conversa, limites de tempo e falas, estado do microfone e opção de leitura. Ele não contém áudio nem trechos da tela. **Encerrar**, trocar de aba, atualizar, voltar pelo histórico ou mudar de conta interrompe a chamada. O ditado não é retomado automaticamente.

### Leitura da tela

1. Na tela de estoque, por exemplo, diga “Azul, leia a tela” ou ative **Ler tela** e pergunte “Quais peças estão com saldo baixo?”.
2. Com **Lendo tela** ativo, role a página ou mude os filtros e pergunte de novo. Durante a chamada, a leitura acompanha a navegação entre telas compatíveis. A página de conversa da Azul não lê o próprio chat.
3. Diga “Pare de ler a tela” ou toque em **Lendo tela** para continuar conversando sem compartilhar. Encerrar a chamada, fechar o painel ou iniciar outra conversa também desliga a leitura.

A opção começa desligada. A cada pergunta o navegador coleta até 50 linhas de texto visível, com até 240 caracteres por linha e 5.000 no total. Podem entrar títulos, indicadores, colunas do Kanban e células de tabelas permitidas. Campos digitados e conteúdo oculto, coberto ou fora da área visível ficam de fora. A Azul não captura imagens, vídeos, outras abas ou o computador. Gráficos sem rótulos em texto podem ficar de fora. Páginas de credenciais, auditoria, backups e relatos de saúde não oferecem a leitura.

Quando a análise está ativa, a OpenAI recebe a pergunta, os trechos filtrados, o nome da tela e, quando útil, a pergunta anterior feita nessa tela. A análise usa o modelo interno e as cotas existentes, sem ferramentas de ação ou consulta adicional. A narração segue os controles de áudio da Azul. Os filtros procuram dados pessoais e credenciais, mas não identificam todos os casos. Desligue a leitura antes de consultar informações sensíveis.

As perguntas e respostas dessa leitura aparecem no chat atual e ficam fora do histórico salvo na aba. O conteúdo é parcial. Confira se o indicador representa um total ou somente as linhas visíveis. Com a geração de IA desligada, a leitura por texto mostra apenas um trecho local filtrado.

### Interação por voz

Com **Conversar por voz** ativo, diga um comando de cada vez. A leitura da tela pode ficar desligada. Pergunte “Quais comandos posso usar aqui?” para receber exemplos. As ações funcionam durante a conversa por voz de DEV e estagiário DEV em telas compatíveis, conforme as permissões da conta. Uma mensagem digitada, o ditado e as respostas da IA não acionam esses controles.

| Tela | Experimente dizer |
| --- | --- |
| Estoque | “Filtre por status reservada”, “Limpe os filtros”, “Clique em Nova peça” |
| Nova peça | “Preencha o modelo da peça com Hélice DJI”, “Coloque três em quantidade” |
| Kanban | “Clique em Filtros”, “Filtre por minhas tarefas”, “Clique em Nova tarefa” |
| Nova tarefa | “Preencha o título com Revisar a agenda”, “Preencha a descrição” |
| Agenda | “Clique em Hoje”, “Filtre por data inicial 10/04/2026” |
| Solicitações | “Clique em Filtros”, “Selecione status pendente”, “Aplique os filtros” |
| Clientes | “Clique em Filtros”, “Selecione Mais recentes”, “Clique em Filtrar” |
| Painel DEV | “Clique na aba Erros”, “Clique em Limpar filtros” |

Use o nome do campo e uma opção disponível. **Selecionar** ajusta o controle. **Filtrar** aplica o critério e mantém os demais filtros compatíveis. Se faltar um valor, a Azul pede que você o dite na próxima fala. Se já houver texto ou um número no campo de cadastro, diga “confirmo a substituição” ou “cancelar”. A confirmação vale só para o campo original e expira em 30 segundos. Trocar de tela, interromper a chamada ou mudar de acesso descarta a escolha.

O microfone usa a transcrição configurada. O navegador interpreta os comandos reconhecidos localmente, sem enviar os campos atuais nem repetir o valor ditado no histórico ou na narração. Ao aplicar um filtro, os critérios seguem para a própria tela pela URL, como na busca manual. Evite ditar informações pessoais ou credenciais.

Somente os controles revisados em `azul-actions.js` podem ser acionados. O navegador verifica se estão disponíveis e desimpedidos. A Azul pode abrir um cadastro e preparar um rascunho. Confira os valores e use o botão da tela para salvar ou enviar. Exclusões, downloads, alterações de permissão e ações financeiras continuam manuais.

## Consumo e valores

O painel mede novas interações a partir da implantação. Não reconstrói custos antigos. Apresenta filtros por período/canal, totais e conversas recentes, com:

- Tokens informados pelo provedor, incluindo entrada em cache e tokens de saída não visíveis, quando reportados.
- Duração do áudio de transcrição, duração faturável da Bossa e tokens das vozes legadas.
- Chamadas à pesquisa web retornadas na resposta.
- Respostas locais, gravações e reutilizações de cache com custo de geração zero.
- Operações incompletas ou sem dados suficientes separadas das que têm medição.

Cada evento guarda as tarifas e o câmbio usados na operação. Editar preços depois não recalcula o histórico. Os valores em reais são **estimativas de custo da API**, sem impostos, spread do cartão ou reconciliação da fatura. A contagem de tokens pode incluir raciocínio e estrutura além das palavras exibidas; a referência é o consumo do provedor, conforme a [documentação de tokens](https://developers.openai.com/api/docs/guides/token-counting) e de [custos de voz](https://developers.openai.com/api/docs/guides/voice-latency-cost).

Não são armazenados neste registro mensagens, contextos enviados, transcrições, áudios, IPs ou chaves. A conversa é identificada por HMAC vinculado à conta/sessão e ao identificador da aba. **Nova conversa** troca o identificador. O histórico de configurações e os contextos de referência são dados administrativos separados do consumo.

Antes de uma chamada paga, o servidor reserva uma estimativa conservadora do máximo da operação. A verificação de tetos monetários e contagens diárias é serializada no banco compartilhado para evitar que workers gastem o mesmo saldo. A reserva é substituída pelo custo estimado da medição concluída. Se o provedor não informar consumo, ou houver falha sem medição, a reserva continua contabilizada no teto e aparece separadamente no painel. Isso não significa que o provedor faturou todo o valor reservado. Tarifas e câmbio incorretos afetam os limites estimados.

Os tetos consideram o dia/mês em `America/Sao_Paulo`. As proteções anteriores por minuto, usuário, sessão e origem continuam adicionais; suas quotas locais permanecem por host. O controle monetário não altera os limites de faturamento da organização OpenAI.

## Persistência e implantação

Em uma aplicação inicializada com Flask-SQLAlchemy, configurações, auditoria e consumo ficam no banco principal, nas tabelas `azul_configuracao`, `azul_configuracao_historico` e `azul_consumo`. A inicialização é idempotente e cria somente essas três tabelas e seus índices, sem alterar registros operacionais. Elas também estão registradas no metadata da aplicação. O usuário de implantação precisa ter permissão de criação dessas estruturas na primeira execução.

`AZUL_CONTROL_DATABASE_URI`, definido somente no servidor, permite selecionar outro banco SQLAlchemy compartilhado. Sem extensão SQLAlchemy — instalações Flask mínimas e testes isolados — é usado `instance/azul_controle.sqlite`. Em produção com múltiplos hosts, use o mesmo banco compartilhado; não distribua SQLite em discos independentes.

O serviço suporta PostgreSQL e SQLite, com serialização de operações de escrita. Se o controle não puder ser consultado, novas chamadas pagas falham antes de acessar o provedor. O widget opcional não derruba páginas públicas; a política de áudio também falha com som desativado. Uma medição que falhe após a resposta mantém a reserva para não liberar artificialmente o orçamento.

## Voz brasileira JET (24/11/2026)

O perfil padrão é **JET**, a direção feminina brasileira grave, baixa e aveludada
aprovada em amostra. O timbre-base é Bossa, com instruções próprias de interpretação. Usa
`gpt-live-1.1` pela API Live, incluindo chat interno, IJA Fly, portal, guias práticos,
chamadas por voz e resumo do DEV. Transcrição do microfone e permissões continuam
separadas da narração. As vozes anteriores permanecem como opções explícitas no
painel; não são usadas como fallback quando a JET falha. JET (`jet`) é um perfil
separado da antiga Jett V2 (`jett`), que usa outra voz-base.

O catálogo protegido reúne as falas genéricas revisadas de cada perfil de voz.
Respostas variáveis usam geração sob demanda e cache temporário vinculado ao
acesso/sessão. As aberturas e o convite do DEV também usam a JET. Mudanças de
perfil/estilo invalidam o reaproveitamento da voz anterior. Respostas privadas não
são adicionadas à biblioteca. Falhas de geração mantêm a resposta em texto.

`live_voice.py` envia somente o texto aprovado, sem histórico, ferramentas ou
backend de raciocínio. O servidor retém o áudio até conferir a transcrição e o
encerramento da sessão. Palavras e números alterados são rejeitados. A duração
da conexão é limitada entre 45 e 170 segundos conforme o texto, além dos limites
de memória, concorrência e consumo. Uma resposta longa pode levar mais tempo
na primeira geração; o cache evita repetir esse trabalho dentro do mesmo escopo.

Para o resumo diário e as respostas longas do Kanban, os perfis JET e Bossa
podem iniciar a leitura por trechos. Ao escolher ouvir, o navegador solicita
até dois trechos em paralelo e toca as frases na ordem original. Cada trecho
tem assinatura, verificação de acesso, conferência da transcrição e medição
próprias. O áudio pode fazer uma pausa se o próximo trecho ainda estiver em
preparação. Interromper a reprodução cancela as requisições do navegador.
Chamadas já iniciadas no provedor podem gerar cobrança.

Uma leitura longa pode consumir até três gerações de voz. O sistema consulta
o saldo das cotas antes de dividir o texto e confere o limite novamente
ao gerar cada parte. Se houver saldo para uma única geração, o servidor
oferece o texto integral. Ouvir um trecho já em cache na mesma sessão e com
o mesmo perfil de voz dispensa outra geração. Apenas ler o resumo não inicia
a narração.

A tarifa inicial é **US$ 0,05 por minuto ativo**, revisada em 24/11/2026 na
[documentação do modelo](https://developers.openai.com/api/docs/models/gpt-live-1.1).
WebSockets usam duração ativa. Antes da conexão é reservado o teto da duração;
o recibo `session.closed.usage.seconds` determina a medição. Ausência de recibo
válido mantém a reserva, sem inventar tokens ou liberar orçamento como custo zero.
Tarifas personalizadas dos demais modelos e eventos históricos são preservados.

Para renovar apenas falas genéricas aprovadas:

```bash
.venv/bin/python scripts/build_azul_recordings.py --generate --profile jet
```

O script usa o banco de controle configurado, executa em contexto de requisição
para registrar consumo e respeitar limites, e reutiliza arquivos cujo texto e hash
já foram conferidos. `--only abertura-chamada` limita a geração a uma entrada.
Salvar as configurações não regenera a biblioteca automaticamente. Alterações na
direção vocal devem atualizar o estilo em `voice_profiles.py` antes de renovar os
áudios, para que arquivos antigos não sejam confundidos com a voz revisada.

## Geração do guia prático (24/11/2026)

O plano usa o modelo interno configurado e mantém seu teto de saída. O número
de etapas e o comprimento do JSON são limitados conforme esse teto e os controles
recebidos. Luna e Terra usam esforço de raciocínio `none`; Sol usa `low`, conforme
as capacidades desses modelos, para reservar espaço às etapas na resposta.
Respostas incompletas não viram tutoriais parciais: retornam `tutorial_incomplete`;
JSON inválido retorna `tutorial_invalid_plan`. O log registra modelo, motivo e
limite, sem copiar dados do formulário ou conteúdo do provedor. Permissões,
IDs de controles autorizados e validação do texto continuam obrigatórios.


## Orientação financeira (18/11/2026)

A base revisada de ajuda está em `app/modules/chatbot/finance_help.py`. Ela reúne
caixa, retroativos, entradas, saídas, competências, bancos/conciliação, relatórios,
categorias, comprovantes, comercial e fornecedores. O chat, as sugestões por tela
e o guia prático usam essa mesma fonte. Perguntas exatas dos atalhos e “Como usar
esta tela?” recebem orientação local, inclusive sem o provedor de IA. Perguntas
livres recebem o manual e a tela autorizada como contexto; sem IA, o guia local
cobre os assuntos reconhecidos.

Os módulos autorizados determinam o material e os atalhos oferecidos. O perfil
`financeiro_admin` recebe configurações no acesso legado; `financeiro` não recebe
esse atalho. Configurações da Central de TI continuam prevalecendo. Links de
empresa usam o contexto IJA, único que atualmente contém os registros financeiros.

A sala de treinamento contém cinco exercícios financeiros adicionais com registros
fictícios: caixa, contas, bancos, competências e relatórios. Eles não escrevem no
banco nem fazem pagamentos. O guia explica que lançar retroativos exige o caixa
de hoje aberto e que o filtro de data do caixa não muda as datas do formulário.

“Aprender” aqui significa usar o contexto da conversa e receber atualizações da
base revisada. Não há aprendizado permanente automático, armazenamento adicional
de mensagens, consulta de extratos ou edição financeira pelo chat. Ao mudar uma
regra nas rotas financeiras, atualize o guia e seus testes; mensagens dos usuários
não substituem as regras do sistema.

### Ajuste do saldo inicial do caixa (18/11/2026)

No Caixa Diário, após selecionar um dia já aberto anteriormente, o financeiro admin
pode usar **Ajustes do saldo inicial → Corrigir saldo inicial deste dia**. Informe o
novo saldo em formato brasileiro e o motivo obrigatório. Perfis configurados pela
Central TI precisam de administração das configurações financeiras e operação do
caixa. O histórico permanente guarda data, usuário, motivo e valores anterior/novo
na mesma transação da correção. A tela rejeita um envio com saldo original desatualizado.

O ajuste recalcula o fechamento do dia, mantendo o status aberto/fechado e os
lançamentos. Não propaga alterações aos saldos iniciais de dias seguintes. A tarifa
ou despesa deve ser registrada como saída na data correta; corrigir o saldo não
substitui esse registro. A Azul explica o procedimento, mas não executa o ajuste.

## Primeiro pacote Agro (19/11/2026)

A Azul oferece **Consultar Agro**, **Pendências do Agro** e perguntas de ajuda nas
listas de clientes, orçamentos, contratos, mapeamentos e OS. A orientação também
reconhece os formulários conhecidos e autorizados dessas áreas, sem consultar o
registro indicado na URL. O guia descreve o procedimento; não confirma acesso ou
situação de um registro específico.

- `buscar_agro` consulta as fontes autorizadas, com texto de busca e status quando
  suportado, retornando contagem, até cinco IDs e o atalho da lista. Datas, valores,
  equipe e filtros adicionais não são suportados. A interpretação de pedidos
  livres depende do provedor de IA.
- `consultar_pendencias_agro` e o botão **Pendências do Agro** mostram a situação
  atual de todas as datas, com data de consulta em São Paulo: mapeamentos pendentes,
  contratos aprovados sem OS, OS planejadas e OS em execução. Não representam uma
  agenda exclusiva de hoje. Os links abrem as listas para conferência, sem afirmar
  que reproduzem o filtro de cada contagem.
- Administrativo: consultas reutilizam os mesmos builders e escopo de unidade
  das listas. Mapeamentos seguem a lista administrativa: orçamentos marcados para
  mapeamento e sem contrato; pendências incluem RD não criada ou não preenchida.
- Pilotos: exigem vínculo ativo com piloto e equipe. Consultam OS e RDs da equipe;
  contratos são os aprovados sem OS mostrados na lista operacional. Consulta de
  contratos exige também a permissão própria de contratos na Central TI. Não há
  consulta de clientes ou orçamentos pelo chat do piloto.
- Cada execução confere novamente as permissões de módulo. Módulos negados não
  entram no resumo. Nas páginas/canais Agro, o modelo recebe apenas ferramentas
  Agro para não substituir consultas por registros municipais.

Ajuda revisada e o botão de resumo funcionam sem geração paga. As consultas mantêm
as quotas existentes e as respostas não são armazenadas no servidor pelo pacote.
Resultados das ferramentas são devolvidos diretamente ao usuário, sem uma segunda
chamada ao modelo. Não há alteração de registros, exportação Agro, consulta
financeira ou envio de mensagens neste pacote. Não exige migração de banco.

Validação específica: `tests/test_azul_agro.py` cobre escopo por unidade/equipe,
vínculo ausente/inativo, permissões parciais da Central TI, filtros inválidos,
resumo local, ajuda contextual e despacho das ferramentas.

### Agro — segundo pacote

- Pendências explicam o motivo da atenção e mostram até cinco IDs por categoria. Não inferem atraso, prazo ou ordem de urgência sem dados que sustentem isso.
- `detalhar_agro` resume OS e RD e pode conferir seus dados **já salvos**. A autorização é refeita usando as consultas das telas; IDs inexistentes e fora do acesso têm a mesma resposta. Para mapeamentos, o ID solicitado é o da RD.
- A conferência reutiliza os validadores dos formulários (RD em modo de conclusão). Relatório PDF e mapa da OS são opcionais, portanto sua ausência é informativa. A conferência não altera status, não salva e não atesta segurança operacional.
- `buscar_agro_periodo` aceita intervalo inclusivo ISO: OS por data de aplicação; RD do piloto por data do relatório; demais fontes por criação. Datas ausentes são excluídas quando há período. O atalho leva à lista com busca/status, mas a resposta avisa que a tela não aplica o período.
- Ajuda local: “Como preencher a RD?”, “Como preencher a OS?” e “Passo a passo desta tela”. Em formulários reconhecidos, “Como usar esta tela?” também apresenta as etapas.
- Exemplos de consultas com IA: “Resuma a OS 6”, “Confira a RD 3”, “Busque minhas OS em execução entre 01/11/2026 e 19/11/2026”. Use IDs reais e mantenha somente filtros suportados.
- O piloto continua limitado à equipe ativa vinculada; administrativo mantém escopo municipal e permissões da Central TI. Resultados de registros são formatados no servidor e não enviados a uma segunda chamada do modelo.
