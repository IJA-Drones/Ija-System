# Implantação, diagnóstico e recuperação

Guia baseado no código revisado em 25/09/2026. Descreve procedimentos e limitações observados no repositório; os recursos externos e o banco de produção não foram acessados nesta revisão.

## Publicação e migrações

O [Procfile](../Procfile) executa, nesta ordem:

1. Construção do bundle CSS.
2. `flask --app app:create_app db upgrade`.
3. Gunicorn com factory, logger próprio e parâmetros de workers, threads, timeout e reciclagem.

Uma falha na migração impede o início do Gunicorn. Não existe condição `IJA_AUTO_DB_MIGRATE` no Procfile atual. Não use `run.py` como servidor de produção. Configure HTTPS/proxy e bind do serviço conforme a infraestrutura; o Procfile não contém `--bind` explícito.

Antes de publicar uma alteração de schema:

1. Identifique o commit a publicar, a revisão Alembic aplicada e o banco de destino.
2. Confirme um backup recuperável do banco e dos arquivos referenciados.
3. Execute testes e ensaie a atualização em PostgreSQL de homologação representativo.
4. Revise operações que removem dados, bloqueiam tabelas ou exigem preenchimento de colunas.
5. Publique e confira logs de migração, `/healthz/full`, login e fluxos afetados.

Comandos de inspeção, apontados para o ambiente correto:

```bash
flask --app app:create_app db current
flask --app app:create_app db heads
flask --app app:create_app db history
```

Eles inicializam a aplicação e seu scheduler; `current` consulta o banco. Para inspecionar somente o grafo, sem carregar a factory:

```bash
python -c "from alembic.script import ScriptDirectory; s = ScriptDirectory('migrations'); print('heads:', s.get_heads()); print('bases:', s.get_bases())"
```

Na revisão: head `e15caed9908f`, 125 revisões, bases `1600d07df8f3`, `68a65e96dbfc` e `796a8641f68a`. Há bases de recuperação e merge sem operações. Um head único não comprova que o histórico completo cria uma base vazia ou que o schema existente corresponde aos modelos.

Se houver falha, preserve a mensagem, a revisão aplicada e o schema; restaure o cenário em homologação antes de corrigir. Não resolva diferenças de schema apenas com `db.create_all()` ou `db stamp head`. Um downgrade pode excluir dados e deve ser revisado; reverter somente o código não reverte o banco. Para rollback, defina previamente se o código anterior aceita o novo schema ou se será necessária restauração.

## Saúde e diagnóstico

| Sinal | O que comprova | O que não comprova |
| --- | --- | --- |
| `/healthz` → 200 e `ok` | O processo responde. | Banco, schema, integrações e execução das tarefas. |
| `/healthz/full` → JSON `status=ok` | `SELECT 1` executou. | Schema atualizado, regras e armazenamento. |
| `/healthz/full` → 503 | Erro SQL ao verificar o banco. | A causa exata; consultar o log. |
| Painel `/dev` | Diagnósticos internos para `dev`. | Monitoramento externo contínuo. |
| Evento do watchdog | Evento recebido com token válido. | Recuperação de todos os fluxos do produto. |

O logger em [gunicorn.conf.py](../gunicorn.conf.py) omite access logs de `/healthz` e `/healthz/full`; isso reduz ruído, mas também remove esses registros de acesso. O Talisman força HTTPS fora de debug, inclusive ao verificar endpoints por HTTP.

O [workflow Render Watchdog](../.github/workflows/render-watchdog.yml) está configurado para rodar a cada dez minutos e por disparo manual. O [script](../scripts/render_watchdog.py) verifica disponibilidade, pode chamar o deploy hook e tenta registrar o evento de recuperação. O destino padrão do workflow usa `/healthz`; uma falha apenas no banco pode não disparar recuperação. Variáveis, segredo e comportamento de tentativas estão em [configuração](configuracao.md).

## Backup implementado e suas limitações

[backup/service.py](../app/modules/backup/service.py) chama `pg_dump --format=plain --no-owner --no-privileges` e compacta o SQL em **ZIP com senha e AES-256**, usando pyzipper. A rotina valida a leitura do arquivo protegido antes de publicar a cópia. O ZIP contém `database.sql`. Não é mantido SQL aberto como arquivo nomeado; o dump intermediário usa arquivo temporário removido ao fechar. Backups antigos `.sql` e `.sql.gz` continuam listados e não são convertidos automaticamente.

No **Render → serviço → Environment**, configure `BACKUP_PASSWORD` com uma senha forte de pelo menos 12 caracteres, salve e faça redeploy. A rotina não gera novas cópias sem essa configuração. Guarde a senha em um gerenciador externo: ela não é incluída no ZIP, histórico ou logs. Ao trocar a senha, preserve também as anteriores para restaurar cópias antigas. A implementação usa [ZIP AES do pyzipper](https://pypi.org/project/pyzipper/).

O mesmo ZIP é enviado independentemente a `/backups` no **Dropbox** e à pasta `BACKUP_SKYBOX_DIR` (padrão `backups`, relativa à raiz WebDAV) no **Skybox**. São usadas as credenciais existentes `DROPBOX_APP_KEY`, `DROPBOX_APP_SECRET`, `DROPBOX_REFRESH_TOKEN`, `SKYBOX_WEBDAV_URL`, `SKYBOX_USERNAME` e `SKYBOX_APP_PASSWORD`. A falha em um destino não impede a tentativa do outro. O tamanho retornado pelo Dropbox e o HEAD do Skybox são comparados ao tamanho local. Isso confirma o envio; um ensaio de restauração continua necessário.

A cópia local compactada é preservada com histórico JSON (SHA-256, tamanho, datas e resultado por destino). A tela distingue conclusão completa, pendência de envio e falha na geração. A lista combina arquivos locais com todas as páginas do Dropbox; as cópias Skybox são exibidas pelo histórico de confirmação no envio, sem inventário remoto contínuo. Não há exclusão automática: monitore espaço em disco e defina retenção operacional.

`BACKUP_DIR` define a pasta local; o padrão continua `app/backup`. Em produção, configure essa variável em um **volume persistente**, por exemplo `/app/instance/backups` se esse diretório estiver montado. No Render sem disco persistente, as cópias e o histórico local podem desaparecer após reinício/redeploy; as cópias remotas permanecem.

O scheduler agenda às **05:00 em America/Sao_Paulo**. Backups manuais começam por `POST /backup`, com a mesma autorização e proteção CSRF da aplicação; `GET /backup` só consulta o andamento. Trava de arquivo e status persistido coordenam workers que compartilham `BACKUP_DIR`. Instâncias com discos diferentes continuam exigindo um scheduler externo único; a trava evita sobreposição, não execuções sequenciais de schedulers distintos.

Esse backup cobre **o banco**, não os arquivos de `upload-files/`, os objetos Skybox/WebDAV nem todos os arquivos de negócio guardados no Dropbox. A cópia desses armazenamentos precisa de processo próprio e de uma referência temporal compatível com o dump.

## Ensaio de restauração

Este procedimento deve ser executado em um PostgreSQL **vazio, isolado e descartável**, com nome que deixe claro que é restauração de teste. Ainda não foi executado nesta revisão.

1. Selecione um `.zip` confirmado no Dropbox ou Skybox e registre data, tamanho, SHA-256 e revisão esperada. Compare o SHA-256 ao histórico local, se disponível, e mantenha a cópia original.
2. Abra o ZIP com um extrator compatível com ZIP AES-256 (por exemplo, 7-Zip), forneça a senha usada na criação e extraia `database.sql` para um local privado. Não coloque a senha em argumentos de terminal. Como o formato é SQL texto, a restauração usa `psql`, não `pg_restore`. Para cópias antigas `.sql.gz`, valide com `gzip -t` e extraia o SQL.
3. Crie um banco vazio de teste e uma conexão libpq chamada `ija_restore_test`, definida localmente para esse destino. Confira host/banco/usuário antes de executar a importação. Use arquivo de senha com acesso restrito ou prompt, sem incluir credenciais no histórico do terminal.
4. Restaure parando no primeiro erro:

```bash
psql "service=ija_restore_test" -c 'SELECT current_database(), current_user;'
psql "service=ija_restore_test" -v ON_ERROR_STOP=1 -f database.sql
psql "service=ija_restore_test" -c 'SELECT version_num FROM alembic_version;'
```

5. Confira tabelas, amostras de contagem e integridade de vínculos, incluindo solicitações/OS, agro e frota. Restaure ou disponibilize cópias de teste dos arquivos locais/remotos correspondentes.
6. Inicie o código compatível com a revisão restaurada, usando credenciais de homologação, e confira login, consulta, uma OS, uma exportação e anexos. Se for atualizar o código, ensaie as migrações depois de validar o restore original.
7. Registre duração total, ponto de recuperação obtido, falhas e evidências. Somente depois desse ensaio é possível definir RPO/RTO operacionais com evidência.

Não há rotina de restauração automatizada, política completa de retenção de backups nem metas de recuperação formalizadas no repositório. Esses itens permanecem no [backlog](revisao-documentacao-2026-09-25.md).

## Arquivos e trabalhos em segundo plano

Antes de reciclar workers, considere uploads e PDFs em andamento. O timeout HTTP de Gunicorn, os timeouts WebDAV, a conversão de vídeo e o limite do proxy são camadas distintas. Aumentar um deles não torna o job durável.

Jobs de vídeo usam executor e metadados locais; jobs de PDF de coleta usam dicionários/executor no processo. Há arquivos temporários e metadados em disco em partes do fluxo, mas não uma fila externa com recuperação comprovada. Reinício pode interromper trabalho e consultas em outro worker podem não encontrar o mesmo estado. Valide o arquivo remoto e a referência no banco antes de repetir uma ação interrompida. Confira também espaço em disco e permissões de escrita.

## Scripts de manutenção

### Auditoria e arquivo no Skybox

Aplicar a migração `a6e3f8129c40` antes de reiniciar o código novo. Ela amplia `auditoria_usuarios`, cria a fila `auditoria_arquivos` e gera um identificador exclusivo em `auditoria_instalacao`. Os eventos legados são preservados, sem preencher artificialmente prefeitura ou diferenças antigas. O arquivador também os copia, omitindo query strings, URLs e referrers legados.

O caminho remoto é `auditoria_sistema/<instalacao>/prefeitura-<id>|sistema/AAAA/MM/DD/<lote>.jsonl`. Cada linha é um evento JSON; datas são UTC. `AUDIT_SKYBOX_NAMESPACE` pode acrescentar um prefixo como `teste` ou `producao` (letras, números, hífen e sublinhado). Bancos clonados copiam o identificador da instalação: use namespaces diferentes antes de ativar ambos. Os arquivos são privados e usam as credenciais Skybox já configuradas.

Por padrão, `AUDIT_SKYBOX_ENABLED=1`; o trabalhador começa após a primeira requisição e consulta a fila no banco a cada `AUDIT_SKYBOX_INTERVAL_SECONDS=60`. A consulta não chama o Skybox quando não há lote pronto. Os eventos são agrupados por prefeitura até `AUDIT_SKYBOX_BATCH_MAX_RECORDS=1000`, até o limite de 4 MiB ou até o evento mais antigo aguardar `AUDIT_SKYBOX_BATCH_MAX_WAIT_SECONDS=300`. O prazo é verificado no ciclo seguinte, portanto o envio de um lote pequeno pode começar aproximadamente um intervalo depois dos cinco minutos, além de atrasos por fila ou falha. Eventos de uma prefeitura com pouco movimento não bloqueiam lotes prontos de outra.

Em testes automatizados o trabalhador não inicia. A fila sobrevive a reinícios e usa reserva de 15 minutos por lote; uma reserva expirada é recuperada. Reenvios usam exatamente o mesmo conteúdo e caminho, inclusive para lotes pequenos preparados antes da mudança de agrupamento. Um evento individual maior que 4 MiB é preservado inteiro em um lote próprio. Após confirmação de conteúdo remoto por download e SHA-256, o payload duplicado da fila é liberado e ficam os metadados. A aplicação não remove os arquivos remotos automaticamente. A preparação de pastas tenta primeiro a pasta final; só cria os ancestrais quando ela ainda não pode ser criada. Em uma pasta existente, um lote exige uma chamada de preparação, um upload e um download de verificação.

Para processar a fila sem esperar o trabalhador (ou por um agendador externo):

```bash
flask --app run.py auditoria-enviar --max-lotes 5
```

Para enviar também os eventos recentes que ainda não completaram um bloco, use `flask --app run.py auditoria-enviar --max-lotes 5 --force`. Essa opção antecipa apenas a formação de novos lotes; não ignora reservas nem os horários de nova tentativa dos lotes que já falharam. O agrupamento reduz tráfego, mas não revalida credenciais rejeitadas pelo Skybox.

Por padrão, `AUDIT_RETENTION_MAX_RECORDS=0` mantém todo o histórico de auditoria no banco, inclusive após o backup verificado no Skybox, para consulta pelo DEV e pela Azul. Em instalações que já definem `15000` no ambiente, altere essa variável para `0` para desativar a limpeza. Um valor positivo continua disponível como política opcional e é aplicado somente a eventos antigos já arquivados e verificados; pendentes podem excedê-lo. A mudança não restaura registros que já foram removidos do banco. Não há limpeza silenciosa de pendências se a conexão remota falhar. A tela **Logs de Usuários**, exclusiva de DEV, mostra pendências, falhas de envio e última verificação, além de filtros de prefeitura/resultado e diferenças por registro. Os links de download apontam para rotas autenticadas da aplicação, nunca para URLs públicas do Skybox.

Homologação: alterar e desfazer uma OS, testar os três logins, negar um acesso entre municípios, exportar um documento e observar os eventos. Simular falha de upload e divergência de checksum; comprovar que nada fica como arquivado e que o reenvio posterior funciona. Testar dois trabalhadores simultâneos e reinício com reserva expirada. O Skybox fornece arquivo remoto; syslog orientado à conexão continua como integração separada. O hash permite verificação de conteúdo, mas não é assinatura digital nem bloqueio contra alteração por quem administra o armazenamento.

Leia argumentos e destino antes de executar. Os scripts que usam `create_app()` herdam configuração e efeitos de inicialização.

| Script | Efeito e precaução operacional |
| --- | --- |
| [build_css_bundle.py](../scripts/build_css_bundle.py) | Gera bundle local; `--check` apenas verifica. |
| [build_docs_inventory.py](../scripts/build_docs_inventory.py) | Gera referência da documentação; `--check` apenas verifica, sem importar a aplicação. |
| [backfill_solicitacoes_place_id.py](../scripts/backfill_solicitacoes_place_id.py) | Simulação por padrão; `--commit` grava. Exige seleção por IDs/data; `--no-google` evita chamadas Google. Sem essa flag, até a simulação pode consultar o provedor. |
| [link_existing_kml_routes_to_os.py](../scripts/link_existing_kml_routes_to_os.py) | **Grava por padrão**. Use `--dry-run` para inspecionar; há limites/faixas e `--resolve-place-id`. |
| [report_unlinked_kml_reasons.py](../scripts/report_unlinked_kml_reasons.py) | Relatório de candidatos/motivos; consulta o banco. |
| [seed_demo_kml_os.py](../scripts/seed_demo_kml_os.py) | Cria dados de demonstração e pode ajustar schema; não usar na operação real. |
| [seed_os_for_existing_kml_routes.py](../scripts/seed_os_for_existing_kml_routes.py) | Cria/atualiza OS e cadastros a partir de rotas existentes; não é rotina comum de importação. |
| [seed_redgps_tracking_demo.py](../scripts/seed_redgps_tracking_demo.py) | Cria fixture GPS e remove linhas anteriores de demonstração; exige flag e URL de teste, além da conferência humana do destino. |
| [render_watchdog.py](../scripts/render_watchdog.py) | Consulta serviço externo e pode disparar deploy; não executar como simples teste unitário. |

## Solução de problemas

### Vídeos: sessão temporária ausente (404)

O upload em partes mantém `session.json`, partes do vídeo e trabalhos de processamento em disco. Um deploy que substitua o disco temporário, a limpeza desses arquivos ou uma requisição encaminhada para outra instância sem esse armazenamento pode causar `video_upload_session_missing`. Esse erro é diferente de logout (401) e conflito de edição (409).

O formulário recria a sessão e reenvia todas as partes uma única vez quando recebe esse código, inclusive na finalização. O arquivo selecionado permanece no navegador; não recarregue a página durante o envio. Uma segunda perda interrompe o envio com orientação para avisar o suporte. Falhas de login, permissão, outros 404 e falhas de rede com resultado incerto na finalização não disparam esse reenvio automático. O primeiro 404 continua visível na auditoria, mesmo se o reenvio concluir.

Para preservar a recepção de vídeos entre deploys, configure `VIDEO_UPLOAD_TEMP_DIR` com o caminho absoluto de um volume **realmente persistente**, gravável pela aplicação, fora da pasta pública. A aplicação usa as subpastas `video_upload_sessions` e `video_upload_jobs`; sem configuração, mantém o diretório `instance` atual. Configurar apenas o nome da pasta não torna o disco persistente. Se houver múltiplas instâncias, elas precisam enxergar os mesmos arquivos nesse caminho ou o tráfego do envio deve permanecer na instância que possui os arquivos. Workers do mesmo servidor que compartilham disco não são, por si só, a causa desse 404.

Essa opção não transforma o executor de conversão em uma fila durável: um processo interrompido durante a conversão/transferência para o Skybox ainda requer recuperação separada. A mudança do caminho não migra uploads antigos; faça a troca sem envios ativos ou preserve as duas subpastas no novo volume antes de reiniciar.

Os logs do servidor registram a criação e a ausência da sessão com usuário, identificador da sessão e nome do servidor. Compare essas entradas e os eventos de deploy para identificar a causa. O tratamento não exige migração de banco; exige publicar o código e recarregar os formulários. A configuração do volume deve ser feita na hospedagem.

| Sintoma | Conferir primeiro |
| --- | --- |
| SQLAlchemy não inicializa | `DATABASE_URL` definida, driver instalado e destino correto. |
| Loop/redirecionamento HTTPS local | `FLASK_DEBUG` no ponto de entrada e configuração TLS/proxy. |
| Login cai entre requisições | Mesma `SECRET_KEY` em todos os workers, flags e timeout; chave aleatória muda por processo. |
| HTTP 403 após ativar CSRF | Recarregar a página, token da sessão, formulários e cabeçalhos de chamadas da mesma origem. |
| Agro não aparece | Perfil, `trabalha_agro` e vínculo ativo no caso de piloto agro. |
| Rastreamento vazio ou marcado como teste | Tabelas de posições, data da última leitura e `is_demo`; ausência de ingestão não se resolve apenas com a tela. |
| Mídia não encontrada | Escopo do usuário, referência no banco, arquivo local/remoto e credenciais do armazenamento. |
| Conversão falha | `ffmpeg`, espaço temporário, log do job, formato e timeout. |
| Exportação pesada falha | Limites de itens, imagem, concorrência por processo e disponibilidade de mídia. |
| Backup salvo com pendências | Conferir o resultado por destino na tela e as credenciais/conectividade do Dropbox e Skybox. A cópia local permanece preservada. |
| Boletim sem informação | Configuração municipal, erro do provedor e fallback; não tratar indisponibilidade como zero casos. |

Para encaminhar um incidente, registre horário/fuso, versão, perfil, endpoint, status e passos para reproduzir. Remova senhas, tokens, documentos pessoais e conteúdo sensível das evidências.

## Reserva de edição

Aplicar `b7f2c9d41e60` antes de reiniciar todos os processos com o controle de edição. O padrão de reserva é de 300 segundos; `EDIT_LEASE_SECONDS` aceita 60 a 1800. Ver escopo, funcionamento, liberação pelo DEV e roteiro de homologação em [Controle de edição simultânea](controle-edicao.md).


### Investigação de erros com a Azul

No detalhe de uma ocorrência do Painel Dev, **Analisar com a Azul** consulta a auditoria autorizada e monta uma linha do tempo com horário de São Paulo e IDs dos eventos. A correlação distingue mesma requisição, mesmo recurso (tipo, ID e prefeitura) e simples proximidade. Para solicitações/OS municipais e denúncias com identificadores registrados, a janela do recurso cobre 30 minutos antes e 5 minutos depois do erro, incluindo reservas de outros editores. Eventos sem identificadores não são associados a um recurso por suposição; respostas HTTP não são tratadas como início de upload. A linha do tempo informa quando a seleção foi limitada.

A Azul recebe até cinco trechos de código da instância atual: handler da rota, funções do stack trace que ainda correspondam ao código e dependências diretas. Os trechos têm arquivo, linhas e SHA-256, com limites de 45 linhas por trecho e 12 mil caracteres no total. A consulta não executa código nem aceita caminhos de arquivos pelo chat. Arquivos externos, configurações, uploads e variáveis locais ficam fora dessa leitura. O código atual não comprova a versão que produziu um erro antigo; trechos parciais não comprovam ausência de validações.


A análise também inclui o histórico de deploys disponível. O watchdog fornece acionamentos e recuperação do serviço, não comprovação de conclusão de um deploy. Na primeira requisição de cada versão, a aplicação registra um evento `DEPLOY_OBSERVADO` com o SHA completo de `APP_RELEASE_SHA` ou, quando vazio, `RENDER_GIT_COMMIT`. O registro é único por SHA, inclusive entre workers; reinício ou rollback para o mesmo SHA não cria uma nova observação. Novos erros guardam o SHA em seu diagnóstico. Sem essas variáveis, não é inventada uma versão, e registros antigos continuam sem essa informação.

A Azul consulta até seis versões observadas até o horário do erro e cinco eventos do watchdog na janela de sete dias antes até uma hora depois. Eventos posteriores são contexto e não podem ser a causa do erro. Para a observação aplicável, compara janelas de duração igual (até uma hora) da mesma rota, método e status, encerradas no máximo no instante do erro. As contagens abrangem somente requisições auditadas. Se o erro registrar um SHA diferente da observação mais recente, a comparação fica indisponível. Havendo duas versões e histórico Git local, compara os nomes de até cem arquivos em `app/` e destaca os que aparecem nos trechos da investigação. Git indisponível, histórico incompleto e ausência de versão são informados explicitamente; proximidade temporal nunca comprova regressão.
