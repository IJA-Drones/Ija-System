# IJA Drones para controles DJI · 0.9.35

## Pessoas com escolha automática

**Pessoas → Auto** é o padrão para **Ao vivo** e **Abrir vídeo**. O rodapé mostra o perfil usado na análise. Toque no seletor superior para alternar entre **Auto → Vertical → Aéreo → Leve → Auto**. Se o enquadramento for conhecido, escolha um perfil fixo antes de iniciar a transmissão.

| Perfil | Uso recomendado |
|---|---|
| Leve | Pessoas próximas, inclusive de frente |
| Vertical | Câmera apontada para baixo |
| Aéreo | Imagem inclinada com pessoas distantes |

O app recebe a imagem da tela do piloto. O ângulo do gimbal em graus fica indisponível nessa captura. Auto usa o Leve na primeira amostra e estima a perspectiva pela distribuição de detalhes em uma prévia de 80 × 45 pixels e pelo tamanho e pelas proporções das caixas. Em cenas sem textura, com zoom ou em mudanças rápidas de direção, a escolha pode demorar ou ficar incorreta. A troca entre os dois perfis aéreos exige três indicações e pelo menos 1,6 s no perfil atual. A nova verificação de curta distância tem intervalo mínimo de 3,5 s. Cada amostra passa por um único detector. A troca de perfil fecha o detector anterior e pode aumentar o tempo daquele quadro.

No ao vivo, a nova captura mantém as caixas de Pessoas enquanto a IA prepara o resultado seguinte. O app atenua os traços e rótulos anteriores na cópia destinada à análise. A detecção seguinte substitui as caixas, inclusive quando não há pessoas detectadas. Mudanças fortes na cena retiram a marcação anterior. As caixas expiram em até 900 ms a partir da captura de origem. Uma marcação pode desaparecer em caso de movimento, perda de detecção ou atraso. Para ver as caixas no Pilot 2 e no vídeo H.264, autorize a sobreposição no Android.

### Testes da versão 0.9.35

Em duas sequências de bancada, o perfil coincidiu com o escolhido para a cena em 69 de 76 e 51 de 64 quadros. O ensaio usou prévias RGB565 de 1216 × 684, intervalos simulados de 450 ms, cenas próximas simuladas por recortes ampliados e sequências de câmera inclinada e vertical. Os trechos foram usados no desenvolvimento e na revisão das regras. A comparação é com o perfil esperado em cada trecho, sem telemetria do gimbal.

| Sequência | Tempo médio de Auto | Tempo médio dos perfis manuais por trecho | Pessoas detectadas pelo Auto nas aparições anotadas | Falsos positivos do Auto |
|---|---:|---:|---:|---:|
| 76 quadros, 60 anotados | 66,74 ms | 69,91 ms | 274 de 754 | 133 |
| 64 quadros anotados | 75,64 ms | 73,04 ms | 313 de 933 | 210 |

Para contar um acerto, a interseção dividida pela união das caixas precisa ser de pelo menos 0,50. Uma mesma pessoa pode aparecer em muitos quadros. Nos mesmos trechos, a seleção manual por cena obteve 307 e 360 acertos com 143 e 226 falsos positivos. Os tempos são do analisador no Mac, após aquecimento, sem captura ou transmissão. A limpeza da sobreposição e a verificação de movimento, medidas à parte em 100 amostras sintéticas por cenário, tiveram medianas de 0,16 ms com uma caixa e 1,09 ms com 64. A estabilidade visual, a autonomia e a temperatura ainda precisam de validação no controle.

## Relatos da IA no Agro

Para usar a IA sem internet ou sem vínculo, abra **Ao vivo → Só no controle → Iniciar IA local**. O Android pede permissão para capturar a tela que a IA vai analisar no aparelho. Autorize a captura e abra o DJI Pilot 2. A escolha vale para uma sessão e volta ao modo local na próxima abertura.

Para compartilhar a tela ou enviar relatos de uma busca autorizada, vincule o controle uma única vez.

1. No IJA-System, abra **Agro → Operacional → Relatos da IA**. Em **Vincular drone**, informe uma identificação única, por exemplo **Mavic 3 · IJA 01**, e toque em **Gerar código**. Essa identificação é manual, sem vínculo com OS ou leitura automática do número de série. Se trocar a aeronave usada com o controle, confira o vínculo e refaça-o com o nome correto.
2. Com internet, abra **Relatos** no APK. O app já usa `https://www.system.oceanoazuldrones.com.br`. Digite apenas o código de uso único, com ou sem espaços, e toque em **Vincular** em até dez minutos. A cor verde de **Relatos** indica que existe um vínculo salvo. A atualização preserva os vínculos anteriores com o respectivo servidor.
3. Para enviar relatos de uma busca, selecione **Rostos → Buscar por foto** ou **Carros → Buscar placa** e escolha **Ao vivo → IA + Agro**. Em **Abrir vídeo**, os relatos continuam automáticos com o controle vinculado. Detecções comuns, leituras incompletas e resultados ambíguos ficam fora dos relatos.
4. Abra **Relatos da IA** na mesma conta que vinculou o controle. Filtre por tipo ou situação, abra o recorte e confira o horário da captura, a origem e o recebimento. Marcar como revisado registra a conferência. A IA pode errar mesmo com duas leituras iguais.
5. Em **Relatos** no controle, confira a fila, tente **Reenviar**, apague pendências ou desconecte. Desconectar apaga a fila do aparelho. Para bloquear o acesso no servidor, use **Revogar** no Agro. Quando o controle tentar enviar e receber a recusa do servidor, ele removerá o vínculo e as pendências. Um envio em andamento pode já ter chegado. Apague no Agro os relatos recebidos que quiser remover.

O relato inclui o tipo, a origem, a hora de análise no controle, um identificador para evitar duplicidade, um JPEG com até 480 pixels no lado maior e a placa quando aplicável. Um vídeo importado recebe a hora da análise. O app mantém localmente a foto de referência e os dados usados na comparação. O relato exclui a tela completa, o vídeo, a posição GPS e a lista de registros locais. A prévia de tela, quando autorizada, pode mostrar esses dados se estiverem visíveis no controle. Durante a mesma busca, um novo relato exige uma pausa de pelo menos 12 segundos nas correspondências e um intervalo de pelo menos um minuto desde o relato anterior.

### Tela do controle ao vivo

Toque em **Ao vivo** e escolha o que o app deve fazer. Os dois modos de transmissão exigem vínculo.

| Modo | Efeito durante a sessão |
|---|---|
| Só no controle | A IA analisa a tela e mostra os alertas no aparelho. Nenhuma imagem ou relato desta sessão vai para o Agro ou para a fila. |
| IA + Agro | A IA analisa a tela, que pode incluir as marcações, e o Agro recebe a transmissão. As possíveis correspondências geram relatos privados para quem fez o vínculo. |
| Só transmitir | A equipe vê a tela sem iniciar os detectores nem gerar relatos. |

Pendências autorizadas em outras sessões continuam na fila e podem sincronizar quando a internet voltar.

1. Para compartilhar, confira a identificação do drone e o endereço do Agro. Toque em **Transmitir ao Agro**, autorize a captura no Android e abra o **DJI Pilot 2**. O Android pode incluir outros aplicativos, mensagens, menus, miniaturas e notificações que apareçam na tela. Encerre antes de abrir conteúdo particular.
2. Quem tem acesso de consulta a **Agro → Operacional → Relatos da IA** pode selecionar um drone disponível em **Tela do controle** e tocar em **Assistir ao vivo**. O piloto precisa autorizar cada transmissão. A equipe pode acompanhar o que aparece na tela, inclusive miniaturas de alertas. A lista de relatos e os recortes salvos são privados da conta que vinculou o controle.
3. Para sair do visor, toque em **Parar**. Ocultar a aba também fecha o visor. Os demais espectadores continuam assistindo. Para encerrar o envio para todos, volte ao IJA Drones ou toque na notificação de captura. Com IA ativa, **Parar transmissão** na notificação, quando disponível, mantém a análise local e interrompe a criação de novos relatos da sessão.

O controle envia uma única transmissão para o servidor. Se um espectador precisar de JPEG, todos recebem JPEG para evitar trocas contínuas de formato. Quatro segundos após o último pedido exclusivo de JPEG, o servidor pode voltar a solicitar H.264 se houver um visor compatível ativo.

O visor mostra o formato recebido, a resolução e os quadros que o navegador desenhou por segundo nos últimos três segundos. A transmissão tem atraso e serve para acompanhamento. Use o controle para pilotar. A tela é compartilhada sem áudio ou gravação de vídeo.

No [Mavic 3M Multispectral](https://ag.dji.com/pt-br/mavic-3-m/specs), a DJI especifica 1080p a 30 fps para a imagem da câmera no controle. Para o primeiro teste, deixe **Até 60 fps na tela** desmarcado. Abra uma única aba do Agro no Chrome atualizado e inicie **Só transmitir**. Quando a imagem estiver em movimento, procure **H.264 · 1280 × 720** no visor. Em seguida, experimente **IA + Agro**.

O alvo dos dois modos é 1280 × 720 a 30 fps em uma tela Full HD. A taxa de vídeo configurada é 2,4 Mb/s. O perfil leve utiliza 1,6 Mb/s, preservando a resolução e o alvo de 30 fps. A taxa efetiva depende dos quadros entregues pelo Android, do processamento do aparelho e da rede. A opção **Até 60 fps na tela** vale só para a sessão atual em **Só transmitir**. Pode deixar movimentos dos menus mais fluidos, consumindo até 4,8 Mb/s de vídeo em 720p. O app não interpola imagens.

**Como interpretar o selo do controle**

| Selo | Significado |
|---|---|
| Iniciando H.264 | O visor solicitou vídeo. O controle aguarda a primeira confirmação de recebimento pelo servidor. |
| H.264 720p | O servidor confirmou o recebimento de vídeo do codificador. Confira os fps no navegador. |
| H.264 720p · leve | O app reduziu a taxa de dados por economia, temperatura, congestionamento ou após uma falha. |
| JPEG · visor | O navegador não pediu vídeo naquele momento. Confira se existe outra aba ou outro visor ligado ao mesmo drone. |
| JPEG · temperatura | O Android sinalizou aquecimento severo. A transmissão reduz a carga enquanto o controle esfria. |
| JPEG · GPU | O controle teve dificuldade ao dividir a captura entre IA e vídeo. A indicação seguinte identifica a etapa gráfica. |
| JPEG · cópia da tela | A rota direta não conseguiu entregar uma amostra à IA. A captura voltou ao leitor de imagens. |
| JPEG com outro motivo | O selo identifica a etapa que falhou. Ao voltar ao IJA Drones, toque no resumo se ele estiver cortado para ver o nome do codificador e a última ocorrência disponível. |

O app usa apenas codificadores H.264 de hardware. Em **IA + Agro**, a GPU prepara as amostras em uma área separada, no tamanho do detector, somente quando a IA solicita. Se essa etapa falhar e o codificador aceitar o limite de quadros do Android 10 ou posterior, o app tenta a transmissão direta com uma cópia por solicitação da IA. O resumo indica **GPU** ou **cópia direta** e a última falha registrada. Se a cópia falhar, o leitor de imagens retoma a análise durante o intervalo até a próxima tentativa.

Para ver as caixas no DJI Pilot 2, use **Ao vivo → Permitir marcações** quando o botão aparecer. Desde a versão 0.9.34, se faltar a autorização, os dois modos com IA também oferecem **Permitir** antes da captura. Selecione **IJA Drones** na lista do Android e permita que apareça sobre outros apps. Ao voltar, o app abre em **Só no controle**. Para compartilhar, escolha **IA + Agro** novamente e autorize a captura da tela.

**Seguir sem caixas** mantém a análise ativa. A transmissão H.264 mostra a tela como o Android a captura. Sem a sobreposição, o vídeo fica sem caixas e sem o selo do Agro. Em JPEG, os quadros analisados ainda podem receber desenhos no próprio app. O resumo da sessão indica a ausência de sobreposição quando o Android não permite abrir essa janela.

Se uma falha for temporária, o controle volta a tentar com intervalos crescentes enquanto o espectador estiver ativo. O navegador tenta retomar a decodificação após 5, 15 e 45 segundos. Se o problema persistir, use **Parar → Assistir ao vivo** para abrir outra sessão de visualização. Quando H.264 estiver indisponível, o controle envia JPEG adaptativo de 480 a 1280 pixels no lado maior. O limite desse modo é de cerca de 12 fps sem IA ou 10 com IA. Há um orçamento de 640 KiB/s para os JPEGs e até quatro envios em andamento.

O controle verifica periodicamente se há espectador. A demanda expira após quatro segundos sem consulta. O visor retira imagens sem atualização após quatro segundos e tenta retomar enquanto a aba estiver ativa. Se a conexão cair, os quadros do ao vivo são descartados. Apenas os relatos usam a fila offline.

### Placa procurada

Digite uma placa brasileira completa, por exemplo **ABC1234** ou **ABC1D23**. Escolha se o controle deve apitar. Incline a câmera para ver a frente ou a traseira. A vista vertical pode mostrar o carro inteiro e ocultar a placa.

O primeiro acerto dá preferência ao mesmo carro na próxima leitura agendada. O aviso exige dois quadros diferentes com leitura exata em até 10 segundos. A busca processa um carro por vez, com intervalo mínimo de 1,4 segundo, e dispensa a classificação de marca e modelo. Pode perder placas distantes, borradas ou visíveis por um instante. Durante a busca, outras placas ficam fora de **Registros**. Para encerrar, use **Encerrar busca** ou troque de modo. A consulta ao Detran permanece desligada.

### Operação sem rede

A fila privada comporta 60 relatos e mantém cada pendência por até sete dias desde a captura. Se encher, o app preserva as pendências e informa em **Relatos** que o novo registro não foi salvo. A transferência roda em segundo plano. O Android agenda novas tentativas com conexão disponível. Depois de reiniciar o controle, abra o app para retomar. Ao receber a confirmação do Agro, o app remove a pendência.

No Android 6 ou posterior, a fila e a credencial usam uma chave do Android Keystore. No Android 5, ficam apenas no armazenamento privado do app, sem essa criptografia. O backup do app está desativado. O Agro oculta os relatos ao completar sete dias da captura e agenda sua limpeza a cada 15 minutos. A exclusão manual remove o recorte e a placa, preservando um comprovante até a expiração para impedir que um reenvio restaure o conteúdo.

### Ativação no servidor

Publique a versão correspondente do IJA-System com HTTPS e migração Alembic `9b24f7d6a10c`. O `Procfile` já executa `flask --app app:create_app db upgrade` na inicialização. Confira o endereço público em `PUBLIC_BASE_URL`, as permissões de **Relatos da IA** em Agro (consulta para assistir e edição para vincular ou enviar) e o agendador de limpeza. A equipe vê os vínculos ativos no seu escopo do Agro, inclusive os anteriores à atualização. O filtro usa a conta que vinculou o controle e respeita as permissões e o escopo municipal. Apenas essa conta, com permissão de edição, pode revogar o vínculo.

A prévia mantém em memória o último JPEG ou até oito lotes H.264 de 192 KiB cada por controle. Lotes com mais de 1,5 segundo expiram. A atualização de vídeo da versão 0.9.35 não exige uma nova migração. Direcione o controle e o navegador à mesma instância do servidor. Em Linux, use o `gunicorn.conf.py` do projeto com `/dev/shm` disponível em memória e gravável para compartilhar quadros entre os processos do mesmo servidor. Em desenvolvimento sem essa área compartilhada, execute em um único processo. A prévia não compartilha estado entre réplicas independentes.

## Rostos · teste com foto de referência

Use o **IJA-Drones-0.9.35.apk** em área controlada, com participantes que autorizaram o teste. A referência vale para uma busca e fica apenas em memória. A comparação funciona offline.

1. Selecione **Rostos** (ou **Mais → Rostos**) e toque em **Buscar por foto → Escolher foto**. Use uma foto frontal nítida e bem iluminada de um único participante. O seletor aceita imagens locais de até 16 MiB. Em Android 5 e 6, use um arquivo já salvo na orientação correta.
2. Escolha **Abrir vídeo** ou **Ao vivo**. Se abrir a fonte antes de escolher a foto, o app também oferece **Só detectar**. Na captura ao vivo, autorize as marcações, compartilhe a tela e depois escolha **Abrir DJI Pilot 2**. A análise ao vivo continua sem limite de tempo. Para parar, volte ao IJA Drones, toque na notificação ou encerre o compartilhamento.
3. Enquadre **até quatro rostos** de frente. Mantenha a câmera estável por alguns segundos. Se aparecerem mais de quatro rostos, a busca pausa e pede para reduzir o grupo. A comparação requer detalhes do rosto. Uma tomada vertical que mostre só o alto da cabeça é insuficiente.
4. O amarelo indica detecção. A busca exige três leituras positivas consecutivas para rostos pequenos ou em caso de dúvida recente e duas para os maiores em condições normais. Só a caixa escolhida fica verde com **Possível correspondência**. Se houver dúvida entre dois rostos, o app mantém as caixas amarelas e não apita. Com **Som ligado**, o controle emite um bip no início do alerta. Há um intervalo mínimo de oito segundos entre avisos sonoros.
5. Confira visualmente a indicação. No vídeo gravado, **Ver alerta** abre o quadro para revisão. Toque em **Encerrar busca** para descartar a referência. Trocar o modo de análise, sair do vídeo ou encerrar a sessão ao vivo também limpa a busca. O arquivo original continua no dispositivo.

### Painel de conferência

O painel **Conferir** mostra à esquerda os três últimos alertas verdes, com o mais recente em cima. Cada miniatura vem da caixa escolhida no quadro analisado. A hora é local na captura ao vivo e indica a posição no vídeo em gravações. As miniaturas continuam visíveis quando a caixa verde some. Um novo alerta na mesma região em até quatro segundos mantém a miniatura, que pode ser atualizada se o rosto aparecer pelo menos 20% maior. Uma ocorrência nova substitui a mais antiga quando o painel está cheio. É possível ver a mesma pessoa em momentos diferentes.

Ao vivo, o painel deixa os toques passarem para a câmera. A análise exclui a parte da tela coberta pelo painel, para que uma miniatura não gere um novo alerta. Mantenha os rostos no centro do enquadramento. Se o controle exibir as ações da notificação, use **Limpar rostos** para liberar a área sem parar a busca. Ao encerrar, o app apaga as miniaturas e descarta a referência. As miniaturas do painel ocupam até 121,5 KiB de pixels em memória. Limpar o painel deixa intactos os relatos já enviados ou na fila.

### Verificação da foto

Antes de começar, o app exige um único rosto inteiro, com pelo menos 80 pixels no lado menor da caixa e 28 pixels entre os olhos. Verifica a posição dos olhos e do nariz, alinha o rosto por cinco pontos e avalia luz, contraste e nitidez na região central. Se a foto falhar, o app explica o motivo e oferece **Escolher outra foto**.

O app compara os traços do recorte alinhado de 112 × 112 com os de uma cópia reduzida para 48 × 48 e ampliada novamente. Se a similaridade por cosseno ficar abaixo de 0,60, a busca pede uma foto mais nítida.

Ao selecionar a foto, o app simula o rosto em dois tamanhos, com 64 e 80 pixels no lado menor, dentro de uma prévia temporária de 960 × 540. Para aceitar a simulação, exige um único rosto perto do centro, alinhamento adequado e similaridade de pelo menos 0,60 com a foto. Se apenas uma das duas simulações passar, o app tenta uma terceira com 56 pixels. A referência combina o vetor da foto com peso 0,65 e até duas simulações aprovadas com peso 1. Após normalizar o resultado, a busca mantém um único vetor de 128 valores em memória. Se as duas primeiras tentativas falharem, preserva apenas os traços originais.

### Imagem e movimento no drone

Ao vivo, o app analisa a tela compartilhada do piloto. A busca por foto preserva até 960 × 540 pixels no Android 8.1 ou superior, com memória compartilhada reutilizável em RGB565. Em versões anteriores e se o transporte compartilhado falhar, usa até 640 × 360. A reprodução de arquivos segue os mesmos limites. **Só detectar** continua com a prévia leve.

O YuNet faz uma única detecção por amostra na busca por foto. Quando a área útil ocupa 640 pixels de largura e até 360 de altura, a entrada passa de 640 × 640 para 640 × 480. São retiradas 160 linhas de preenchimento preto abaixo da imagem. A resolução da cena e os pesos do detector permanecem iguais. As outras proporções e a detecção simples continuam em 640 × 640. O [SFace INT8 do OpenCV](https://github.com/opencv/opencv_zoo/tree/088c3571ec70df15100a5e4c26894d95951e92e9/models/face_recognition_sface) só é carregado na busca por foto. Ele processa um recorte por vez, aproveitando os detalhes da prévia maior. O app reutiliza os buffers dos dois modelos. Os limites abaixo usam o lado menor da caixa na prévia.

| Tamanho do rosto | Distância mínima entre os olhos | Similaridade mínima | Margem sobre o segundo rosto | Leituras consecutivas |
|---|---:|---:|---:|---:|
| 32 a menos de 52 pixels | 14 px | 0,60 | 0,12 | 3 |
| 52 pixels ou mais | 18 px | 0,50 | 0,08 | 2 |

A busca verifica separadamente a qualidade do rosto procurado e a dos demais rostos na cena.

- Um rosto isolado entre 30 e menos de 31 pixels pode ser verificado se tiver área de pelo menos 1.024 px², confiança do detector de pelo menos 0,88, distância entre os olhos de pelo menos 15 pixels e erro de alinhamento de até 3,5 pixels. Esse caso exige similaridade de pelo menos 0,70 e três observações consecutivas.
- Entre 31 e menos de 32 pixels, a busca exige a mesma área e confiança, pelo menos 14 pixels entre os olhos e erro de até 3 pixels. Entre 32 e menos de 52 pixels, aceita 13 pixels entre os olhos se a confiança for de pelo menos 0,90 e o erro de até 2 pixels. Em grupo, um único rosto pode usar essas tolerâncias ou combinar as duas com o limite de erro mais estrito. Isso exige que os rostos já comparados tenham pontuação inferior a 0,25. Os demais precisam passar pela verificação de ambiguidade com pontuação abaixo de 0,25 e margem mínima de 0,40.
- Em geral, a partir de 20 pixels, um rosto que não se qualifica para comparação pode ajudar a descartar uma confusão. A regra conservadora exige similaridade abaixo de 0,25 e margem de pelo menos 0,40. Para descartar outro rosto de pelo menos 24 pixels com alinhamento suficiente, o app também admite similaridade abaixo de 0,30 quando a margem chega a 0,50.
- Se outro rosto estiver mal definido, a busca pode exigir similaridade de pelo menos 0,70 para o candidato e uma terceira leitura antes do alerta. Uma caixa sem detalhes suficientes para descartar uma confusão bloqueia o aviso.

O erro de alinhamento é a raiz do erro quadrático médio dos cinco pontos faciais. A comparação usa no máximo um descritor por rosto e quatro por quadro.

### Verificação de grupos na 0.9.24

Quando há dois a quatro rostos e nenhum dos já comparados chega a 0,40 de similaridade, a busca pode reavaliar o alinhamento dos rostos que ficaram fora da regra normal. Para um rosto de pelo menos 32 pixels, exige confiança do detector a partir de 0,70, distância mínima de 13 pixels entre os olhos e erro de até 3,5 pixels. Entre 28 e menos de 32 pixels, exige confiança de pelo menos 0,89 e erro de até 3 pixels para olhos separados por 12 pixels ou mais. Se a distância ficar entre 10,5 e menos de 12 pixels, o erro máximo cai para 2,5 pixels. Para essa via adicional, a similaridade precisa chegar a 0,70 e superar o segundo candidato em pelo menos 0,40. A confirmação exige três leituras consecutivas.

Para avaliar se outro rosto pode causar confusão, o app tolera uma oscilação de um pixel no tamanho da caixa e de meio pixel na distância entre os olhos. Os mínimos nessa verificação passam de 20 para 19 pixels e de 9 para 8,5 pixels, respectivamente. A tolerância exige erro de alinhamento de até 4 pixels e não permite escolher esse rosto como candidato.

Uma caixa de confiança entre 0,30 e menos de 0,70 pode bloquear o alerta quando parece haver outro rosto parcialmente visível. O app verifica no máximo uma dessas caixas, se sobrar uma das quatro comparações. Exige pelo menos 40 pixels em grupos ou 48 pixels quando só há um rosto detectado. Essa caixa nunca gera uma indicação própria, nem aparece na tela ou no painel de conferência. Quando a seleção salta para outra posição do grupo ou logo após uma leitura ambígua, a confirmação volta a exigir três leituras.

Uma caixa com confiança abaixo de 0,50 passa a bloquear a indicação a partir de 0,15 de similaridade. Para um único rosto detectado acompanhado de uma caixa incerta menor que 52 pixels, o limite continua em 0,20. Em grupos com pelo menos dois rostos detectados, o app verifica se a caixa incerta pode ser um trecho do fundo. Para isso, o candidato precisa atingir similaridade de 0,70 e margem de 0,40 sobre os outros, inclusive sobre a caixa incerta, que deve ter similaridade inferior a 0,40. Essa exceção só vale a pelo menos 5% das bordas da imagem. Em uma grade de 100 amostras da região central, menos de 35 devem ter variação de luminância de pelo menos 5 nos dois eixos. Mesmo nesse caso, o app exige três leituras para emitir o alerta.

Se a leitura atual ou a anterior exigir três amostras, duas não bastam para alertar. Outro rosto com similaridade de 0,40 ou mais impede a indicação, inclusive quando é grande. A comparação pode parar assim que duas pontuações tornarem a decisão ambígua. Se faltar informação para descartar um rosto, o app mantém o alerta bloqueado. Os valores de similaridade não são probabilidades.

As leituras precisam vir de instantes crescentes separados por até dois segundos. As caixas precisam ter interseção sobre união de pelo menos 0,35. Quando o enquadramento muda, o app também testa a sobreposição corrigida pelo deslocamento do fundo, até 10% em cada eixo. Quando há incerteza entre as posições da grade de quatro pixels, o app verifica até oito deslocamentos adicionais de dois pixels ao redor do melhor ponto. O cálculo interrompe a soma de erros quando o deslocamento já não pode vencer nem gerar ambiguidade. A correção exige concordância de pelo menos três quadrantes. O app descarta estimativas ambíguas ou com pouca textura. Durante uma panorâmica, a caixa sobre a imagem em movimento expira em até 350 ms desde a captura para evitar que fique sobre outra pessoa.

O intervalo normal entre amostras é de pelo menos 250, 450, 650 ou 850 ms com um, dois, três ou quatro rostos, respectivamente. Ao vivo, enquanto verifica um candidato, o app pode antecipar até duas leituras em 3,5 segundos. Em grupos de três ou quatro rostos e nas confirmações que exigem três leituras, a espera pode ser encurtada em até 360 ms no total quando a análise leva até 120 ms e a resposta chega em até 165 ms. Com quatro rostos detectados e uma confirmação de três leituras, o limite de resposta para essa antecipação cai para 140 ms. O intervalo respeita o maior valor entre 180 ms e 2,5 vezes o tempo da análise. O app devolve o tempo antecipado na pausa seguinte, sem prolongar a caixa verde. Após cinco segundos sem um quadro novo, recomeça a contagem. O tempo de atualização da interface entra na espera e a limpeza da sobreposição mantém seus 70 ms.

O resumo ao vivo informa quantos quadros válidos foram analisados, quantos tinham rosto e quantos geraram uma possível correspondência. Cada quadro pode mostrar a mesma pessoa. O tempo médio de análise exclui captura, transporte e desenho.

### Resultados de grupos na 0.9.24

Contamos um acerto quando o aviso sobre o rosto correto chega antes que ele saia da cena. Usamos as próprias fotos de referência de seis rostos sintéticos, renderizadas em movimento a 960 × 540, com os modelos do APK no Mac e latência simulada. Cada bateria tem 96 cenas positivas com três ou quatro rostos.

| Avisos corretos a tempo | 0.9.23 | 0.9.24 |
|---|---:|---:|
| Bateria original, aparições de 950 ou 1.500 ms | 59/96 (61,5%) | 76/96 (79,2%) |
| Segunda bateria | 75/96 (78,1%) | 77/96 (80,2%) |
| Segunda bateria com compressão JPEG | 69/96 (71,9%) | 75/96 (78,1%) |
| Cenas novas a 24 Hz com variação de escala, inclinação e espelhamento | 48/96 (50,0%) | 50/96 (52,1%) |

Na bateria original foram 18 ganhos e uma perda. Os grupos de três passaram de 27 para 37 acertos em 48 cenas e os de quatro, de 32 para 39 em 48. Uma cena só teve aviso após a saída. Dos 20 casos sem aviso a tempo, 11 usaram o mesmo retrato. As duas versões mantiveram os 114/120 acertos do ensaio anterior de aparições rápidas e os 79/96 com variação de movimento e latência.

A bateria original orientou os ajustes. A última usou uma composição de cenas reservada até a escolha inicial da 0.9.24. Após revisar o intervalo de análise para preservar o desempenho nos testes de movimento, repetimos a bateria e os resultados permaneceram iguais. Os dois ganhos nessa bateria ocorreram em cenas com inclinação. Os grupos de três passaram de 32 para 33/48 e os de quatro de 16 para 17/48. A melhora varia com o enquadramento. A meta de 95% continua em aberto.

Nos dois testes anteriores de grupos com oclusão e no novo conjunto de 24 Hz, houve 0/144 alertas com a referência ausente nas duas versões. Com duas cópias da referência, houve 7/144 avisos nas duas versões, todos quando o detector só localizou uma delas. Não houve seleção da pessoa errada na captura. Nas 48 cenas em que a pessoa mudou rapidamente de posição, 12 tiveram pelo menos um aviso desatualizado na entrega em cada versão. O piloto deve conferir a miniatura.

Houve uma perda de desempenho em parte das cenas com rostos pequenos. Nos 96 casos adicionais com a pessoa procurada ou um dos demais rostos em tamanho reduzido, os acertos a tempo passaram de 53 para 55. Porém, o número de cenas com aviso apenas depois da saída subiu de 4 para 7. Os avisos tardios ficam fora da contagem de acertos.

O app mantém uma detecção e até quatro comparações por amostra. A verificação adicional da foto só ocorre na preparação da busca. Na bateria original, com as versões executadas separadamente no Mac, o tempo total de CPU da thread de comparação passou de 12,81 para 13,29 segundos (+3,8%). Foram 288 e 296 análises, com médias de 44,49 e 44,91 ms por análise. A medição exclui a preparação da foto, a captura e a exibição do alerta. Nenhuma medição de CPU no Mac permite prever bateria, aquecimento ou fluidez do DJI Pilot 2. Para avaliar esses pontos, compare as versões no mesmo RC Pro Enterprise com vídeos autorizados e uma foto de referência diferente dos quadros do vídeo.

### Resultados de grupos na 0.9.23

Um acerto exige que o aviso chegue na posição do rosto correto **antes da saída da cena**. Os ensaios usaram seis referências sintéticas, as mesmas fotos redimensionadas dentro das cenas, uma prévia de 960 × 540 e um relógio simulado no Mac. As cenas da segunda bateria foram separadas antes de escolher os ajustes da busca em grupo. Os retratos já eram conhecidos. A terceira bateria repete as cenas da segunda com uma compressão JPEG de qualidade 75 por quadro. Ela não reproduz o vídeo original do drone.

| Cenário com três ou quatro rostos | 0.9.22 | 0.9.23 |
|---|---:|---:|
| Bateria original, 950 ou 1.500 ms | 46/96 (47,9%) | 59/96 (61,5%) |
| Outras cenas, 1.040 ou 1.620 ms | 55/96 (57,3%) | 75/96 (78,1%) |
| Outras cenas com compressão | 53/96 (55,2%) | 69/96 (71,9%) |

Na primeira bateria, a versão recuperou 19 cenas e deixou de acertar seis. Os grupos de três mantiveram 27/48 e os de quatro passaram de 19 para 32/48. Em duas cenas a indicação só chegou após a saída do rosto. Na segunda bateria, os grupos de três passaram de 30 para 39/48 e os de quatro de 25 para 36/48. Dois dos seis retratos concentraram 17 das 21 falhas. Nas três baterias, nenhum alerta apontou outro retrato no instante da captura.

Em dois ensaios adicionais de grupos, cada um com 168 cenas, a versão anterior acertou 20/48 e 25/48 dos casos positivos. A nova acertou 24/48 e 29/48. As demais cenas testaram a ausência do alvo, a duplicação da referência e mudanças rápidas de posição.

| Condição nos dois ensaios | 0.9.22 | 0.9.23 |
|---|---:|---:|
| Alerta com a pessoa ausente | 0/96 | 0/96 |
| Alerta com duas cópias simultâneas | 6/96 | 5/96 |
| Pelo menos um alerta já desatualizado em trocas rápidas | 19/48 | 12/48 |

Os cinco avisos em duplicatas ocorreram quando o detector localizou apenas uma cópia. Uma cena passou a alertar e outras duas deixaram de alertar. Quando as duas cópias foram detectadas juntas, o app bloqueou todos os avisos. Nas trocas rápidas, a referência pode sair da posição entre a captura e a exibição. Confira a miniatura antes de concluir que o rosto corresponde à foto.

No teste de pares e aparições breves, a verificação da possível segunda caixa eliminou dois avisos adicionais da versão intermediária. As duas versões entregues ficaram com 2/48 cenas com alerta em duplicatas. Os testes anteriores de aparições rápidas e de movimento com latência variável mantiveram 114/120 e 79/96 acertos. No ensaio de quatro quadros com presença contínua, os acertos passaram de 157 para 155/160, com 61/64 nas quatro menores escalas em ambas as versões. Os 120 controles desse ensaio ficaram sem alerta.

A preparação da foto faz duas detecções adicionais apenas ao iniciar a busca. Durante a comparação horizontal, a sessão e o espaço de entrada do YuNet são compartilhados. Os novos buffers de saída somam cerca de 394 KiB. Em 32 amostras junto à borda inferior, ambas as alturas de entrada localizaram os rostos. As caixas mudaram em até 2,94 pixels na imagem de 640 × 360.

Na bateria original, a busca passou de 269 para 288 análises porque mais rostos chegaram à etapa de confirmação. Com as versões executadas separadamente no Mac, a média de CPU da comparação passou de 44,98 para 44,89 ms por análise. O total passou de 12,10 para 12,93 segundos (+6,8%). Outras duas medições com cargas diferentes variaram de −0,9% a +10,1% no tempo total. Essas medições excluem a preparação inicial da foto, a captura e a exibição do alerta.

A meta de 95% em grupos continua em aberto. Para medir o desempenho no RC Pro Enterprise, use vídeos de participantes autorizados, uma foto de referência diferente da imagem do vídeo e trechos sem a pessoa. Registre separadamente acertos a tempo, avisos tardios e indicações indevidas. A fluidez do DJI Pilot 2, a bateria e o aquecimento precisam ser medidos no próprio controle.

### Aparições rápidas na 0.9.22

Contamos um acerto quando o aviso sobre o rosto correto chega **antes de o rosto sair da cena**. Usamos os modelos do app no Mac, retratos sintéticos redimensionados e um relógio simulado com a busca já iniciada. O primeiro ensaio orientou os ajustes. Ele usa dois retratos e mede a repetição de uma foto conhecida em condições controladas. Os outros dois ensaios mostram como o resultado varia com a cena.

| Sequências com o rosto procurado | 0.9.21 | 0.9.22 |
|---|---:|---:|
| 1 a 4 rostos, 900 ou 1.450 ms | 105/120 (87,5%) | 114/120 (95,0%) |
| Movimento e latência variáveis, 820 ou 1.290 ms | 76/96 (79,2%) | 79/96 (82,3%) |
| 3 ou 4 rostos, seis referências, 950 ou 1.500 ms, câmera simulada a 30 Hz | 36/96 (37,5%) | 46/96 (47,9%) |

No primeiro ensaio, a nova versão recuperou nove casos e manteve todos os acertos anteriores. A mediana até o alerta nos 105 acertos em comum caiu de 588 para 561 ms. Os seis casos que continuaram sem aviso eram de grupos de três ou quatro rostos. Nas 200 sequências, incluindo 80 controles, o total de análises passou de 667 para 669. O segundo ensaio teve quatro ganhos e uma perda. O terceiro teve 13 ganhos e três perdas. Nenhuma versão indicou uma pessoa diferente da referência no instante da captura nesses testes.

Os 80 controles do primeiro ensaio e os 64 do segundo ficaram sem alertas. Em outro teste de 144 cenas breves, o número de cenas com aviso diante de duas cópias simultâneas caiu de 4/48 para 2/48. Nos dois casos restantes, o detector só viu uma cópia. Com trocas de posição ou de retrato a cada 105 a 132 ms, as duas versões emitiram alerta em 13 de 48 cenas. A cena pode mudar entre a captura e o aviso. A miniatura representa o que foi capturado e ainda exige conferência.

O app continua usando uma detecção por amostra e até uma comparação por rosto. Se um dos rostos do grupo não tiver tamanho, confiança ou distância entre os olhos suficientes para descartar uma confusão, o app interrompe a verificação antes de calcular os descritores. Na prévia horizontal RGB565, copia somente as linhas úteis e preenche as restantes com preto.

No Mac, o tempo de CPU da thread de comparação no primeiro ensaio passou de 27,82 para 27,19 segundos no total (−2,3%) e de 41,7 para 40,6 ms por análise em média. No terceiro, o número de análises subiu de 257 para 269. O tempo total passou de 12,01 para 12,53 segundos (+4,3%) e a média por análise de 46,7 para 46,6 ms. A medição cobre apenas a comparação e varia com a carga do computador. No terceiro ensaio, o desempenho também variou por retrato, de um a 12 acertos em 16 aparições por referência na nova versão.

Esses ensaios não medem alcance em metros, precisão em voo, temperatura ou bateria. Para comparar as versões no RC Pro Enterprise, use o mesmo vídeo com participantes autorizados, marque os instantes de entrada e saída de cada rosto e inclua trechos sem a pessoa. Conte os avisos corretos entregues a tempo, os tardios e os indevidos separadamente. Verifique o tempo médio de IA no resumo da sessão e a fluidez do DJI Pilot 2.

### Continuidade do alerta na 0.9.21

Em séries de dez quadros com câmera fixa ou em movimento, a 0.9.20 alertou em 20/24 sequências positivas e a 0.9.21 em 21/24. Os quadros verdes passaram de 133 para 136. As interrupções passaram de cinco para seis, contando cada vez que um alerta desapareceu no quadro seguinte com a referência em cena. Houve uma indicação nova e breve. Nenhuma das 36 sequências de controle gerou alerta.

Em outro ensaio, simulamos aparições de 900 e 1.450 ms com um a quatro rostos, cinco tamanhos e movimento de câmera. Usamos os modelos do app com um relógio simulado. O custo hipotético da análise foi de 25 ms mais 20 ms por rosto, além de 25 ms para as demais operações antes de exibir o resultado. A latência do controle físico pode ser diferente.

| Aparições breves | 0.9.20 | 0.9.21 |
|---|---:|---:|
| Alerta correto com imagem capturada durante a aparição | 100/120 | 105/120 |
| Alerta entregue antes de o rosto sair da cena | 99/120 | 105/120 |
| Alertas indevidos em cenas sem o alvo ou com cópias | 0/80 | 0/80 |
| Mediana até o primeiro alerta nas 99 sequências acertadas a tempo por ambas | 590 ms | 571 ms |
| Total de quadros analisados nas 200 sequências | 658 | 667 |

O ritmo adaptativo resultou em 1,4% mais análises nesse ensaio. Ao repetir as 200 sequências no Mac, o tempo de CPU da thread que compara os rostos passou de 25,38 s para 26,21 s no total (+3,3%) e de 38,6 ms para 39,3 ms por análise em média. Essa medição cobre apenas a comparação. A preparação da imagem no YuNet passou a usar blocos de 4.096 pixels e o vetor temporário diminuiu de 1.638.400 para 49.152 bytes, uma economia de 1,52 MiB. Essas medidas não estimam o consumo de bateria nem a fluidez do DJI Pilot 2.

Em outra simulação com aparições de 820 e 1.290 ms, custos variáveis e outros movimentos, os avisos entregues a tempo passaram de 67/96 para 76/96. A nova versão recuperou dez situações e perdeu uma que a anterior acertava. As duas ficaram sem alerta nos 64 controles.

### Validação da busca por foto

O teste local usou dois retratos sintéticos em cenas de 1920 × 1080. Variamos o tamanho, a posição e o deslocamento do fundo junto com os rostos. Cada sequência tem três amostras com intervalo de 500 ms. Um acerto requer que o alerta verde apareça sobre o retrato correto. As 144 sequências de controle incluem 96 sem o alvo e 48 com duas cópias da mesma referência.

| Versão e prévia | Acertos com alvo único | Acertos nas duas panorâmicas maiores | Alertas indevidos nos controles | Mediana da análise no Mac |
|---|---:|---:|---:|---:|
| 0.9.17 em 470 × 264 | 18/144 | 6/72 | 0/144 | 23,5 ms |
| 0.9.18 em 640 × 360 | 52/144 | 26/72 | 0/144 | 24,4 ms |
| 0.9.18 em 960 × 540 | 96/144 | 48/72 | 0/144 | 34,0 ms |
| 0.9.19 em 640 × 360 | 109/144 | 55/72 | 0/144 | 38,7 ms |
| 0.9.19 em 960 × 540 | 143/144 | 72/72 | 0/144 | 41,0 ms |
| 0.9.20 em 640 × 360 | 112/144 | 56/72 | 0/144 | 38,3 ms |
| 0.9.20 em 960 × 540 | 143/144 | 72/72 | 0/144 | 41,5 ms |
| 0.9.21 em 640 × 360 | 117/144 | 58/72 | 0/144 | 38,2 ms |
| 0.9.21 em 960 × 540 | 143/144 | 72/72 | 0/144 | 40,7 ms |

Cada ensaio usou 864 análises com ONNX Runtime 1.20.0 no Mac ARM64. A coluna de panorâmicas considera o subconjunto com deslocamentos horizontais de 86 e −124 pixels por amostra em Full HD. Os tempos excluem captura, transporte e desenho. A prévia maior torna mais rostos elegíveis para a etapa de comparação e pode aumentar o custo por quadro.

Em um ensaio com borrão horizontal de nove pixels e compressão JPEG de qualidade 62 nas duas panorâmicas maiores, as versões 0.9.19 a 0.9.21 acertaram 33/36 sequências em 960 × 540. Todas ficaram sem alerta nas 36 sequências de controle.

### Variação de cenas e referências

Neste ensaio, os mesmos dois retratos apareceram em cenas com até quatro rostos, dez tamanhos, mudanças de luz, rotação, deslocamento e três fundos. Cada sequência teve quatro amostras em 960 × 540. As quatro versões receberam imagens idênticas. O ensaio também orientou os ajustes do aplicativo.

| Resultado por sequência | 0.9.18 | 0.9.19 | 0.9.20 | 0.9.21 |
|---|---:|---:|---:|---:|
| Acertos com o rosto presente continuamente | 67/160 | 147/160 | 151/160 | 157/160 |
| Acertos nas quatro menores escalas desse grupo | 0/64 | 51/64 | 55/64 | 61/64 |
| Acertos quando o rosto saiu ou reapareceu | 10/40 | 14/40 | 14/40 | 14/40 |
| Alertas indevidos com o rosto ausente, trocas de posição ou duplicatas | 7/120 | 0/120 | 0/120 | 0/120 |

Nas quatro menores escalas, a taxa passou de 85,9% para 95,3%. Os três casos sem confirmação ficaram sem três leituras válidas consecutivas. Em outro conjunto com grupos pequenos, a melhora foi de 50/60 para 55/60. Nenhum dos 60 grupos com uma segunda cópia da referência gerou alerta.

Em 144 sequências adicionais com seis referências e intervalos fixos entre quadros, as versões 0.9.20, 0.9.21 e 0.9.22 deram os mesmos alertas nos mesmos quadros. Houve zero alerta nos 72 casos com a referência ausente e nos 36 com alternância de identidade ou troca de posição. Em dois dos 36 casos com a referência duplicada, houve alerta quando o detector localizou apenas uma das duas cópias. Quando as duas foram detectadas, a indicação foi bloqueada.

Para variar as referências, testamos sete retratos sintéticos, incluindo os dois anteriores. Seis passaram pela análise inicial. O detector apontou mais de um rosto no sétimo. Em três tamanhos, as versões 0.9.19 a 0.9.21 acertaram 12/18 sequências e ficaram sem alerta nas 108 sequências com outro retrato. As três versões recusaram três cópias pixeladas e duas com iluminação extrema.

Todos os ensaios usaram as próprias fotos de referência redimensionadas. Uma panorâmica simulada não representa todas as condições de voo, como mudanças de ângulo, reflexos e diferentes imagens da mesma pessoa. As contagens medem alertas por sequência e não estimam a precisão em campo nem permitem calcular alcance em metros.

Para validar no controle, compare os alertas com a gravação de um ensaio autorizado, incluindo trechos sem o participante e com pessoas diferentes da referência. Registre também quantos quadros foram analisados durante o mesmo intervalo, o tempo médio indicado no resumo e se houve perda de fluidez no DJI Pilot 2. A confirmação visual pelo operador continua necessária.

## Tela inicial e reprodução

O APK de teste **IJA-Drones-0.9.15.apk** atualiza o **LarvaScan Carros 0.9.14** sem trocar o identificador Android `br.com.ijadrones.larvascan.carrosteste` nem a chave de teste. O nome exibido no controle passa a ser **IJA Drones**. Essa edição não inclui vídeos internos nem o cadastro da frota. A consulta externa de placas continua desativada.

1. Escolha o que analisar na faixa inferior. A partir de 730 dp de largura, os sete modos ficam visíveis. Abaixo disso, abra **Mais** para ver **Aproximação**, **Água rasa** e **Rostos**.
2. Confira o modo selecionado e ajuste a análise no alto da tela. Em **Pessoas**, mantenha **Auto** ou toque no seletor para fixar **Vertical**, **Aéreo** ou **Leve**.
3. Toque em **Abrir vídeo** para escolher um arquivo local ou em **Ao vivo** para iniciar a autorização de captura. A foto do drone na tela inicial é ilustrativa. O app não verifica a conexão com o equipamento.
4. Durante a reprodução, troque o modo na lateral esquerda. Deslize a lista em telas baixas. Toque no vídeo ou no ícone de ampliação junto ao relógio para recolher o cabeçalho e a lista. Os controles de reprodução e as marcações continuam disponíveis. Repita o toque para restaurar a tela.
5. Use **Ver detecção** para revisar o quadro. A seta no canto superior esquerdo encerra a reprodução e volta à tela inicial.

A interface usa a [logo da IJA Drones](../../app/static/img/logo_ija_drones.png) com a cor branca aplicada pelo Android e a [foto do drone](../../app/static/img/equipamentos/matrice-4.png) já existente no projeto. A ilustração fica oculta durante a reprodução. A versão 0.9.15 mantém os arquivos de IA da 0.9.14.

## Edições de bancada

APK de bancada para Android 5.0 ou posterior, ARM de 32 ou 64 bits. A versão com o sufixo **-OS** contém filmagens reais de serviço e é para uso interno. A detecção, o reconhecimento de placas e a comparação de veículos rodam localmente. A rede é usada para vincular, sincronizar os relatos e transmitir a tela quando autorizado. O app dispensa permissões de câmera, localização e microfone e não envia comandos ao drone.

## Teste no monitor

1. Copie o APK para o microSD ou pendrive e abra o arquivo no gerenciador do controle. A atualização de uma instalação existente exige o mesmo pacote e a mesma chave de assinatura. Uma edição de teste com pacote separado mantém os próprios registros.
2. Para filmagens próprias, use **Abrir vídeo**. Somente na edição **-OS**, você também pode tocar em **Vídeos de OS** e escolher a **OS 5237**. O modo gravado funciona sem compartilhamento de tela e sem drone.
3. Confira se a imagem e o tempo avançam. O player espera a primeira resposta da IA antes de iniciar. Se o primeiro motor falhar, o app tenta uma vez o motor de reserva. Se ambos falharem, confira o aviso e toque em **Tentar IA**. A aba inicial é **Água**.
4. Na primeira passagem, o azul indica água visível e o amarelo indica possíveis recipientes ou estruturas que acumulam água. Toque em **Água + recipientes** para mostrar cada categoria separadamente. O modelo não classifica o tipo de recipiente ou de corpo d’água.
5. Ao aproximar a câmera, selecione **Larvas**. A troca preserva a posição do vídeo e a pausa. Nos três trechos internos, a ampliação digital começa aos 5 s. **Ir a 8 s** pausa perto do momento anotado pela equipe. Use **Continuar** ou **Repetir** para conferir o movimento.
6. Para passar para outra OS ou arquivo local, toque em **Outro vídeo**. O novo arquivo também aguarda a IA.

**Pessoas** e **Rostos → Só detectar** contam detecções por quadro. **Água**, **Aproximação**, **Água rasa** e **Larvas** usam como base os modelos apontados por `app/resources/larvascan/models/current.json` na compilação. A versão 0.9.4 aplica os ajustes locais de larvas e pessoas apenas no APK. Na versão 0.9, o motor IJA executa a lógica local de análise de quadros de `detector-worker.js` com um adaptador de imagem OpenCV e QuickJS. A imagem, o ritmo de amostragem e os quadros de referência diferem do navegador. O motor de reserva é o ONNX Runtime com um modelo por vez. As revisões assistidas online ficam fora do APK. As marcações exigem revisão visual e não confirmam foco ou espécie.

## Pessoas com a câmera para baixo · 0.9.14

Abra **Pessoas → Vertical**. Mantenha a câmera voltada para baixo e o enquadramento estável por alguns instantes. O ganho principal vem de comparar o quadro atual com o anterior. O primeiro quadro e os instantes após uma pausa, salto ou mudança brusca de cena podem ter menos marcações. Use **Aéreo** para filmagens inclinadas. Mesmo sem marcações, confira toda a imagem.

Esta edição mantém os mesmos modelos e a mesma resolução da 0.9.13. No modo Vertical, a comparação mede mudanças de brilho em duas regiões pequenas no centro de cada proposta e desconta a variação de fundo. Quando o enquadramento muda pouco, o app tenta compensar deslocamentos de até dois pixels. Um ajuste de contraste pode reposicionar o centro da caixa em até um pixel por eixo. Em áreas com muita textura, como vegetação, o app evita corrigir o deslocamento pelo padrão do fundo e limita a margem das caixas. Quando a câmera está estável, há uma segunda verificação de sobreposição após ajustar a margem de alvos isolados.

### Comparação com a 0.9.13

Um acerto exige IoU ≥ 0,50 com uma anotação ainda disponível, por quadro. A cobertura mede a parcela de aparições encontradas. A precisão mede a parcela de marcações corretas. O mesmo indivíduo pode aparecer em diversos quadros. Os testes temporais usam uma imagem anterior real da mesma sequência para cada quadro avaliado, sem ler os rótulos do anterior. O intervalo lógico de 300 ms ativa o histórico. A frequência real de captura é desconhecida.

| Sequência e uso da amostra | Pares | Aparições | Acertos antes → agora | Cobertura antes → agora | Falsos positivos antes → agora |
| --- | ---: | ---: | ---: | ---: | ---: |
| L79090, referência original | 20 | 183 | 70 → 88 | 38,25% → 48,09% | 28 → 26 |
| L79090, validação | 22 | 208 | 87 → 108 | 41,83% → 51,92% | 25 → 15 |
| L79090, comparação da 0.9.13 | 24 | 236 | 79 → 102 | 33,47% → 43,22% | 30 → 21 |
| L79090, nova conferência | 32 | 304 | 109 → 132 | 35,86% → 43,42% | 41 → 21 |
| L79090, teste final | 16 | 156 | 61 → 64 | 39,10% → 41,03% | 16 → 8 |
| Praça people_0008, comparação da 0.9.13 | 12 | 453 | 80 → 126 | 17,66% → 27,81% | 93 → 79 |
| Praça people_0008, nova conferência | 16 | 568 | 103 → 147 | 18,13% → 25,88% | 108 → 83 |
| Campo ppl_4, ajuste de margem | 13 | 148 | 15 → 26 | 10,14% → 17,57% | 47 → 37 |
| Campo ppl_4, teste final | 14 | 159 | 11 → 20 | 6,92% → 12,58% | 40 → 30 |

Nos 20 quadros de referência, a precisão passou de 71,43% para 77,19%. Ainda houve 95 omissões. Os totais de falsos positivos caíram, mas em cinco dos vinte quadros o número aumentou. Sem histórico, a mesma amostra manteve 40 acertos e 18 falsos positivos nas duas versões, cobertura de 21,86%. Não houve marcações em oito imagens isoladas sem pessoas anotadas, quatro urbanas e quatro naturais, já conhecidas de testes anteriores.

Somando os 114 pares de L79090, a cobertura passou de 37,35% para 45,45% (406 → 494 acertos em 1.087 aparições). Os falsos positivos caíram de 140 para 91. Em 16 imagens isoladas da praça, as duas versões acertaram 49 de 665 aparições (7,37%) e produziram 96 falsos positivos.

O conjunto original, as validações da 0.9.13 e o primeiro lote de campo orientaram os ajustes. Os dois lotes de teste final foram separados após os ajustes. Nesses 30 pares, a cobertura passou de 22,86% para 26,67% (72 → 84 acertos em 315 aparições) e os falsos positivos caíram de 56 para 38, com aumento em dois quadros. Os lotes novos são de instantes diferentes das mesmas sequências e têm resultados correlacionados. O campo e a praça são vistos de cima, sem ângulo exato informado. Os números não estimam a cobertura em voos da IJA.

### Peso no controle e reprodução

O APK de teste mantém o nome **LarvaScan Carros** e a assinatura da 0.9.13. Ambos ocupam 102.022.589 bytes e têm arquivos de modelos idênticos. O Vertical continua com uma inferência de 1.216 × 688 por amostra, até duas threads de CPU e o mesmo plano de luminância de 836.608 bytes. A compensação lê o plano com um deslocamento e não cria outra imagem. O detector de carros e as consultas externas permanecem como na versão anterior.

Em um teste Java no Mac com 400 medições alternadas por versão sobre as mesmas saídas da IA dos 20 pares de referência, a mediana da comparação e decodificação passou de 0,701 para 0,761 ms. Essa medição exclui a rede neural. O tempo total, a bateria e o aquecimento no DJI RC Pro Enterprise ainda precisam de teste no equipamento.

O [registro por imagem](training/vertical-014.csv) inclui nomes originais, diferença de índices, hashes e contagens das duas versões. Os diretórios são relativos a `.local`. Para reproduzir, use [PeopleAndroidBench](tests/PeopleAndroidBench.java) conforme a seção seguinte, com `-Dpeople.vertical=true` e `-Dpeople.details=true`. Use a pasta `current_dir` para os JPEGs atuais com TXT e a pasta `previous_dir` para os anteriores, renomeados com o mesmo nome dos atuais. As imagens e os rótulos não integram o APK. As [fontes e licenças](src/main/assets/licencas/pessoas-aereo.txt) continuam as mesmas.

## Histórico do modo Vertical · 0.9.13

Ao abrir **Pessoas**, o botão começa em **Vertical**. Para esse modo, aponte a câmera para baixo e mantenha o enquadramento estável por alguns instantes. O app compara uma pequena área em torno de cada possível pessoa com o quadro anterior. O movimento localizado ajuda a confirmar marcações de baixa confiança. Uma pessoa parada pode ser detectada pela imagem atual. Confira também as áreas sem marcação.

Toque no botão para alternar entre **Vertical**, **Aéreo** para imagens inclinadas e **Leve** para menor uso de CPU. A escolha é manual e vale tanto em **Ao vivo** como em **Abrir vídeo**. O app não recebe o ângulo do gimbal. A configuração de Carros é independente e a consulta de placas continua desligada. A edição de teste **LarvaScan Carros** atualiza a 0.9.12 com a mesma assinatura e não inclui vídeos de OS nem dados de frota.

### O que mudou no processamento

O Vertical usa um modelo dedicado a pessoas pequenas com variação de rotação, tamanho e compressão. Mantém uma inferência com até duas threads por quadro analisado e a entrada de 1.216 × 688 pixels. Só o modelo escolhido fica ativo. A nova versão do APK de teste cresceu 2.973.770 bytes. A comparação temporal reutiliza um plano de luminância de 836.608 bytes, cerca de 0,80 MiB. O app não salva esse plano em disco.

O movimento precisa ser mais intenso no centro de uma proposta da IA do que ao redor. O histórico é descartado ao trocar o detector, mudar a geometria, avançar ou voltar no player, receber um quadro escuro ou ultrapassar 1,5 s entre amostras. Quando a variação do quadro inteiro é grande, o app ignora a comparação. As caixas recebem menos margem em aglomerações para reduzir a sobreposição. Os números continuam locais ao quadro e não identificam as pessoas.

### Resultados da câmera vertical

O teste usa o código do app com Robolectric, gráficos nativos e ONNX Runtime 1.20.0 no Mac. Cada acerto exige IoU ≥ 0,50 e uma anotação ainda livre. Cobertura é a parcela das aparições encontradas. Precisão é a parcela das marcações que acertaram. Uma pessoa pode aparecer em vários quadros. Em objetos de poucos pixels, um erro pequeno na posição ou nas dimensões pode gerar uma omissão e um falso positivo ao mesmo tempo.

| Cena | Modo | Acertos | Falsos positivos | Omissões | Precisão | Cobertura |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Estacionamento L79090, 20 quadros originais | Aéreo 0.9.12 | 15 | 26 | 168 | 36,59% | 8,20% |
| Mesmos 20 | Vertical isolado | 40 | 18 | 143 | 68,97% | 21,86% |
| Mesmos 20 | Vertical com quadro anterior | 70 | 28 | 113 | 71,43% | 38,25% |
| Estacionamento L79090, 24 quadros novos | Aéreo 0.9.12 | 18 | 49 | 218 | 26,87% | 7,63% |
| Mesmos 24 | Vertical isolado | 38 | 16 | 198 | 70,37% | 16,10% |
| Mesmos 24 | Vertical com quadro anterior | 79 | 30 | 157 | 72,48% | 33,47% |
| Praça people_0008, 12 quadros novos | Aéreo 0.9.12 | 34 | 91 | 419 | 27,20% | 7,51% |
| Mesmos 12 | Vertical isolado | 26 | 69 | 427 | 27,37% | 5,74% |
| Mesmos 12 | Vertical com quadro anterior | 80 | 93 | 373 | 46,24% | 17,66% |

Os 20 quadros originais já eram conhecidos e ajudaram a revisar a margem das caixas e o limiar. Na validação separada de 22 quadros L79090, o Vertical com quadro anterior encontrou 87 de 208 aparições, com 25 falsos positivos. Em 16 imagens isoladas da praça usadas para avaliar a margem, encontrou 49 de 665, com 96 falsos positivos, ante 47 acertos e 139 falsos positivos do Aéreo.

Os 24 e 12 quadros novos ficaram fora do ajuste e são de outros instantes dessas mesmas duas sequências. Nenhum quadro de avaliação entrou no treino. A praça é vista de cima, sem ângulo exato informado. O Vertical perdeu cobertura em imagens isoladas dessa praça. Os resultados dependem muito da cena, da escala e do movimento. A cobertura ainda está longe de 95%.

Cada teste temporal processa o JPEG anterior como uma amostra comum e avalia apenas a imagem seguinte. Os arquivos anteriores não fornecem rótulos à IA. O teste usa 300 ms sintéticos para habilitar o histórico e isola pares consecutivos por tempo. A diferença entre índices varia de 2 a 82 nos 20 pares originais e de 2 a 107 nos 24 novos. Na praça é de 20 índices. A taxa real de captura desses pares não foi confirmada. Os resultados não medem a taxa de detecção em vídeo contínuo no controle.

Nos 20 quadros originais, a mediana de prévia e análise foi 91,78 ms no Aéreo e 87,68 ms no Vertical com histórico, em bancada. Repetindo na ordem inversa, o Vertical levou 88,28 ms e o Aéreo 85,50 ms. Os tempos oscilam entre execuções. O teste exclui aquisição, comunicação entre processos e desenho. O consumo de bateria, aquecimento e latência no DJI RC Pro Enterprise ainda precisam de medição em campo.

### Reprodução e créditos

O treino usa os dois checkpoints da 0.9.12, as fontes anteriores e 53 imagens adicionais do [Small Object Aerial Person Detection Dataset](https://doi.org/10.5281/zenodo.7740081). Os 4.037 recortes de 277 imagens são usados nas duas saídas. O [script de ajuste](training/fit_vertical_people.py) usa a quarta época do ciclo de doze. O treinamento pode variar entre execuções no MPS. A exportação a partir dos dois checkpoints escolhidos reproduz o ONNX conferido por SHA-256 em `build.py`.

Depois do treino do Aéreo descrito abaixo, coloque os novos pares originais em `.local/nadir-external/dev` conforme [vertical-splits.csv](training/vertical-splits.csv) e execute `python training/fit_vertical_people.py .local .local/people-fit`. O modelo gerado fica em `.local/people-fit/pessoas-vertical.onnx` para avaliação separada.

Em [PeopleAndroidBench](tests/PeopleAndroidBench.java), use `-Dpeople.images=/caminho/atuais` para a pasta de imagens e TXT de referência. Passe `-Dpeople.vertical=true` para Vertical e acrescente `-Dpeople.previous=/caminho/anteriores` no teste temporal. Cada JPEG anterior deve ter o mesmo nome do correspondente atual em sua própria pasta. Os manifestos registram os nomes de origem e hashes dos [pares originais](training/vertical-pairs.csv), [novos pares do estacionamento](training/vertical-confirm.csv) e [novos pares da praça](training/vertical-campus.csv). Veja as [licenças](src/main/assets/licencas/pessoas-aereo.txt).

A prévia `build/Pessoas-0.9.13-Vertical.png` mostra o quadro L79090_frame_0103 de Kürşat Kömürcü, [Drone Imagery Object Detection - YOLO](https://doi.org/10.17632/2x835nv2nh.1), 2024, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), redimensionado com as marcações do app. São três acertos em dez aparições.

## Pessoas vistas do drone · 0.9.12

Abra **Pessoas → Aéreo** para usar o detector de pessoas pequenas em **Ao vivo** ou **Abrir vídeo**. O APK de teste mantém o nome **LarvaScan Carros** e a chave da 0.9.11 para permitir atualização. O modo **Leve** continua disponível pelo mesmo botão, inclusive para experimentar em imagens mais próximas. A seleção de Carros é independente.

As caixas turquesa sugerem onde procurar. Os números indicam posições no quadro atual e podem mudar entre quadros. Para examinar um vídeo, pause, toque em **Ver detecção** e escolha a marcação. Use **Ampliar** e **Próxima** para ver uma área com até 4×. Se nada for detectado, use **Ver quadro** para ampliar um ponto manualmente. A ampliação usa a prévia já analisada. Confira visualmente a imagem inteira, inclusive áreas sem marcação. A pontuação de uma caixa mede a resposta do detector e não garante a presença de alguém.

### Custo no controle

O detector usa só as três primeiras escalas da rede Mayaku e duas saídas dedicadas a pessoas, combinadas num único tensor. O app executa uma inferência por quadro analisado com até duas threads de CPU. A entrada do modelo é de 1.216 × 688 pixels. Uma imagem 16:9 ocupa 1.216 × 684 pixels, ante 800 × 450 na versão 0.9.11. Para detectar pessoas pequenas, a rede avalia posições separadas por quatro pixels. O app combina as previsões sobrepostas e limita a influência de grupos de previsões fracas. Mostra até 64 marcações em um quadro. Os modos de Carros e Leve mantêm seus pesos originais. Não há consulta externa ou leitura de placas em Pessoas.

No Android 8.1 ou posterior, a prévia RGB565 circula em memória compartilhada entre o app e o serviço local. Cada processo reutiliza seu bitmap enquanto as dimensões permanecem iguais. Em 16:9, os pixels da prévia ocupam 1.663.488 bytes. Os testes de transporte verificam que a mensagem fica abaixo de 4 KiB, com uma única análise em andamento. A captura ao vivo aproveita a cópia direta de RGBA em telas sem espaçamento extra por linha. O caminho antigo continua disponível para linhas com preenchimento. No Android anterior a 8.1, a captura continua limitada a 800 × 480 e o modelo recebe a prévia ampliada. Se o envio ou o processo da IA falhar, o aplicativo tenta o Leve uma vez com uma imagem menor.

### Avaliação

Um acerto exige interseção sobre união (IoU) de pelo menos 0,50 com uma caixa de referência ainda livre no quadro. Precisão é a fração das marcações do app que acertaram. Cobertura é a fração das anotações que o app encontrou. A mesma pessoa pode aparecer em vários quadros.

| Conjunto | Versão Aéreo | Acertos | Falsos positivos | Omissões | Precisão | Cobertura |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Validação, 118 imagens | 0.9.11 | 268 | 330 | 864 | 44,82% | 23,67% |
| Validação, 118 imagens | 0.9.12 | 468 | 315 | 664 | 59,77% | 41,34% |
| Reserva, 84 imagens | 0.9.11 | 148 | 220 | 564 | 40,22% | 20,79% |
| Reserva, 84 imagens | 0.9.12 | 262 | 209 | 450 | 55,63% | 36,80% |

As 118 imagens de validação orientaram a escolha da resolução, da rede e da regra de combinação. As 84 imagens da reserva ficaram fora dessas decisões. Nenhuma delas entrou no treino. Os quadros podem mostrar os mesmos cenários e pessoas. Os vídeos de estacionamento e de ruas da reserva são os mesmos da validação, em instantes diferentes. Os resultados ficam abaixo da meta de 95% e ainda precisam de validação em voos da IJA.

| Cena na reserva | Imagens | Anotações | Acertos 0.9.11 → 0.9.12 | Falsos positivos 0.9.11 → 0.9.12 | Cobertura 0.9.12 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Estacionamento KIOS a 40 m | 12 | 246 | 77 → 121 | 50 → 49 | 49,19% |
| Estacionamento KIOS a 60 m | 12 | 185 | 48 → 102 | 72 → 55 | 55,14% |
| Cidade, sequência L74575 | 20 | 55 | 6 → 9 | 35 → 58 | 16,36% |
| Cidade, sequência L79090 | 20 | 183 | 13 → 15 | 54 → 26 | 8,20% |
| Ambiente natural | 20 | 43 | 4 → 15 | 9 → 21 | 34,88% |

A vista quase vertical de L79090 é a maior limitação. A sequência contém pessoas muito pequenas entre carros e elementos do piso. As alturas e os ângulos variam e as anotações podem ser imprecisas. Uma caixa deslocada por poucos pixels pode contar como um falso positivo e uma omissão. O total de falsos positivos caiu, mas houve aumentos em L74575 e em ambientes naturais.

No vídeo 11 do KIOS, a 60 m com câmera fixa e visão oblíqua, foram 64 acertos em 183 caixas (34,97%) e 49 falsos positivos, ante 35 acertos (19,13%) e 36 falsos positivos na 0.9.11. Estes 12 quadros são uma comparação adicional, separada da reserva.

Em Robolectric com gráficos nativos, ONNX Runtime 1.20.0 e Mac, as medianas de preparação da prévia RGB565 e análise nas 118 imagens foram 87,77 ms na versão 0.9.11 e 92,06 ms na 0.9.12. É uma diferença de aproximadamente 5% entre as medições. O teste exclui decodificação, captura de tela, comunicação entre processos e desenho das marcações. Bateria, latência, memória total e aquecimento no RC Pro Enterprise ainda precisam de medição no equipamento.

### Reprodução do ajuste para pessoas

As [fontes e licenças](src/main/assets/licencas/pessoas-aereo.txt) e o [manifesto com hashes](training/people-splits.csv) descrevem os pares JPEG e TXT no formato YOLO com classe 0. Os dados ficam fora do APK e do Git em `.local/<dataset>/<split>/`. Os grupos `dev` e `more` são de treino, `check` é de validação, `hold` é a reserva e `extra` contém 12 imagens do vídeo 11 do KIOS que já serviram para verificar a 0.9.11.

A rede calcula características uma vez e faz duas previsões por posição usando os mesmos dados. O primeiro ajuste usou 6.500 recortes de 335 imagens com 2.982 caixas. O segundo usou essas imagens mais 81 fotos de ambientes naturais, totalizando 7.796 recortes de 416 imagens com 3.077 caixas. Cada treino durou 24 épocas. O exportador verifica a equivalência numérica da saída ONNX com PyTorch. O modelo aéreo para pessoas ocupa 3.200.471 bytes. As versões das dependências estão em [fit_aerial_people.py](training/fit_aerial_people.py).

```sh
python training/fit_aerial_people.py .local .local/people-fit
python training/export_aerial_people.py .local/people-fit/initial/head24.pt .local/people-fit/expanded/head24.pt --out .local/people-fit/pessoas-aereo.onnx
```

A compilação valida o SHA-256 de `src/main/assets/pessoas-aereo.onnx`. Use [PeopleAndroidBench](tests/PeopleAndroidBench.java) com Robolectric API 34, ONNX Runtime de desktop, os recursos e os pesos do APK. Informe a pasta com todos os pares de uma divisão por `-Dpeople.images=/caminho/da/pasta`. Use `-Dpeople.details=true` para obter a contagem por imagem e `-Dpeople.aerialFirst=true` para avaliar o Aéreo antes do Leve. Em Java 17, [PeoplePreviewTest](tests/PeoplePreviewTest.java) usa `--add-opens=java.base/java.io=ALL-UNNAMED` para simular a memória compartilhada.

## Carros vistos de cima · 0.9.10

Abra **Carros** e confira o botão **Aéreo** na barra superior. Este é o modo inicial para **Ao vivo** e **Abrir vídeo**. No teste ao vivo, selecione **Abrir DJI Pilot 2** após autorizar a captura. A camada de marcações deixa os toques passarem. Faça o primeiro teste em solo, com uma gravação ou a imagem da câmera, e confira se o firmware do controle permite a captura e a sobreposição.

Toque em **Aéreo** para alternar para **Leve** se o processamento estiver lento. O Leve mantém o NanoDet da versão anterior, que também atende Pessoas. Na falha do detector aéreo, o app tenta uma vez o Leve no processo de reserva. O controle da velocidade da IA de água e larvas permanece separado.

O [Mayaku Nano Street](https://huggingface.co/enazif/mayaku-n-det-street/tree/98b3641999644e038ab75c5192f46391d1527652) usa uma entrada centralizada de 800 × 480 pixels. O app transfere uma prévia RGB565 de até 768.000 bytes e mantém localmente o quadro para recortar o veículo. O detector usa até duas threads. Agrupa caixas repetidas, descarta fragmentos estreitos nas bordas e mostra até 96 veículos por quadro. Os números indicam posições na imagem atual. Uma vista do teto pode permitir detectar o veículo mesmo que a placa esteja totalmente oculta. A consulta externa continua desligada.

Na versão 0.9.9, o modo Aéreo realça levemente os contornos durante a preparação dos três canais de cor. A imagem exibida e os recortes de leitura permanecem intactos. A pontuação mínima para carros, vans, picapes e caminhões é de 0,45 no interior da imagem e 0,60 quando a caixa chega a até um pixel da borda. Um veículo parcialmente visível pode demorar mais para aparecer.

Em imagens horizontais, o detector mantém uma inferência por amostra. O processo de análise reutiliza os seis tensores de saída do modelo, evitando uma cópia de 2.709.000 bytes por análise. O app reaproveita a prévia de mesmo tamanho depois de cada resposta. Em 800 × 450, isso evita criar um novo bitmap de 720.000 bytes por quadro. Esses valores descrevem alocações e cópias evitadas. O consumo total de memória no controle ainda precisa ser medido.

O arquivo `src/main/assets/veiculos/aereo.onnx` foi exportado de `mayaku-n-det-street.pth` da revisão acima, com `mayaku==3.1.1`, `model.sidecar["canvas_hw"] = [480, 800]` e exportação ONNX FP32. O build confere o SHA-256 do arquivo antes de empacotá-lo. Os créditos e a licença ficam em `src/main/assets/licencas`.

### Recuperação de veículos em grupos · 0.9.10

O modo Aéreo preserva as marcações da 0.9.9 e reavalia propostas de menor confiança da mesma inferência. Para mostrar uma caixa adicional, exige que três previsões do modelo coincidam na posição do veículo. A proposta principal precisa de pontuação de pelo menos 0,35. As duas de apoio precisam atingir 0,30 e 0,20 e ter sobreposição de pelo menos 70% com a principal, medida pela interseção sobre união. A tela mantém a pontuação original.

Também são necessários três veículos de tamanho semelhante com pontuação de pelo menos 0,70 a uma distância de até oito comprimentos de veículo, um deles a até dois comprimentos. As caixas recuperadas não confirmam outras. A regra evita recortes nas bordas, fragmentos dentro de outras caixas e duplicatas. Em cenas com mais de 192 propostas fracas, o app mantém apenas as detecções da regra anterior. A preparação da imagem usa uma tabela de cerca de 20 KiB para evitar repetir as divisões do filtro de nitidez.

Nas 60 imagens da comparação anterior, 56 veículos que a 0.9.8 marcava deixaram de aparecer na 0.9.9, que por sua vez passou a encontrar outros 49. Entre os 11 acertos extras da 0.9.10, sete correspondem a veículos recuperados e quatro são novos em relação às duas versões. Os 69 falsos positivos permaneceram. A revisão da regra também usou outras 48 imagens, nas quais o primeiro ajuste acrescentou quatro falsos positivos. A regra final acrescentou três acertos e nenhum falso positivo nessas 48 imagens.

Para verificar a versão final, reservamos outras 50 imagens do [Songdo Vision v2](https://doi.org/10.5281/zenodo.21728430) com 2.220 carros ou vans e 157 caminhões. Os IDs são distintos das 154 imagens anteriores. A amostra contém dez quadros por faixa de densidade, de 1 a 19, 20 a 38, 39 a 57, 58 a 76 e 77 a 95 alvos. Os critérios de correspondência e o ambiente de teste são os mesmos descritos na seção da 0.9.9.

| Amostra | Versão | Acertos | Falsos positivos | Veículos perdidos | Precisão | Veículos encontrados |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 60 imagens anteriores | 0.9.9 | 2.342 | 69 | 234 | 97,14% | 90,92% |
| 60 imagens anteriores | 0.9.10 | 2.353 | 69 | 223 | 97,15% | 91,34% |
| 50 imagens reservadas | 0.9.9 | 2.157 | 79 | 220 | 96,47% | 90,74% |
| 50 imagens reservadas | 0.9.10 | 2.162 | 79 | 215 | 96,47% | 90,95% |

Em duas rodadas nas 50 imagens reservadas, alternando a ordem das versões, as medianas de preparação e análise no Mac foram de 84,33 e 84,22 ms na 0.9.9 e de 83,67 e 83,63 ms na 0.9.10. A diferença é inferior a 1 ms. Ainda é necessário medir latência, consumo e aquecimento no controle físico.

<details>
<summary>IDs das 50 imagens reservadas para a 0.9.10</summary>

```text
00097 00313 00336 00381 00474 00637 00722 00773 00895 00929
01069 01257 01304 01501 01546 01637 01676 01787 01835 01898
01964 02022 02099 02132 02171 02218 02247 02410 02446 02692
02925 03152 03266 03359 03482 03535 03587 03649 03669 03779
03938 04115 04492 04679 04725 04792 04895 05048 05334 05377
```

</details>

### Avaliação do modo Aéreo na versão 0.9.9

Após os ajustes, avaliamos as duas versões em 60 imagens reservadas da partição de teste do [Songdo Vision v2](https://doi.org/10.5281/zenodo.21728430), distintas das 30 imagens de desenvolvimento e das 16 da comparação anterior. São 2.409 anotações de carros ou vans e 167 de caminhões. As contagens são por quadro. Cada previsão corresponde a no máximo uma anotação ainda livre, com interseção sobre união de pelo menos 0,50. Ônibus e motos ficam fora da categoria avaliada.

| Versão | Acertos | Falsos positivos | Veículos perdidos | Precisão | Veículos encontrados | Mediana por quadro em duas rodadas |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.9.8 | 2.349 | 87 | 227 | 96,43% | 91,19% | 85,01 e 85,27 ms |
| 0.9.9 | 2.342 | 69 | 234 | 97,14% | 90,92% | 86,80 e 86,86 ms |

O ajuste reduziu as marcações sem correspondência em 20,7% e perdeu sete acertos no saldo final. A medição no Mac M1 Pro inclui a preparação da prévia e a análise com ONNX após quatro aquecimentos. A segunda rodada inverteu a ordem das versões. Captura, comunicação entre processos, OCR e desenho ficaram fora da medição. O [modelo foi treinado com imagens de Songdo](https://huggingface.co/enazif/mayaku-n-det-street#training-data-and-credits), e pode haver locais de voo repetidos. O teste não mede desempenho no DJI RC Pro Enterprise ou precisão em filmagens da IJA.

Para repetir, compile `tests/AerialAndroidBench.java` e `tests/AerialBench.java` junto com o app no ambiente de testes do Robolectric, com SDK 34, gráficos nativos, Java 17, ONNX Runtime 1.20.0 para desktop e os assets do detector. Execute a classe `br.com.ijadrones.larvascan.AerialAndroidBench` com JUnit 4 e `-Daerial.images=/caminho/dos/pares`. Coloque no diretório os JPG e TXT YOLO originais do conjunto de teste. O teste reduz as imagens para 1280 × 720 com o Android. A comparação antiga abaixo usa Java2D, que pode produzir pixels e resultados diferentes.

<details>
<summary>IDs das 60 imagens de avaliação</summary>

```text
00027 00232 00297 00397 00429 00554 00609 00707 00751 01007
01126 01237 01273 01319 01620 01658 01691 01818 01948 01993
02084 02117 02153 02264 02350 02425 02471 02567 02602 02811
02910 03025 03114 03167 03342 03387 03466 03689 03726 03834
03993 04031 04100 04324 04365 04461 04509 04630 04699 04745
04874 04984 05021 05102 05139 05177 05268 05313 05351 05393
```

</details>

### Comparação de bancada da versão 0.9.8

Foram usadas 16 imagens da partição de teste do [Songdo Vision v2](https://doi.org/10.5281/zenodo.21728430), de Robert Fonod, Haechan Cho, Hwasoo Yeo e Nikolas Geroliminis, sob [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Artigo da equipe](https://doi.org/10.1016/j.trc.2025.105205). Os quadros com marcações verticais foram captados por DJI Mavic 3 a 140–150 m. A base Songdo foi usada pelos autores do Mayaku no treinamento. A amostra ajuda a comparar os modos e não estabelece a precisão em voos da IJA.

| Modo | Acertos | Caixas sem correspondência | Veículos perdidos | Mediana da inferência no Mac |
| --- | ---: | ---: | ---: | ---: |
| Leve | 0 | 1 | 678 | 22 ms |
| Aéreo | 599 | 21 | 79 | 85 ms |

Cada caixa conta uma vez com interseção sobre união de pelo menos 0,50. Foram considerados 647 carros ou vans e 31 caminhões. O teste usa uma simulação da captura a 1280 × 720 com redimensionamento bilinear por Java2D. Os tempos medidos após aquecimento no Mac M1 Pro excluem captura, transferência, OCR e desenho. O desempenho no DJI RC Pro Enterprise ainda requer validação.

Para repetir, use Java 17 e ONNX Runtime 1.20.0 para desktop. Compile `tests/AerialBench.java` com `src/main/java` como diretório de fontes. Execute `br.com.ijadrones.larvascan.AerialBench` com o caminho do ONNX, o diretório com os pares JPG/TXT YOLO e a largura da prévia. Use `pessoas.onnx` do APK com 471 e `veiculos/aereo.onnx` com 800. A amostra usa os IDs 00167, 00513, 00842, 01182, 01524, 01859, 02200, 02532, 02871, 03214, 03556, 03894, 04227, 04572, 04912 e 05231.

## Visualização de carros · 0.9.7

- Em **Carros**, os contornos verdes marcam veículos. Os números seguem a posição da esquerda para a direita em cada quadro e podem mudar quando a cena muda. A porcentagem indica a confiança do detector de veículos. Em áreas cheias, o app mostra só o número ou omite a etiqueta para evitar sobreposições.
- Em **Abrir vídeo → Ver detecção**, toque em um carro ou no número para ampliar o recorte daquele quadro. Use **Anterior** e **Próximo** para percorrer os veículos. **Todos** volta à cena completa. O horário mostrado pertence ao quadro em revisão. A ampliação digital preserva a resolução disponível na amostra.
- Para inspecionar uma área sem marcação, pause o vídeo e abra **Ver quadro** se o detector não encontrou carros ou **Ver detecção** se há carros marcados. Toque na área livre para ampliar 3×. Toque novamente ou use **Voltar** para retornar. O zoom manual não cria registros de veículos.
- Em **Ao vivo**, a sobreposição deixa os toques passarem para o aplicativo da câmera. Se o controle permitir a sobreposição, o resultado da leitura aparece junto da miniatura de origem. Em vídeo gravado, a miniatura fica no rodapé. Ela pode mostrar um veículo que já saiu da cena. Uma placa legível permanece por até 5,5 segundos ou até outra placa substituí-la. Uma sugestão de modelo ou uma tentativa sem leitura tem duração de até 3,2 segundos.
- Apenas o texto das leituras úteis fica em **Registros**. O recorte é temporário e permanece em memória. Esta versão histórica dispensava internet. A consulta externa de placas continua desligada. O detector pode perder carros pequenos ou vistos de cima. Confirme a leitura na imagem.

## Cadastro da frota · 0.9.6

O APK interno inclui duas Toyota Hilux e um Renault Master. Abra **Carros → Registros → Frota** para ver o modelo e o final da placa. Para pesquisar, digite a placa completa e toque em **Conferir**. Essa consulta é local e não adiciona linhas ao histórico. **Limpar tudo** em Registros preserva a frota.

**Placa IJA** exige que os sete caracteres coincidam com uma placa cadastrada. Uma imagem com várias placas plausíveis no mesmo recorte é descartada. **Possível frota IJA** indica semelhança visual, sem atribuir um modelo ou uma placa. Veículos diferentes podem ter o mesmo adesivo e equipamentos semelhantes. Uma leitura válida de fora da lista impede a associação visual. As anotações automáticas podem conter erros e precisam de revisão.

A nova versão usa onze vetores visuais. Os oito da traseira mantêm limiar experimental de 0,90. Os três novos usam 0,92 e vêm de recortes da frente e laterais das fotos 1, 8 e 9. Os pesos dos modelos permaneceram iguais aos da versão 0.9.5. Na análise de veículos lado a lado, o app aproveita propostas menores de caminhões se três ou mais estiverem alinhados e tiverem dimensões compatíveis. A regra pode gerar falsos positivos. Usa a saída da própria rede sem nova inferência.

A edição interna de testes usa `.local/empresa-096/frota.bin`. O perfil contém as descrições dos veículos, os finais e os hashes das placas com sal e os vetores para comparação. O CSV completo, as fotos e os arquivos de configuração permanecem fora do APK e do Git. Restrinja o acesso ao perfil e ao CSV. A geração local é feita por `training/fleet_profile.py`, que recebe a pasta de configuração, o perfil anterior, o classificador compacto e o caminho de saída. O build confere o SHA-256 do perfil. A edição padrão exclui os dados privados.

### Verificação em bancada

O teste `tests/FleetBench.java` usa os pesos do APK e nove fotos externas numeradas de 01 a 09. Com o código e o pacote da versão 0.9.5, uma foto teve coincidência de placa, quatro apresentaram semelhança e quatro ficaram sem identificação. Na 0.9.6, uma teve coincidência de placa, sete tiveram semelhança e uma ficou sem detecção. A foto 4 produziu três indicações visuais da frota e uma caixa sem associação para o carro preto. A foto 5 tem um drone em primeiro plano e não gerou caixa de veículo. As fotos orientaram os ajustes e três integram as referências. O teste não estima precisão em novos voos. O cadastro aceitou as três placas e rejeitou 21 variações de um caractere. A suíte local de Android e reprodução passou em 26 testes. O controle físico ainda requer verificação.

## Carros e tela compacta · 0.9.5

Use **Carros → Abrir vídeo** ou **Carros → Ao vivo → Compartilhar tela**. Se o DJI Pilot 2 não abrir pelo seletor, use **Trocar manualmente** e abra a câmera no aplicativo do controle. A análise continua até você voltar ao IJA Drones ou interromper o compartilhamento. No vídeo gravado, toque na imagem para ocultar ou restaurar as barras superiores. No modo compacto há quatro atalhos e o botão **Mais** para Aproximação, Água rasa e Rostos.

- As caixas verdes marcam automóveis e caminhões. O [NanoDet do OpenCV](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_nanodet) usa as classes 2 e 7. A categoria caminhão inclui algumas picapes com baú. Em vídeo vertical, quando o quadro inteiro fica sem detecções, o app tenta também a metade central da imagem. Nesse recorte, aceita propostas grandes de caminhão a partir de 0,25. Há falsos positivos, inclusive em telhados.
- O detector Leve recebe até 125 mil pixels. A etapa de leitura usa um quadro local de até 1.280 pixels no lado maior. Um processo privado recebe apenas um recorte de até 175 mil pixels por vez, com intervalo mínimo de 1,4 s entre envios na mesma sessão. Com vários veículos, os recortes se alternam.
- [Open Image Models](https://github.com/ankandrew/open-image-models) localiza a placa. O [Fast Plate OCR](https://github.com/ankandrew/fast-plate-ocr) sugere sete caracteres no formato brasileiro antigo ou Mercosul. A leitura exige largura de pelo menos 36 pixels, altura de 10 e verificação das pontuações. Uma foto de cima pode não mostrar a placa. **Placa IJA** significa que o texto lido coincidiu com o cadastro local. **Possível IJA** indica semelhança de aparência na ausência de uma leitura válida. Uma placa diferente bloqueia a associação visual.
- **Toyota Hilux** vem do cadastro informado pela equipe. Para outros veículos, [ResNet50 Cars](https://huggingface.co/zededa/resnet50-cars) sugere uma das 196 categorias do Stanford Cars quando a pontuação é suficiente. O catálogo não cobre toda a frota brasileira. Modelos fora dele podem ser confundidos com outros.
- **Carros → Registros** guarda até 60 sugestões de texto na área privada do app, com origem e horário. O app evita repetir a mesma placa por um minuto. Sem placa, agrupa sugestões iguais nesse intervalo. Isso não fornece contagem de veículos únicos. Toque em uma linha para corrigir ou apagar, ou em **Limpar tudo**. Os registros comuns guardam apenas texto. A busca por placa da 0.9.27 tem envio opcional separado.

A edição interna 0.9.5 com OS usa `.local/empresa-095/frota.bin`, que contém o resumo criptográfico da placa com sal e oito vetores visuais de quatro fotos. As fotos e os dois MOV da Hilux ficam fora do APK. A compilação padrão exclui o perfil da frota e os vídeos internos. Para reproduzir a quantização, use ONNX Runtime 1.32.0 no ambiente de compilação. O Android continua com ONNX Runtime 1.20.0.

### Verificação de bancada da versão 0.9.5

`tests/VehicleBench.java` lê os modelos do APK assinado e usa quadros externos. No Mac, a placa coincidiu nas quatro fotos de cadastro e em um quadro do segundo vídeo. Em dez amostras dos dois vídeos (0, 2, 5, 10 e 12 segundos de cada), outras quatro produziram apenas semelhança visual. Nem todas as amostras mostram o carro. Os vídeos orientaram o ajuste do recorte vertical. São verificações de integração, sem estimativa de precisão para um voo novo. As dez fotos públicas do catálogo não acionaram o aviso da empresa. A simulação de interface cobriu 540 × 320, 640 × 360 e 960 × 540 dp, além da suíte de 800 × 480 dp. Falta testar no aparelho físico.

## Controles da versão 0.9.5

- **Rápido** vem ligado. Na análise de água e larvas, o OpenCV usa uma única rede por quadro e até duas threads. Na aba **Larvas**, o modo Rápido usa o quadro inteiro, uma verificação de contraste com o fundo e, em vídeos horizontais compatíveis, até três recortes da diferença entre imagens alinhadas. Toque em **Rápido** para alternar para **Detalhado**, que mantém o fluxo anterior de análise com QuickJS. A escolha também vale para **Testar IA** e para o compartilhamento de tela. Uma mudança de modo pode alterar as caixas, principalmente para objetos pequenos.
- **1× → Auto · acompanhar a IA** adapta apenas a reprodução dos vídeos locais, de 0,125× até 1×. O app estima o tempo da captura até a resposta da IA, exclui o primeiro resultado e tenta manter o avanço em torno de 0,2 s por análise. A barra inferior mostra o multiplicador efetivo e o tempo do motor em ms. Os modos fixos permanecem disponíveis. Nem todos os quadros passam pela IA.

- **1× → Quadros da IA · sincronizar caixas** exibe cada resultado sobre a própria imagem analisada, na resolução de amostragem. O relógio da gravação continua e o ritmo se adapta ao processamento. O vídeo pode parecer menos fluido e pular quadros. O modo só se aplica a vídeos gravados. Para observar movimento, deixe o vídeo passar pela marca de 8 s. Um salto direto reinicia a comparação entre quadros.
- **Testar IA** executa o motor local sobre dois quadros sem caixas da OS 5237, aos 2 e 8 s. Os dois arquivos são extraídos do próprio MP4 durante a compilação. O teste não usa o decodificador de vídeo.
- **1×** permite escolher entre 0,25×, 0,5×, 1×, 1,5× e 2×. A velocidade variável usa MediaExtractor e MediaCodec.
- A reprodução exibe as caixas diretamente sobre quadros recentes. Para uma detecção atrasada, mostra uma janela sobre o vídeo com a imagem que produziu a marcação. **Ver detecção** guarda o último quadro com caixas. Na aba Larvas, uma marcação só de água ou recipiente preserva a última possível larva para revisão. O fim do vídeo aceita o resultado que ainda estiver em processamento.
- **Larvas** mostra o aviso de possível larva. **Som ligado** permite silenciar o bip. Há um intervalo mínimo de oito segundos e duas análises sem o alvo para rearmar o aviso. O volume é o de mídia do monitor. O teste de IA isolado não aciona o bip.

## Ajuste offline da versão 0.9.4

Edição para teste interno. O treinamento local alterou os pesos da saída de presença de objeto do YOLOX e da saída da classe pessoa do NanoDet. A resolução, os operadores, a quantidade de inferências e os limiares foram preservados. Os modelos de água e rostos, o sistema web e o banco permaneceram inalterados. A revisão online via OpenAI continua no servidor.

O ajuste de larvas usou 26 recortes de cinco OS, incluindo 50 marcações e 11 controles negativos. Para pessoas, foram usados três quadros positivos com nove marcações, mais 15 recortes dos mesmos quadros e 22 controles negativos. Os recortes repetem objetos em escalas diferentes. Os exemplos de treino, validação e teste foram separados por OS para cada detector nesta rodada. O histórico dos modelos de origem pode incluir algumas dessas OS. Há anotações parciais e alvos repetidos.

Resultados de `tests/ModelBenchmark.java` com os dois APKs assinados, no Mac, usando as mesmas imagens e alternando a ordem. O pareamento usa cada anotação uma vez, com IoU mínimo de 0,20 para larvas e 0,40 para pessoas. As medianas abrangem o processamento de quadros isolados de todas as partições após quatro aquecimentos por modelo. Não incluem decodificação, captura, transferência entre processos ou desenho das caixas.

| Medida | 0.9.3 | 0.9.4 |
|---|---:|---:|
| Larvas localizadas na validação | 5/15 | 7/15 |
| Larvas localizadas no teste reservado | 10/16 | 9/16 |
| Imagens negativas de larvas com caixa no teste | 2/5 | 2/5 |
| Pessoas localizadas na validação | 0/2 | 0/2 |
| Pessoas localizadas no teste reservado | 4/13 | 4/13 |
| Imagens negativas de pessoas com caixa no teste | 1/10 | 1/10 |
| Mediana de larvas em 45 imagens | 59,50 ms | 59,29 ms |
| Mediana de pessoas em 53 imagens | 21,80 ms | 21,77 ms |

Os resultados no teste reservado não demonstram melhora. A prévia em Python estimou 9/16 nas duas versões para larvas. O teste Java acima tem precedência porque executa o pós-processamento do aplicativo com o OpenCV de desktop. O desempenho e o comportamento do aparelho físico ainda precisam de validação.

Em `FastEngineTest`, usando os três vídeos incluídos e quatro amostras por segundo, a versão 0.9.4 gerou ao menos uma proposta de larva em 27/28 quadros ampliados da OS 5237, 6/28 da 6604 e 8/28 da 6920. A presença de uma caixa por si só não indica um acerto. A revisão visual é necessária.

### Reprodução do ajuste

A compilação normal usa apenas `training/heads-094.json` e os modelos originais. `training/weights.py` verifica o SHA-256 da entrada e da saída e aplica as linhas de pesos no momento da compilação. Novos dados exigem uma nova rodada de validação. A mídia, as anotações, os modelos de trabalho e a chave ficam fora do Git.

Para repetir o treinamento em ambiente local, use Python com NumPy, OpenCV, ONNX e ONNX Runtime. A pasta de trabalho desta edição é `.local/revisao-094`. Para cada detector ela contém o modelo original e um manifesto JSON privado descrito em `training/fit_heads.py`. Use os comandos abaixo a partir da pasta do aplicativo.

```sh
D=.local/revisao-094
for modelo in larvas pessoas
do
  python3 -B training/fit_heads.py "$modelo" "$D/$modelo.onnx" "$D/$modelo.json" "$D/$modelo-heads"
done
python3 -B training/prepare_benchmark.py "$D"
```

A seleção entre nove ajustes por modelo usou as marcações de validação e os controles negativos. Para reproduzir os pesos selecionados em uma cópia de trabalho, `python3 -B training/weights.py "$D"` regenera o JSON de pesos. Confira os hashes antes de gerar outro APK. Compile `tests/ModelBenchmark.java` junto de `PlaybackBench` com as dependências Java de bancada e forneça os caminhos dos APKs 0.9.3, 0.9.4 e da pasta `$D/paired`, nessa ordem.

## Teste de bancada da versão 0.9.3

O APK inclui os mesmos pesos YOLOX da versão 0.9.2. A mudança se concentra no processamento do modo Rápido. O código de revisão online do IJA em `app/modules/larvascan/openai_vision.py` exige uma chamada à API da OpenAI e permanece no servidor. Essa versão histórica dispensava internet. O APK continua sem chave da OpenAI.

O detector compara o contraste dentro da caixa com a vizinhança e rejeita possíveis reflexos. Com o limiar atual de 0,27, propostas entre 0,24 e 0,27 passam por verificações adicionais. Quando há registro confiável entre os quadros, a análise também exige evidência de movimento para essas propostas. As novas regiões sugeridas pelo movimento exigem uma segunda evidência do detector e a presença de um contorno na imagem atual. Os recortes ocupam parte da margem vazia do tensor de 640 × 640. O processo usa uma única execução da rede. Uma troca de vídeo, etapa ou posição invalida o histórico.

Resultados do Java com o OpenCV de desktop e os pesos do APK. Cada anotação só pode ser contada uma vez, com interseção sobre união (IoU) de pelo menos 0,20. Os dados incluem exemplos usados durante o desenvolvimento.

| Comparação | 0.9.2 | 0.9.3 |
|---|---:|---:|
| Alvos encontrados em 27 recortes com 81 anotações | 42 | 47 |
| Caixas totais nos 27 recortes | 83 | 100 |
| Recortes com alerta entre 18 revisados sem indícios | 6 | 2 |
| Controles com alerta em 18 simulações de deslocamento da câmera | 3 | 1 |
| Alvos encontrados em 8 referências com 250 ms de intervalo | 5 | 7 |

Os recortes positivos têm anotações incompletas. O aumento de 83 para 100 propostas pode incluir falsos positivos. A amostra de movimento tem seis posições do mesmo alvo na OS 5237, uma na 6604 e outra na 6920. Em pares com 2, 3, 5, 6 e 9 quadros de intervalo a 24 fps, foram localizados respectivamente 5, 6, 6, 7 e 6 dos 8 alvos. Esses números não medem a precisão em novos voos nem a qualidade do visor físico. O benefício para alvos imóveis, com pouco contraste ou distantes é limitado.

Nos três MP4 em reprodução contínua a 1× no Mac, o modo Rápido analisou 281 amostras após o carregamento em 36 s de vídeo, com tempo mediano de 106 ms. A versão anterior chegou a 284 amostras e 89 ms. O cálculo não inclui o custo do transporte entre processos do Android. As caixas apareceram em 49/55 amostras do trecho ampliado da OS 5237, 8/55 da 6604 e 15/54 da 6920. Isso mede a presença de propostas, sem confirmar cada marcação. O controle físico não estava conectado.

Para reproduzir a comparação com dados privados, `tests/LarvaEvidenceTest.java` usa as mesmas dependências de `PlaybackBench`. Passe o caminho do APK e uma pasta de avaliação externa. A pasta contém imagens PNG de amostragem e um `suite.tsv` sem cabeçalho. As colunas são grupo, OS, nome-base da imagem, intervalo em milissegundos e uma lista de caixas esquerda, topo, direita e base, normalizadas e separadas por espaços. Para intervalos positivos o teste lê também `<nome-base>-pre.png`. As imagens e anotações da suíte são carregadas somente pelo teste de bancada. O aplicativo não recebe coordenadas de referência ou marcações prévias.

## Teste de bancada da versão 0.9.2

No Mac, em seis imagens da OS 5237 entre 7,708 e 8,125 s, o tempo mediano de processamento das cinco seguintes à primeira foi de 1.090 ms na 0.9.1, 531 ms no modo Detalhado da 0.9.2 e 106 ms no Rápido. Em cada caso, pelo menos uma caixa coincidiu com a anotação em 5 de 6 quadros, usando interseção sobre união de pelo menos 0,20. O teste inclui quadros do mesmo alvo. Não mede a precisão em novos voos ou o desempenho do CrystalSky.

O teste de quatro amostras por segundo com os arquivos do APK assinado encontrou os seguintes resultados no modo Rápido. A contagem de quadros com marcações não verifica se são verdadeiras ou se estão no alvo.

| OS | Água nos primeiros 5 s | Possível larva nos 7 s finais | Caixas de larvas aos 8 s |
|---|---|---|---|
| 5237 | 20/20 | 21/28 | 2 |
| 6604 | 18/20 | 10/28 | 0 |
| 6920 | 3/20 | 1/28 | 0 |

### Atraso das caixas durante a reprodução

Em bancada no Mac, `tests/PlaybackBench.java` decodificou 288 quadros de cada clipe do APK 0.9.2 com o FFmpeg e executou o modo Rápido da aba Larvas em outra thread. Passe o APK e o caminho do FFmpeg como em `FastEngineTest`. A reprodução segue o relógio, com uma análise por vez, intervalos de pelo menos 100 ms e seleção na chegada de cada quadro. Não emula o tempo de desenho, transporte entre processos ou decodificação no CrystalSky. As 284 respostas fora do aquecimento tiveram mediana de 89 ms. A IA produziu caixas em 44/55, 31/56 e 0/56 amostras ampliadas, respectivamente nas OS 5237, 6604 e 6920.

Adicione o argumento `motion` para repetir os segundos 7 a 8,5 da OS 5237. Ao cruzar a hora da resposta mais recente com o intervalo visível de cada quadro anotado (185, 187, 189, 191, 193 e 195), houve sobreposição de pelo menos 0,20 de IoU em algum momento de 1/6 quadros a 1×, 4/6 a 0,5× e 5/6 a 0,25×. No primeiro teste do clipe inteiro, a 1×, foram 0/6. O instante da amostragem influencia o resultado. As seis referências são do mesmo movimento. A comparação de quadros isolados acima não mede a sincronização durante a reprodução.

`tests/PlaybackTimingTest.java` roda junto com `ScreenTest` e usa o APK de OS. Simula uma textura a 24 fps e sete tempos de resposta de 100 a 3.500 ms. A velocidade Auto depende da latência média e não da velocidade do objeto. Com 900 ms de espera constante, chegou a 0,25×. Com 3.500 ms, mesmo o mínimo de 0,125× produziu mais de 400 ms de avanço do vídeo por resposta.

## Resultados anteriores da versão 0.9.1

Na versão 0.9.1, a etapa Larvas usa a opção de detalhe do sistema a cada quadro amostrado durante a reprodução e a captura. Isso permite marcar possíveis larvas sem esperar pela confirmação por movimento entre quadros. Pode haver mais falsos positivos. Ao rodar o adaptador do APK em bancada no Mac, a OS 5237 teve marcações de possíveis larvas nas seis amostras a 7, 7,5, 8, 8,5, 9 e 10,5 s. As amostras foram decodificadas pelo FFmpeg, reduzidas para 471 × 265 e enviadas ao mesmo Java e JavaScript do APK. A biblioteca OpenCV do teste Java no Mac foi a 4.9.0 e a do Android é a 4.10.0. Isso não valida a captura, o desempenho, o áudio ou a reprodução no hardware do CrystalSky.

## Resultados anteriores da versão 0.8

Os trechos de 12 s foram extraídos das cópias de reprodução em `instance/larvascan/rodadas`. O corte aos 5 s usa apenas a região próxima da anotação. As referências de tempo vêm das revisões de 3 de dezembro de 2026. Nenhuma caixa foi gravada nos vídeos. Os trechos são MP4 H.264 Baseline a 640 × 360 e 24 fps, sem áudio.

O teste de bancada decodificou os três MP4 do APK e executou os modelos nele contidos no Mac, com quatro amostras por segundo. Usou Água nos primeiros 5 s e Larvas nos últimos 7 s. Cada contagem indica quantos quadros tiveram ao menos uma marcação da categoria. As caixas podem ter caído fora do objeto anotado.

| OS | Cena | Água | Possível recipiente | Possível larva | Alerta de larva aos 8 s |
|---|---|---|---|---|---|
| 5237 | Reservatório azul | 20/20 | 1/20 | 22/28 | Sim |
| 6604 | Caixa-d’água | 18/20 | 0/20 | 10/28 | Não |
| 6920 | Canaleta | 4/20 | 0/20 | 0/28 | Não |

O teste com 144 quadros locais de áreas e 27 recortes de larvas inclui imagens de desenvolvimento. O modo Água encontrou sobreposição de pelo menos 0,25 com 86 de 145 anotações de água. Para possíveis acúmulos, a mudança do limiar de 0,29 para 0,12 aumentou as coincidências de 1 para 8 entre 25 anotações e as propostas totais de 1 para 43. Há muitas marcações a revisar. A categoria inclui estruturas e recipientes cuja presença de água é incerta. Os resultados não medem precisão em novos voos.

## Se algo falhar

| Aviso | O que verificar |
|---|---|
| V01 | Leitura do vídeo ou permissão do arquivo selecionado. |
| V02 a V05 | Abertura, faixa de vídeo, formato ou superfície de exibição. |
| V11 | Falha do decodificador de velocidade variável. Reabra em 1×. |
| I04 a I10 | Imagem, tempo de resposta, processo, conexão ou motor local. |
| V06 a V10 | Reprodução, pausa, busca ou relógio sem avanço. |
| I01 | Falha ao obter a imagem para análise. |
| I02 | Veja a mensagem do motor. A espera é de 30 s no primeiro motor e 20 s no de reserva. |
| I03 | O Android sinalizou pressão de memória. |
| T01 ou T02 | O serviço de captura não iniciou ou o sistema recusou o compartilhamento. |
| T03 ou T04 | A tela não entregou imagem no prazo ou falhou a leitura. |

Se o vídeo falhar, abra o mesmo arquivo no player do CrystalSky e anote o código exibido no IJA Drones. Um MP4 H.264 em 720p ajuda a testar a compatibilidade de formato. O suporte a MOV, vídeos H.265 e arquivos 4K depende dos codecs e recursos disponíveis no monitor. Se o app for interrompido, na próxima abertura poderá indicar a última etapa registrada. Esse indicador local não contém o nome do arquivo nem imagens e não estabelece a causa do encerramento.

O player usa MediaPlayer e TextureView. O processo privado de análise só é iniciado ao ativar a IA. Processa uma imagem por vez, com prévias de até 836.608 pixels em Pessoas → Aéreo, 384 mil em Carros → Aéreo e 125 mil nos demais modos. Se a IA está ocupada, a próxima análise usa a imagem mais recente. O intervalo mínimo entre inícios é de 100 ms no Rápido e 700 ms no Detalhado. A interface mostra em miniatura a imagem que produziu a caixa quando o vídeo já avançou 400 ms no Rápido ou 900 ms no Detalhado. Desconexões, falta de resposta e avisos de pouca memória desativam a análise. O Android ainda pode encerrar o aplicativo.

## Captura ao vivo

Em solo, toque em **Ao vivo → Compartilhar tela** e autorize o Android. O IJA Drones permanece aberto até receber a primeira imagem. Ao aparecer **Captura pronta**, escolha **Abrir DJI Pilot 2**, **Abrir DJI GO 4** ou **Trocar manualmente**. A autorização por si só não minimiza o app. Há 30 s para abrir a câmera. A imagem inicial do IJA Drones é descartada.

A análise começa quando o IJA Drones passa para segundo plano após a escolha. O app não impõe limite de duração. A captura também para quando a tela apaga, o Android revoga a projeção ou o app é fechado. Em caso de pouca memória, mudança de orientação ou falha de captura, a análise pode ser interrompida. Caso a notificação ofereça a ação **Usar Larvas** ou **Usar Água**, é possível trocar a etapa nela. Volte ao IJA Drones ou toque no corpo da notificação para parar. A captura pode incluir toda a tela e notificações. O IJA Drones não detecta se você trocou o Pilot 2 por outro aplicativo. Encerre o compartilhamento antes de abrir dados particulares. A tela inteira pode aparecer no Agro quando o piloto autoriza a transmissão. O app não grava o vídeo. Com Relatos ativo, o app guarda e envia recortes de possíveis correspondências. A captura, a sobreposição e as notificações dependem do firmware e ainda exigem teste no CrystalSky. Não use o protótipo para pilotagem.

## Compilação e testes

Use Python 3.11+, JDK 17 e SDK Android com plataforma 35 e Build Tools 35.0.0. Defina `ANDROID_SDK_ROOT`, coloque o JDK no PATH e execute `python3 build.py` nesta pasta. A compilação baixa as dependências com SHA-256 fixo e lê os modelos do repositório. A pasta `.local` contém a chave de teste usada para assinar atualizações. Preserve-a em segurança e não a publique. O diretório do projeto está excluído da imagem Docker do servidor.

O build da versão 0.9 requer também os pacotes Python `onnx`, `onnxruntime` e `numpy` para conferir a exportação alternativa do modelo de larvas. Para os dois quadros da versão de bancada, use o FFmpeg do PATH ou defina `LS_FFMPEG`. A compilação padrão não inclui mídia. Para a edição de bancada, use `LS_OS_CLIPS=1 python3 build.py`. A compilação exige os três arquivos locais em `.local/os-bancada`, compara seus hashes com a lista permitida e inclui os MP4 sem compressão adicional, permitindo abrir o descritor diretamente. As mídias e a chave permanecem fora do Git.

Os testes de `tests/ScreenTest.java` usam Robolectric 4.12.2, SDK 22 e player simulado. Use `-DwithOS=true` para exigir a presença dos três clipes. A suíte cobre 300 trocas de aba sem vídeo, seleção de OS e arquivo local, controle do relógio, troca entre Água e Larvas, filtros, interrupção da IA, tempo esgotado, memória crítica e a confirmação de captura. Não exercita os codecs, a captura real de tela ou a GPU do monitor.

`tests/FastEngineTest.java` lê os arquivos de verificação, os modelos e as três OS do APK assinado. Use Java 17, OpenCV de desktop com o carregador `nu.pattern.OpenCV`, QuickJS JVM e ONNX Runtime no classpath. Execute com `-ea` e passe o APK com OS e o FFmpeg como argumentos. O teste confere o carregamento de uma rede por vez e conta as propostas por clipe.

`tests/ClipTest.java` usa Java 17, ONNX Runtime Java 1.20.0 e FFmpeg. Passe como argumentos o APK com OS e o caminho do executável FFmpeg. `tests/DetectorTest.java` recebe o APK e caminhos de quadros externos. Ative as asserções com `-ea`.

## Referências

- [Compartilhamento de tela com MediaProjection](https://developer.android.com/media/grow/media-projection).
- [Android MediaPlayer](https://developer.android.com/reference/android/media/MediaPlayer), [TextureView](https://developer.android.com/reference/android/view/TextureView) e [serviços vinculados](https://developer.android.com/develop/background-work/services/bound-services).
- [OpenCV NanoDet](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_nanodet) para pessoas e [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) para rostos.
- [ONNX Runtime para Android](https://central.sonatype.com/artifact/com.microsoft.onnxruntime/onnxruntime-android/1.20.0). Licenças em `src/main/assets/licencas`.
