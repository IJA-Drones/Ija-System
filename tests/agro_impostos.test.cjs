const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../app/static/js/agro-impostos.js"), "utf8");

function formulario(bruto, impostosIniciais) {
  const valores = {
    valor: { value: bruto },
    quantidade_parcelas: { value: "1" },
    modo_parcelamento: { value: "dividir" },
  };
  const listeners = {};
  const saidas = {};
  let liquido;
  const form = {
    elements: { namedItem: nome => valores[nome] },
    addEventListener: (evento, callback) => { listeners[evento] = callback; },
    dispatchEvent: evento => { liquido = evento.detail.liquidoCentavos; },
  };
  const impostos = impostosIniciais.map(valor => {
    const reter = { checked: false };
    const campo = { value: valor };
    return { reter, campo, querySelector: seletor => seletor.includes("checkbox") ? reter : campo };
  });
  const secao = {
    dataset: { campoBruto: "valor" },
    closest: () => form,
    querySelectorAll: () => impostos,
    querySelector: seletor => (saidas[seletor] ??= {}),
  };
  class Evento {
    constructor(tipo, { detail }) { this.type = tipo; this.detail = detail; }
  }
  vm.runInNewContext(source, { document: { querySelector: () => secao }, Intl, CustomEvent: Evento });
  return { impostos, listeners, valores, saidas, get liquido() { return liquido; } };
}

test("alternar cada imposto recalcula o líquido em centavos e informa o saldo ao contrato", () => {
  const pagina = formulario("R$ 5.000,00", ["500", "200.00", "50,25"]);
  const { impostos, listeners, saidas } = pagina;
  assert.equal(pagina.liquido, 500000);
  impostos[0].reter.checked = true;
  listeners.change();
  assert.equal(pagina.liquido, 450000);
  impostos[1].reter.checked = true;
  listeners.change();
  assert.equal(pagina.liquido, 430000);
  impostos[0].reter.checked = false;
  listeners.change();
  assert.equal(pagina.liquido, 480000);
  impostos[1].campo.value = "0,009";
  listeners.input();
  assert.equal(saidas["[data-imposto-liquido]"].textContent, "—");
  impostos[1].campo.value = "0,09";
  listeners.input();
  assert.equal(pagina.liquido, 499991);
});

test("os totais apresentados correspondem às 64 combinações de retenção dos seis tributos", () => {
  const centavos = [1, 2, 4, 8, 16, 32];
  const pagina = formulario("0,63", centavos.map(valor => "0," + String(valor).padStart(2, "0")));
  const moeda = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
  for (let escolha = 0; escolha < 64; escolha++) {
    centavos.forEach((valor, indice) => {
      pagina.impostos[indice].reter.checked = Boolean(escolha & valor);
    });
    pagina.listeners.change();
    assert.equal(pagina.saidas["[data-imposto-bruto]"].textContent, moeda.format(0.63));
    assert.equal(pagina.saidas["[data-imposto-retido]"].textContent, moeda.format(escolha / 100));
    assert.equal(pagina.saidas["[data-imposto-liquido]"].textContent, moeda.format((63 - escolha) / 100));
    assert.equal(pagina.liquido, 63 - escolha);
  }
});

test("mudar o parcelamento preserva o líquido e explica o tratamento dos impostos", () => {
  const pagina = formulario("1.234,01", ["234,01"]);
  pagina.impostos[0].reter.checked = true;
  const resumo = pagina.saidas["[data-imposto-parcelamento]"];
  assert.equal(resumo.hidden, true);
  pagina.valores.quantidade_parcelas.value = "3";
  pagina.listeners.input();
  assert.equal(pagina.liquido, 100000);
  assert.equal(resumo.hidden, false);
  assert.match(resumo.textContent, /divididos entre as parcelas/);
  pagina.valores.modo_parcelamento.value = "repetir";
  pagina.listeners.change();
  assert.equal(pagina.liquido, 100000);
  assert.match(resumo.textContent, /repetem em cada parcela/);
  pagina.valores.quantidade_parcelas.value = "1";
  pagina.listeners.input();
  assert.equal(resumo.hidden, true);
});

test("retenção marcada sem valor válido ou acima do bruto não anuncia um líquido utilizável", () => {
  const pagina = formulario("100,01", [""]);
  pagina.impostos[0].reter.checked = true;
  for (const invalido of ["", "0,00", "-3", "1,234", "100,02"]) {
    pagina.impostos[0].campo.value = invalido;
    pagina.listeners.input();
    assert.equal(pagina.saidas["[data-imposto-liquido]"].textContent, "—", JSON.stringify(invalido));
    assert.ok(Number.isNaN(pagina.liquido));
  }
  pagina.impostos[0].campo.value = "100,01";
  pagina.listeners.input();
  assert.equal(pagina.liquido, 0);
  pagina.impostos[0].reter.checked = false;
  pagina.listeners.change();
  assert.equal(pagina.liquido, 10001);
});

test("o limite monetário do título vale para a prévia em ambos os formatos de centavos", () => {
  const pagina = formulario("R$ 9.999.999.999,99", ["9999999999.98"]);
  pagina.impostos[0].reter.checked = true;
  pagina.listeners.change();
  assert.equal(pagina.liquido, 1);
  for (const valor of ["10.000.000.000,00", "10000000000.00"]) {
    pagina.valores.valor.value = valor;
    pagina.listeners.input();
    assert.equal(pagina.saidas["[data-imposto-bruto]"].textContent, "—");
    assert.ok(Number.isNaN(pagina.liquido));
  }
});
