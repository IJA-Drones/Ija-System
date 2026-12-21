(() => {
  "use strict";

  // A seleção nativa continua disponível sem JavaScript e no teclado do celular.
  const normalizar = (texto) => texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "")
    .toLowerCase().replace(/[^a-z0-9]/g, "");

  document.querySelectorAll("select[data-filtrar]").forEach((lista) => {
    const opcoes = Array.from(lista.options);
    const busca = document.createElement("input");
    busca.type = "search";
    busca.autocomplete = "off";
    busca.className = "form-control mb-2";
    busca.placeholder = lista.dataset.filtrar;
    busca.setAttribute("aria-label", busca.placeholder);
    busca.setAttribute("aria-controls", lista.id);
    const aviso = document.createElement("div");
    aviso.className = "form-text";
    aviso.setAttribute("role", "status");
    lista.before(busca);
    lista.after(aviso);

    let resultados = [];
    function filtrar() {
      const termo = normalizar(busca.value);
      const atual = lista.value;
      resultados = [];
      // Digitar não pode alterar o destino já salvo, mesmo sem correspondência.
      lista.replaceChildren(...opcoes.filter((opcao) => {
        if (!termo || !opcao.value) return true;
        const encontrada = normalizar(opcao.text).includes(termo);
        if (encontrada) resultados.push(opcao);
        return encontrada || opcao.value === atual;
      }));
      lista.value = atual;
      aviso.textContent = !termo ? "" : resultados.length
        ? resultados.length + " resultado(s). Escolha na lista."
        : "Nenhum resultado. A seleção atual foi mantida.";
    }
    busca.addEventListener("input", filtrar);
    busca.addEventListener("keydown", (evento) => {
      if (evento.key !== "Enter" && evento.key !== "ArrowDown") return;
      evento.preventDefault();
      if (evento.key === "Enter" && resultados.length === 1) {
        lista.value = resultados[0].value;
        lista.dispatchEvent(new Event("change", { bubbles: true }));
      }
      lista.focus();
    });
    lista.addEventListener("change", () => {
      if (!busca.value) return;
      busca.value = "";
      filtrar();
    });
  });

  const equipe = document.getElementById("equipe_id");
  const prefeitura = document.getElementById("prefeitura_base_id");
  if (equipe && prefeitura) {
    const ajustarBase = () => {
      const base = equipe.value === "base";
      prefeitura.closest("[data-prefeitura-base]").hidden = !base;
      prefeitura.disabled = !base;
      prefeitura.required = base;
    };
    equipe.addEventListener("change", ajustarBase);
    ajustarBase();
  }

  const formulario = document.querySelector(".mov-form");
  if (!formulario || !formulario.elements.tipo) return;
  const { tipo, destino, responsavel, ocorrido_em: saida, previsto_em: previsao } = formulario.elements;
  const controles = formulario.querySelectorAll("input[name='controles_ids']:not(:disabled)");
  function atualizar() {
    const temporaria = tipo.value === "temporaria";
    previsao.closest("[data-previsao]").hidden = !temporaria;
    previsao.required = temporaria;
    previsao.disabled = !temporaria;
    previsao.min = saida.value;
    previsao.setCustomValidity(temporaria && saida.value && previsao.value && previsao.value <= saida.value
      ? "A previsão de retorno deve ser posterior à saída." : "");
    responsavel.required = destino.value !== "base";
    for (const controle of controles) {
      const indisponivel = destino.value.startsWith("equipe:") && controle.dataset.status !== "Ativo";
      // Um item já marcado não pode ser retirado do envio sem confirmação.
      controle.disabled = indisponivel && !controle.checked;
      controle.setCustomValidity(indisponivel && controle.checked
        ? "Desmarque o controle inativo ou escolha um destino sem equipe." : "");
    }
  }
  formulario.addEventListener("change", atualizar);
  atualizar();
})();
