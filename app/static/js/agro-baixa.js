(() => {
  const tela = document.getElementById("baixa-financeira");
  if (!tela) return;

  const moeda = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
  const saldo = Math.round(Number(tela.dataset.saldo) * 100);
  const campos = ["desconto", "juros", "multa"];
  const limiteCentavos = 999_999_999_999;

  function centavos(texto) {
    const valor = texto.trim().replace(/^R\$\s*/, "");
    if (!valor) return 0;
    let normalizado = valor;
    if (!/^\d+\.\d{1,2}$/.test(valor)) {
      if (!/^(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{1,2})?$/.test(valor)) return NaN;
      normalizado = valor.replace(/\./g, "").replace(",", ".");
    }
    const quantia = Math.round(Number(normalizado) * 100);
    return quantia <= limiteCentavos ? quantia : NaN;
  }

  function atualizar() {
    let total = saldo;
    for (const campo of campos) {
      const ajuste = centavos(tela.querySelector(`[name="${campo}"]`).value);
      tela.querySelector(`#resumo-${campo}`).textContent =
        Number.isFinite(ajuste) ? moeda.format(ajuste / 100) : "—";
      total += campo === "desconto" ? -ajuste : ajuste;
    }
    tela.querySelector("#resumo-total").textContent =
      total >= 0 && total <= limiteCentavos ? moeda.format(total / 100) : "—";
  }

  tela.addEventListener("input", atualizar);
  atualizar();
})();
