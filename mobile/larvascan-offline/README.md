# LarvaScan para controles DJI · 0.9.6

APK de bancada para Android 5.0 ou posterior, ARM de 32 ou 64 bits. A versão com o sufixo **-OS** contém filmagens reais de serviço e é para uso interno. A detecção, o reconhecimento de placas e a comparação de veículos rodam localmente. O app não pede acesso à internet, câmera, localização ou microfone, não sincroniza com o servidor e não envia comandos ao drone.

## Teste no monitor

1. Copie o APK para o microSD ou pendrive. No gerenciador de arquivos do controle, abra o arquivo e instale como atualização. A assinatura é a mesma da versão 0.3.
2. Toque em **Vídeos de OS** e escolha a **OS 5237**. Para filmagens próprias, use **Abrir vídeo**. O modo gravado funciona sem compartilhamento de tela e sem drone.
3. Confira se a imagem e o tempo avançam. O player espera a primeira resposta da IA antes de iniciar. Se o primeiro motor falhar, o app tenta uma vez o motor de reserva. Se ambos falharem, confira o aviso e toque em **Tentar IA**. A aba inicial é **Água**.
4. Na primeira passagem, o azul indica água visível e o amarelo indica possíveis recipientes ou estruturas que acumulam água. Toque em **Água + recipientes** para mostrar cada categoria separadamente. O modelo não classifica o tipo de recipiente ou de corpo d’água.
5. Ao aproximar a câmera, selecione **Larvas**. A troca preserva a posição do vídeo e a pausa. Nos três trechos internos, a ampliação digital começa aos 5 s. **Ir a 8 s** pausa perto do momento anotado pela equipe. Use **Continuar** ou **Repetir** para conferir o movimento.
6. Para passar para outra OS ou arquivo local, toque em **Outro vídeo**. O novo arquivo também aguarda a IA.

**Pessoas** e **Rostos** contam detecções por quadro, sem reconhecer identidades. **Água**, **Aproximação**, **Água rasa** e **Larvas** usam como base os modelos apontados por `app/resources/larvascan/models/current.json` na compilação. A versão 0.9.4 aplica os ajustes locais de larvas e pessoas apenas no APK. Na versão 0.9, o motor IJA executa a lógica local de análise de quadros de `detector-worker.js` com um adaptador de imagem OpenCV e QuickJS. A imagem, o ritmo de amostragem e os quadros de referência diferem do navegador. O motor de reserva é o ONNX Runtime com um modelo por vez. As revisões assistidas online ficam fora do APK. As marcações exigem revisão visual e não confirmam foco ou espécie.

## Cadastro da frota · 0.9.6

O APK interno inclui duas Toyota Hilux e um Renault Master. Abra **Carros → Registros → Frota** para ver o modelo e o final da placa. Para pesquisar, digite a placa completa e toque em **Conferir**. Essa consulta é local e não adiciona linhas ao histórico. **Limpar tudo** em Registros preserva a frota.

**Placa IJA** exige que os sete caracteres coincidam com uma placa cadastrada. Uma imagem com várias placas plausíveis no mesmo recorte é descartada. **Possível frota IJA** indica semelhança visual, sem atribuir um modelo ou uma placa. Veículos diferentes podem ter o mesmo adesivo e equipamentos semelhantes. Uma leitura válida de fora da lista impede a associação visual. As anotações automáticas podem conter erros e precisam de revisão.

A nova versão usa onze vetores visuais. Os oito da traseira mantêm limiar experimental de 0,90. Os três novos usam 0,92 e vêm de recortes da frente e laterais das fotos 1, 8 e 9. Os pesos dos modelos permaneceram iguais aos da versão 0.9.5. Na análise de veículos lado a lado, o app aproveita propostas menores de caminhões se três ou mais estiverem alinhados e tiverem dimensões compatíveis. A regra pode gerar falsos positivos. Usa a saída da própria rede sem nova inferência.

A edição interna de testes usa `.local/empresa-096/frota.bin`. O perfil contém as descrições dos veículos, os finais e os hashes das placas com sal e os vetores para comparação. O CSV completo, as fotos e os arquivos de configuração permanecem fora do APK e do Git. Restrinja o acesso ao perfil e ao CSV. A geração local é feita por `training/fleet_profile.py`, que recebe a pasta de configuração, o perfil anterior, o classificador compacto e o caminho de saída. O build confere o SHA-256 do perfil. A edição padrão exclui os dados privados.

### Verificação em bancada

O teste `tests/FleetBench.java` usa os pesos do APK e nove fotos externas numeradas de 01 a 09. Com o código e o pacote da versão 0.9.5, uma foto teve coincidência de placa, quatro apresentaram semelhança e quatro ficaram sem identificação. Na 0.9.6, uma teve coincidência de placa, sete tiveram semelhança e uma ficou sem detecção. A foto 4 produziu três indicações visuais da frota e uma caixa sem associação para o carro preto. A foto 5 tem um drone em primeiro plano e não gerou caixa de veículo. As fotos orientaram os ajustes e três integram as referências. O teste não estima precisão em novos voos. O cadastro aceitou as três placas e rejeitou 21 variações de um caractere. A suíte local de Android e reprodução passou em 26 testes. O controle físico ainda requer verificação.

## Carros e tela compacta · 0.9.5

Use **Carros → Abrir vídeo** ou **Carros → Ao vivo → Compartilhar tela**. Se o DJI Pilot não abrir pelo seletor, use **Trocar manualmente** e abra a câmera no aplicativo do controle. O teste ao vivo termina em 60 s. No vídeo gravado, toque na imagem para ocultar ou restaurar as barras superiores. No modo compacto há quatro atalhos e o botão **Mais** para Aproximação, Água rasa e Rostos.

- As caixas verdes marcam automóveis e caminhões. O [NanoDet do OpenCV](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_nanodet) usa as classes 2 e 7. A categoria caminhão inclui algumas picapes com baú. Em vídeo vertical, quando o quadro inteiro fica sem detecções, o app tenta também a metade central da imagem. Nesse recorte, aceita propostas grandes de caminhão a partir de 0,25. Há falsos positivos, inclusive em telhados.
- O detector recebe até 125 mil pixels. A etapa de leitura usa um quadro local de até 1.280 pixels no lado maior. Um processo privado recebe apenas um recorte de até 175 mil pixels por vez, com intervalo mínimo de 1,4 s entre envios. Com vários veículos, os recortes se alternam. O texto **Última** corresponde à leitura anterior e pode pertencer a um carro que saiu da cena.
- [Open Image Models](https://github.com/ankandrew/open-image-models) localiza a placa. O [Fast Plate OCR](https://github.com/ankandrew/fast-plate-ocr) sugere sete caracteres no formato brasileiro antigo ou Mercosul. A leitura exige largura de pelo menos 36 pixels, altura de 10 e verificação das pontuações. Uma foto de cima pode não mostrar a placa. **Placa IJA** significa que o texto lido coincidiu com o cadastro local. **Possível IJA** indica semelhança de aparência na ausência de uma leitura válida. Uma placa diferente bloqueia a associação visual.
- **Toyota Hilux** vem do cadastro informado pela equipe. Para outros veículos, [ResNet50 Cars](https://huggingface.co/zededa/resnet50-cars) sugere uma das 196 categorias do Stanford Cars quando a pontuação é suficiente. O catálogo não cobre toda a frota brasileira. Modelos fora dele podem ser confundidos com outros.
- **Carros → Registros** guarda até 60 sugestões de texto na área privada do app, com origem e horário. O app evita repetir a mesma placa por um minuto. Sem placa, agrupa sugestões iguais nesse intervalo. Isso não fornece contagem de veículos únicos. Toque em uma linha para corrigir ou apagar, ou em **Limpar tudo**. A captura e as imagens dos veículos não são gravadas pelo app.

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

O APK inclui os mesmos pesos YOLOX da versão 0.9.2. A mudança se concentra no processamento do modo Rápido. O código de revisão online do IJA em `app/modules/larvascan/openai_vision.py` exige uma chamada à API da OpenAI e permanece no servidor. O APK continua sem permissão de internet e sem chave da OpenAI.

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

Se o vídeo falhar, abra o mesmo arquivo no player do CrystalSky e anote o código exibido no LarvaScan. Um MP4 H.264 em 720p ajuda a testar a compatibilidade de formato. O suporte a MOV, vídeos H.265 e arquivos 4K depende dos codecs e recursos disponíveis no monitor. Se o app for interrompido, na próxima abertura poderá indicar a última etapa registrada. Esse indicador local não contém o nome do arquivo nem imagens e não estabelece a causa do encerramento.

O player usa MediaPlayer e TextureView. O processo privado de análise só é iniciado ao ativar a IA. Processa uma imagem por vez e limita a amostra a 125 mil pixels. Se a IA está ocupada, a próxima análise usa a imagem mais recente. O intervalo mínimo entre inícios é de 100 ms no Rápido e 700 ms no Detalhado. A interface mostra em miniatura a imagem que produziu a caixa quando o vídeo já avançou 400 ms no Rápido ou 900 ms no Detalhado. Desconexões, falta de resposta e avisos de pouca memória desativam a análise. O Android ainda pode encerrar o aplicativo.

## Captura ao vivo

Em solo, toque em **Ao vivo → Compartilhar tela** e autorize o Android. O LarvaScan permanece aberto até receber a primeira imagem. Ao aparecer **Captura pronta**, escolha **Abrir DJI Pilot**, **Abrir DJI GO 4** ou **Trocar manualmente**. A autorização por si só não minimiza o app. Há 30 s para abrir a câmera. A imagem inicial do LarvaScan é descartada.

A análise começa quando o LarvaScan passa para segundo plano após a escolha. Ela dura até 60 s. Caso a notificação ofereça a ação **Usar Larvas** ou **Usar Água**, é possível trocar a etapa nela. Volte ao LarvaScan ou toque no corpo da notificação para parar. A captura pode incluir toda a tela e notificações. Evite abrir dados particulares. As imagens não são gravadas pelo LarvaScan. A captura, a sobreposição e as notificações dependem do firmware e ainda exigem teste no CrystalSky. Não use o protótipo para pilotagem.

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
