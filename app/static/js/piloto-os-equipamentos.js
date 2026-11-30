(() => {
  "use strict";

  function init() {
    const form = document.getElementById("os-form-main");
    if (!form || form.dataset.equipmentReadonly === "true") return;

    for (const [id, suffix, kind] of [
      ["drone_id", "pulv", "pulverizacao"],
      ["drone_monitoramento_id", "monit", "monitoramento"],
    ]) {
      const select = document.getElementById(id);
      if (!select) continue;
      const fields = Object.fromEntries(["serie", "modelo", "renomacao", "anatel", "anac"].map(name => {
        const field = ["anatel", "anac"].includes(name) ? `registro_${name}` : name;
        return [name, document.getElementById(`drone_${field}_${suffix}`)];
      }));
      fields.prefixo = document.getElementById(`prefixo_${kind}`);
      const note = document.getElementById(`drone-${suffix}-autofill-note`);
      const drafts = new Map();
      const read = () => Object.fromEntries(Object.entries(fields).map(([key, node]) => [key, node?.value || ""]));
      const apply = (onlyEmpty = false) => {
        const option = select.selectedOptions?.[0];
        const data = option?.dataset || {};
        const values = drafts.get(select.value) || {...data, prefixo: data.renomacao || ""};
        for (const [key, node] of Object.entries(fields)) {
          if (node && (!onlyEmpty || !node.value)) node.value = values[key] || "";
        }
      };
      let previousValue = select.value;
      // Saved snapshots and manually typed prefixes are not refreshed on page load.
      if (select.dataset.autoSelected === "true") apply(true);
      select.addEventListener("change", () => {
        if (select.value === previousValue) return;
        drafts.set(previousValue, read());
        apply();
        previousValue = select.value;
        if (note) note.hidden = true;
      });
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
