# Movimentações de drones e controles

## Como registrar uma substituição

1. Em **Equipamentos → Drones**, localize o drone reserva pela identificação, modelo ou série. Abra **Ações → Movimentar**.
2. Escolha **Temporária** e o motivo **Substituição**. Se a equipe vai usar o drone em campo, selecione a PLOA de destino. A busca aceita o código ou o nome de um integrante ou supervisor vinculado.
3. Informe quem recebeu o equipamento, a hora da saída e a previsão de retorno, em horário de São Paulo. Nas observações, registre qual drone foi substituído e por quê.
4. Marque apenas os controles entregues. Confira os números de série e salve. Um controle deixado no estoque mantém a localização anterior.
5. Na volta, abra **Ações → Devolver**, confira os itens e informe a hora do recebimento. Cada item retorna à sua origem. Para guardar o conjunto na Base, marque **Receber todos na Base**. A observação de devolução fica em um registro separado.

Os filtros **Devoluções pendentes** e **Devoluções vencidas** aparecem nas listas de drones e controles. Uma saída continua aberta até a confirmação do recebimento, mesmo com a previsão vencida. A transferência **Definitiva** registra uma mudança sem compromisso de devolução.

## Qual destino escolher

| Destino | Efeito no drone |
| --- | --- |
| Equipe | A PLOA passa a ter o vínculo operacional usado nas OS e nos checklists dos pilotos. O responsável identifica quem recebeu o equipamento. |
| Com responsável, sem equipe | Registra a guarda individual por um piloto ou supervisor. O drone fica sem equipe operacional. |
| Base | Registra o recebimento no estoque da prefeitura. O drone fica sem equipe operacional e o responsável é opcional. |

Um cadastro antigo sem equipe continua com localização a confirmar. Use **Movimentar** para informar o destino real. A migração não reconstrói retiradas passadas.

Em **Controles remotos**, a equipe operacional continua sendo a do drone vinculado. A localização física pode ser registrada separadamente. Controles que saíram junto com o drone devem ser recebidos na devolução do conjunto. Para consultar alterações cadastrais, use **Histórico de alterações**. Para saídas e retornos, use **Histórico de movimentações**.

## Conferência técnica

- A revisão Alembic `0211e36edba4` sucede `f7a8b9c0d1e2` e cria `equipamento_movimentacoes`. A tabela deve existir antes de ativar as telas. O downgrade impede a remoção da tabela com histórico gravado.
- A Central de TI usa `prefeitura.equipamentos.consultar` para o histórico e `prefeitura.equipamentos.editar` para movimentar e devolver. O equipamento, a equipe e o responsável devem pertencer ao mesmo município, inclusive em operações de um administrador global.
- A saída e a devolução são eventos vinculados. O último evento por equipamento determina a posição. O vínculo operacional, os controles selecionados e seus históricos são gravados na mesma transação.
- Drones com histórico podem ser inativados. Antes de excluir uma equipe, transfira os drones ainda vinculados. Se a equipe de origem foi desativada, use a opção de retorno à Base após o recebimento físico.
- Em homologação, confira uma retirada simultânea em duas sessões, a disponibilidade do drone para a equipe de destino e a preservação dos dados de uma OS anterior. Repita o retorno com o perfil de Manutenção e Estoque.
