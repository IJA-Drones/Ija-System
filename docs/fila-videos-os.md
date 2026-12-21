# Fila de vídeos da OS

A implementação usa uma instância web com vários processos Gunicorn.

## Comportamento

- O botão de envio guarda o arquivo em IndexedDB antes de confirmar que o piloto
  pode trocar de tela. Falta de espaço/armazenamento indisponível impede o envio
  e é informada; não há fallback que anuncie navegação segura sem salvar a cópia.
- Todas as páginas autenticadas carregam o executor e o painel recolhível.
  Ao trocar de página, uma requisição em trânsito pode ser interrompida; a nova
  página consulta as partes confirmadas pelo servidor e retoma automaticamente.
- A fila local é separada por usuário, domínio e navegador. A cópia temporária
  permanece até o trabalho específico confirmar sucesso e vínculo com a OS.
- Há quatro vagas globais, compartilhadas entre processos. Uma vaga cobre
  recebimento, montagem, espera de conversão e envio ao Skybox até a conclusão.
  Portanto, também há proteção contra acumular conversões/trabalhos no servidor.
- Cada conta envia um arquivo por vez a partir do aparelho. Entre as contas
  disponíveis, a fila admite o envio mais antigo primeiro. O próximo arquivo
  da conta pode começar quando o anterior entra em processamento no servidor
  e ainda há vaga global.
- Apenas uma conversão roda por vez em toda a instância, com uma thread ffmpeg.
  MP4 mantém o caminho existente sem conversão. Não foi adicionada inspeção de
  codecs nem mudado o critério de compatibilidade de MP4.
- Navegadores na fila consultam posição automaticamente. A mensagem usa
  “Sistema” e o texto aprovado, sem previsão de minutos não comprovada.
- Se uma parte ficar 60 segundos sem avançar ou receber resposta, o navegador
  interrompe a requisição, conserva o original e consulta a mesma sessão para
  retomar das partes confirmadas. A opção “Tentar novamente” consulta essa
  sessão antes de decidir se precisa iniciar outra. “Remover da fila” pede
  confirmação antes de descartar a cópia temporária.

## Interromper um envio no painel Dev

Em **Tecnologia → Envios de vídeos**, localize a OS, clique em **Interromper
envio** e confira o nome do arquivo antes de confirmar. A ação é exclusiva de
Dev e afeta apenas a tentativa selecionada. Ela funciona para envios na fila,
em recebimento, em conversão ou em transferência para o Skybox, inclusive os
que aparecem sem atualização.

- **Interrompendo** indica que o servidor recebeu o pedido. A transferência
  para no próximo bloco. Se uma chamada de rede ainda estiver aguardando
  resposta, a vaga fica reservada até a operação terminar ou expirar.
- **Interrompido** indica que a tentativa foi encerrada. O servidor descarta
  os temporários dessa tentativa. O original no aparelho é preservado e o
  piloto pode iniciar outra tentativa em **Enviar novamente**. Para um envio
  retomado pelo Dev, selecione o original na OS para iniciar outro envio.
- O painel não permite interromper vídeos concluídos ou já vinculados à OS.
  Se a gravação do vínculo já começou, aguarde e confira o resultado na OS.

O POST `/dev/envios-videos/<session_id>/interromper` grava o pedido na fila
compartilhada. A gravação do vínculo e o pedido usam a mesma trava curta por
sessão. Depois de uma reinicialização, a recuperação finaliza as interrupções
pendentes antes de permitir outro envio daquela OS. Consultas do piloto recebem
`video_upload_cancelled` mesmo após a limpeza das partes, evitando que o
navegador trate o cancelamento como perda de sessão.

## Coordenação e recuperação

`video_admission.sqlite`, partes e locks ficam sob `VIDEO_UPLOAD_TEMP_DIR`, ou
`instance_path` se não configurado. As transações SQLite são curtas e não ficam
abertas durante o transporte. Locks de arquivo serializam escritas/finalização
por sessão. O identificador local torna a inicialização idempotente; a conclusão
repetida devolve o mesmo job, sem enviar outro trabalho.

O cliente consulta a fila a cada dois segundos. Reservas de recebimento sem
atividade liberam a vaga em 120 segundos e preservam as partes confirmadas.
Operações longas renovam o sinal a cada 20 segundos. Um vídeo já recebido mantém
sua vaga até a conclusão ou um erro definitivo. Na subida e a cada 10 segundos,
os processos verificam esses trabalhos. A trava da sessão permite que somente
um processo retome cada vídeo. O pedido de interrupção também é finalizado
sob essa trava, que protege a limpeza dos temporários.

Com o disco preservado, o navegador continua das partes confirmadas. A
conversão e a transferência ao Skybox podem recomeçar no servidor usando o
arquivo recebido. A retomada reaproveita o destino do mesmo trabalho e confirma
se o vídeo já está vinculado à OS antes de transferir novamente.

Envios sem sinal aparecem como “Sem atualização”, com a duração até a última
atividade. Durante o recebimento, a fila aguarda a volta do aparelho para pedir
as partes restantes. Durante o processamento, aguarda uma atualização do servidor.
Se o aparelho continua fazendo consultas e nenhuma parte foi confirmada nos
últimos dois minutos, o painel mostra “Sem partes novas” e a hora da última
confirmação.

### Ativação no Render

1. Aguarde a fila de vídeos terminar antes de adicionar o disco pela primeira vez.
   Confirme também que os pilotos terminaram os envios que ainda estão nos aparelhos.
2. Em **Disks**, monte um disco persistente em `/var/data`. Configure
   `VIDEO_UPLOAD_TEMP_DIR=/var/data/ija-videos` no ambiente do serviço. A pasta
   deve ser gravável pelo aplicativo. Mantenha a mesma pasta entre deploys.
3. Com o disco ativo, valide em homologação um deploy durante o recebimento de
   partes e outro durante a conversão ou envio ao Skybox. Confira a conclusão
   pelo monitor e pela OS.

O [disco persistente do Render](https://render.com/docs/disks) exige um serviço
pago, limita o serviço a uma instância e introduz uma breve indisponibilidade
durante cada deploy. O navegador volta a consultar a fila quando o serviço
responde. Em hospedagem sem disco persistente, a recuperação cobre a troca de
processo enquanto o sistema de arquivos estiver disponível.

## Verificação antes da produção

1. Testar Firefox instalado no controle T10 com arquivos reais, inclusive perto
   de 120 MB e os maiores usados pela equipe. Validar espaço, IndexedDB, troca de
   tela, fechamento e reabertura, interrupção da rede e retomada.
2. Simular dez solicitações de envio e confirmar quatro vagas, avanço da fila e
   ausência de duplicações. Medir CPU, memória, disco temporário, rede e latência
   das telas com formatos que exigem conversão.
3. Validar sessão de login e permissões reais de piloto. Não há dependência da
   API Background Sync nem promessa de envio com Firefox fechado/suspenso.
4. Liberar gradualmente e monitorar. A recuperação usa a tabela da fila e os
   arquivos existentes.

## Testes locais

```sh
.venv/bin/python -m pytest tests/test_video_upload_startup.py tests/test_video_upload_queue.py tests/test_video_upload_sessions.py tests/test_video_upload_monitor.py -q
node --test tests/video_upload_queue.test.cjs tests/video_upload_recovery.test.cjs tests/video_upload_monitor.test.cjs
```

Os testes cobrem concorrência entre processos, posição e admissão, autorização,
retomada após navegação, conclusão idempotente, integridade do tamanho recebido,
expiração de reservas, retomada depois de reiniciar o aplicativo e conservação
do arquivo até confirmação do trabalho.

A regressão de inicialização usa a fábrica real da aplicação com
`CENTRAL_TI_ENABLED=True` e `CENTRAL_TI_ENFORCE_PERMISSIONS=True`, incluindo
validação de todas as rotas e `/healthz`. As rotas novas de status e cancelamento
seguem, respectivamente, as permissões de consulta de OS e de alteração de mídias.
