// usage: node grok-priority.js                      -> show priority of Grok connections
//        node grok-priority.js apply <id1> <id2> ... -> set priority 1, 2, ... in the given order (lower = used first)
// 9router sorts connections by priority ascending; default strategy fill-first always uses the first usable one.
// Only run apply with the owner's explicit approval.
const api = require("./nr.js");
const pick = c => ({ id: c.id, provider: c.provider, email: c.email, isActive: c.isActive, priority: c.priority });
const list = async () => { const p = await api.getProviders(); return ((p.data && (p.data.connections || p.data)) || []).filter(c => /xai|grok/.test(c.provider)); };
(async () => {
  const cs = await list(); cs.forEach(c => console.log("before", JSON.stringify(pick(c))));
  if (process.argv[2] !== "apply") return;
  const ids = process.argv.slice(3);
  if (!ids.length) { console.log("give connection ids in wanted order"); process.exit(1); }
  for (const [i, id] of ids.entries()) {
    const c = cs.find(x => x.id === id);
    if (!c) { console.log("not a Grok connection:", id); continue; }
    const u = await api.updateConnection(id, { priority: i + 1 });
    console.log("set", c.provider, c.email, "priority", i + 1, u.success, u.statusCode);
  }
  (await list()).forEach(c => console.log("after", JSON.stringify(pick(c))));
})();
