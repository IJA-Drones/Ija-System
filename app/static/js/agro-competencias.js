(() => {
  const form = document.querySelector("form[data-competencias-url]");
  if (!form) return;

  const fields = Array.from(form.querySelectorAll('input[type="date"]'));
  const confirmation = form.elements.confirmar_lancamento_retroativo;
  let checking = false;
  let submitting = false;

  function datesToCheck() {
    return fields.filter(field => !field.disabled && field.value &&
      (form.dataset.modo === "novo" || field.value !== field.dataset.original));
  }

  function describe(field) {
    const label = field.parentElement.querySelector("label").textContent.replace("*", "").trim();
    return label + " (" + field.value.split("-").reverse().join("/") + ")";
  }

  function mostrarAviso(options) {
    if (typeof Swal !== "undefined") return Swal.fire(options);
    const mensagem = options.title + "\n\n" + options.text;
    if (options.showCancelButton) return { isConfirmed: window.confirm(mensagem) };
    window.alert(mensagem);
    return { isConfirmed: true };
  }

  form.addEventListener("submit", async event => {
    if (event.defaultPrevented || event.submitter?.hasAttribute("formaction")) return;
    const selected = datesToCheck();
    if (!submitting) confirmation.value = "";
    if (submitting || (!checking && !selected.length)) {
      if (event.submitter) queueMicrotask(() => {
        if (!event.defaultPrevented) window.showLoadingState?.(event.submitter);
      });
      return;
    }
    event.preventDefault();
    if (checking) return;
    checking = true;
    const values = selected.map(field => field.value);
    const datesUnchanged = () => {
      const current = datesToCheck();
      return current.length === selected.length && current.every((field, i) => field === selected[i] && field.value === values[i]);
    };

    try {
      const url = new URL(form.dataset.competenciasUrl, window.location.href);
      new Set(values.map(value => value.slice(0, 7))).forEach(month => url.searchParams.append("mes", month));
      const response = await fetch(url, { cache: "no-store", headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error();
      const { hoje, competencias } = await response.json();
      if (!datesUnchanged()) return;
      const retroactive = selected.filter(field => field.value < hoje);
      const blocked = retroactive.filter(field => !competencias[field.value.slice(0, 7)]);
      if (blocked.length) {
        await mostrarAviso({
          icon: "error", title: "Data bloqueada",
          text: "Libere a competência nas configurações do financeiro ou revise as datas de " + blocked.map(describe).join(", ") + ".",
          confirmButtonText: "Entendi"
        });
        blocked[0].focus();
        return;
      }
      if (retroactive.length) {
        const result = await mostrarAviso({
          icon: "warning", title: "Lançamento retroativo detectado",
          text: "Confirma o lançamento com data anterior a hoje? " + retroactive.map(describe).join(", "),
          showCancelButton: true, confirmButtonText: "Sim, desejo continuar", cancelButtonText: "Não, vou revisar",
          reverseButtons: true
        });
        if (!result.isConfirmed || !datesUnchanged()) return;
        confirmation.value = "1";
      }
      submitting = true;
      form.requestSubmit(event.submitter || undefined);
    } catch {
      await mostrarAviso({
        icon: "error", title: "Não foi possível consultar as competências",
        text: "Tente salvar novamente. Os dados preenchidos continuam no formulário.",
        confirmButtonText: "Entendi"
      });
    } finally {
      submitting = false;
      checking = false;
    }
  });
})();
