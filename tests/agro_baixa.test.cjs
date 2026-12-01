const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../app/static/js/agro-baixa.js"), "utf8");

function resumo(saldo) {
  const inputs = {};
  const outputs = {};
  let atualizar;
  for (const campo of ["desconto", "juros", "multa"]) {
    inputs[`[name="${campo}"]`] = { value: "" };
    outputs[`#resumo-${campo}`] = {};
  }
  outputs["#resumo-total"] = {};
  const tela = {
    dataset: { saldo },
    querySelector: (id) => inputs[id] || outputs[id],
    addEventListener: (_, listener) => { atualizar = listener; },
  };
  vm.runInNewContext(source, { document: { getElementById: () => tela }, Intl });
  return (campos = {}) => {
    for (const [campo, valor] of Object.entries(campos)) inputs[`[name="${campo}"]`].value = valor;
    atualizar();
    return outputs["#resumo-total"].textContent.replace(/\s+/g, " ");
  };
}

test("o total usa a base líquida e os três ajustes em centavos", () => {
  const preencher = resumo("4500.00");
  assert.equal(preencher(), "R$ 4.500,00");
  assert.equal(preencher({ desconto: "200,90", juros: "1.000,20", multa: "0.90" }), "R$ 5.300,20");
  assert.equal(preencher({ juros: "R$ 0,00", desconto: "4.500,00", multa: "" }), "R$ 0,00");
});

test("um ajuste inválido deixa o total indefinido até a correção", () => {
  const preencher = resumo("1.00");
  assert.equal(preencher({ juros: "1,001" }), "—");
  assert.equal(preencher({ juros: "0,01" }), "R$ 1,01");
});

test("a prévia respeita o limite monetário de cada campo e do total", () => {
  const preencher = resumo("1.00");
  assert.equal(preencher({ juros: "9.999.999.998,99" }), "R$ 9.999.999.999,99");
  assert.equal(preencher({ multa: "0,01" }), "—");
  assert.equal(preencher({ desconto: "0,01" }), "R$ 9.999.999.999,99");
  assert.equal(preencher({ desconto: "1,01", juros: "10.000.000.000,00", multa: "" }), "—");
});

test("desconto sobre saldo e acréscimos permite zerar mas não gera uma baixa negativa", () => {
  const preencher = resumo("100.00");
  assert.equal(preencher({ juros: "0,20", multa: "0,10", desconto: "100,30" }), "R$ 0,00");
  assert.equal(preencher({ desconto: "100,31" }), "—");
  assert.equal(preencher({ desconto: "100,29" }), "R$ 0,01");
});
