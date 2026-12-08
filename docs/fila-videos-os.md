# Fila de vídeos da OS

A implementação está preparada para uma instância web com vários processos
Gunicorn. Não foi publicada nem validada no controle físico do DJI T10.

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
- Apenas uma conversão roda por vez em toda a instância, com uma thread ffmpeg.
  MP4 mantém o caminho existente sem conversão. Não foi adicionada inspeção de
  codecs nem mudado o critério de compatibilidade de MP4.
- Navegadores na fila consultam posição automaticamente. A mensagem usa
  “Sistema” e o texto aprovado, sem previsão de minutos não comprovada.
- Falhas de rede conservam o arquivo e consultam a mesma sessão antes de tentar
  novamente. Falhas definitivas mostram “Tentar novamente” e “Remover da fila”.
  Remover pede confirmação antes de descartar a cópia temporária.

## Coordenação e recuperação

`video_admission.sqlite`, partes e locks ficam sob `VIDEO_UPLOAD_TEMP_DIR`, ou
`instance_path` se não configurado. As transações SQLite são curtas e não ficam
abertas durante o transporte. Locks de arquivo serializam escritas/finalização
por sessão. O identificador local torna a inicialização idempotente; a conclusão
repetida devolve o mesmo job, sem enviar outro trabalho.

O cliente consulta a fila a cada dois segundos. Reservas de recebimento sem
atividade expiram em 120 segundos; operações longas renovam a reserva no
servidor a cada 20 segundos. Trabalho que perde a renovação passa a erro e não
é considerado concluído. O navegador mantém o original temporário para nova
tentativa explícita. A posição considera navegadores com atividade recente.

O limite é por instância, não por réplica: não habilitar autoscaling/múltiplas
instâncias sem substituir a coordenação local e o armazenamento das partes por
serviços compartilhados. O disco atual pode continuar efêmero. Um deploy pode
exigir reenvio a partir da cópia do navegador; não se promete continuidade do
processamento no Skybox durante troca de instância.

## Verificação antes da produção

1. Testar Firefox instalado no controle T10 com arquivos reais, inclusive perto
   de 120 MB e os maiores usados pela equipe. Validar espaço, IndexedDB, troca de
   tela, fechamento e reabertura, interrupção da rede e retomada.
2. Simular dez solicitações de envio e confirmar quatro vagas, avanço da fila e
   ausência de duplicações. Medir CPU, memória, disco temporário, rede e latência
   das telas com formatos que exigem conversão.
3. Validar sessão de login e permissões reais de piloto. Não há dependência da
   API Background Sync nem promessa de envio com Firefox fechado/suspenso.
4. Liberar gradualmente e monitorar. Não há migração do banco de negócio nem
   alteração de plano, deploy ou configuração do Render nesta branch.

## Testes locais

```sh
.venv/bin/python -m pytest tests/test_video_upload_startup.py tests/test_video_upload_queue.py tests/test_video_upload_sessions.py tests/test_os_media_dashboard.py -q
node --test tests/video_upload_queue.test.cjs tests/video_upload_recovery.test.cjs
```

Os testes cobrem concorrência entre processos, posição e admissão, autorização,
retomada após navegação, conclusão idempotente, integridade do tamanho recebido,
expiração de reservas e conservação do arquivo até confirmação do trabalho.

A regressão de inicialização usa a fábrica real da aplicação com
`CENTRAL_TI_ENABLED=True` e `CENTRAL_TI_ENFORCE_PERMISSIONS=True`, incluindo
validação de todas as rotas e `/healthz`. As rotas novas de status e cancelamento
seguem, respectivamente, as permissões de consulta de OS e de alteração de mídias.
