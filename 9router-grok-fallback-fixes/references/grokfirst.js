// usage: node grokfirst.js plan|apply|restore
// apply   : for every combo NOT in EXCLUDE, if it contains DS_MODEL AND at least one grok entry
//           (gcli/... or xai/... or any model containing "grok"), move all grok entries (keeping their
//           relative order) to directly before DS_MODEL. Other entries keep their relative order.
//           Never adds or removes entries. Combos with ds but no grok are listed and left unchanged.
// restore : put back the exact order saved in the backup file.
// Backup file: env GROKFIRST_BACKUP (default ./combos.bak-grokfirst.json). Create it BEFORE apply:
//   node -e 'const a=require("./nr.js"),fs=require("fs");(async()=>{const r=await a.getCombos();const cs=(r.data&&r.data.combos)||r.data;fs.writeFileSync(process.env.GROKFIRST_BACKUP||"./combos.bak-grokfirst.json",JSON.stringify(cs,null,1));console.log("saved",cs.length)})()'
// Based on /root/grokcli-switch/grokfirst.js on VPS1 (applied 13/12/2026).
const api = require("./nr.js"), fs = require("fs");
const MODE = process.argv[2];
const BAK = process.env.GROKFIRST_BACKUP || "./combos.bak-grokfirst.json";
const DS = process.env.GROKFIRST_DS_MODEL || "ds/deepseek-v4-flash";
const EXCLUDE = new Set((process.env.GROKFIRST_EXCLUDE || "alt-qw-v4-pro,altv-v4-pro,ds-ocr,ds-v4-flash-vision-exp,grok-4.7,test-openai-responses").split(",").filter(Boolean));
const isGrok = m => /^(gcli|xai)\//.test(m) || /grok/i.test(m);
function computeTarget(c) {
  const models = c.models;
  if (EXCLUDE.has(c.name)) return { target: models, why: "excluded (kept unchanged on purpose)" };
  const di = models.indexOf(DS);
  if (di < 0) return { target: models, why: "no " + DS };
  if (!models.some(isGrok)) return { target: models, why: "has ds but no grok entry" };
  const groks = models.filter(isGrok);
  const rest = models.filter(m => !isGrok(m));
  const k = rest.indexOf(DS);
  const target = [...rest.slice(0, k), ...groks, ...rest.slice(k)];
  return { target, why: JSON.stringify(target) === JSON.stringify(models) ? "grok already directly before ds" : "reorder" };
}
(async () => {
  if (!["plan", "apply", "restore"].includes(MODE)) { console.log("mode must be plan|apply|restore"); process.exit(1); }
  const r = await api.getCombos(); const cs = (r.data && r.data.combos) || r.data;
  let n = 0;
  if (MODE === "apply" && !fs.existsSync(BAK)) { console.log("backup missing:", BAK, "- create it first (see header)"); process.exit(1); }
  if (MODE === "restore") {
    const before = JSON.parse(fs.readFileSync(BAK));
    for (const b of before) {
      const c = cs.find(x => x.name === b.name); if (!c) { console.log("missing", b.name); continue; }
      if (JSON.stringify(c.models) === JSON.stringify(b.models)) continue;
      const u = await api.updateCombo(c.id, { models: b.models });
      console.log("restore", b.name, u.success, JSON.stringify(c.models), "->", JSON.stringify(b.models)); n++;
    }
    console.log("restore updated", n); return;
  }
  for (const c of [...cs].sort((a, b) => a.name < b.name ? -1 : 1)) {
    const { target, why } = computeTarget(c);
    if (JSON.stringify(target) === JSON.stringify(c.models)) { console.log("UNCHANGED", c.name, JSON.stringify(c.models), "(" + why + ")"); continue; }
    if (MODE === "plan") { console.log("WOULD", c.name, JSON.stringify(c.models), "->", JSON.stringify(target)); n++; continue; }
    const u = await api.updateCombo(c.id, { models: target });
    console.log("apply", c.name, u.success, JSON.stringify(c.models), "->", JSON.stringify(target)); n++;
  }
  console.log(MODE, n);
})();
