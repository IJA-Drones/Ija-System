"""Campos do checklist da frota operacional."""

CAMPOS_URGENTES_VEICULO = frozenset({"pneus", "estepe", "luz_painel", "oleo_motor", "agua_radiador"})
ROTULO_ARREFECIMENTO = "Nível do líquido de arrefecimento (com o motor frio)"
OPCOES_POR_CAMPO_VEICULO = {"agua_radiador": ("Nível normal", "Nível baixo")}
