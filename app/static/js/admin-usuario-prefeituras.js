function syncPrefeiturasCioest(tipoSelect) {
  const prefeituraUnica = document.querySelector("[data-prefeitura-unica]");
  const prefeiturasCioest = document.querySelector("[data-prefeituras-cioest]");
  if (!tipoSelect || !prefeituraUnica || !prefeiturasCioest) return;

  const prefeituraSelect = prefeituraUnica.querySelector("select");
  const update = () => {
    const isCioest = tipoSelect.value === "cioest";
    prefeituraUnica.hidden = isCioest;
    prefeituraSelect.disabled = isCioest;
    prefeiturasCioest.hidden = !isCioest;
    prefeiturasCioest.disabled = !isCioest;
  };

  update();
  tipoSelect.addEventListener("change", update);
}
