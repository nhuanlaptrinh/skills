// usage: node grok-enable.js <connectionId>
// Sets isActive=true on ONE Grok connection via the 9router API, then tests every Grok connection. Prints no secrets.
// Only run with the owner's explicit approval.
const api = require("./nr.js");
const ID = process.argv[2];
const pick = c => ({ id: c.id, provider: c.provider, email: c.email, isActive: c.isActive, priority: c.priority,
  testStatus: c.testStatus, errorCode: c.errorCode, lastError: (c.lastError || "").slice(0, 120) });
(async () => {
  if (!ID) { console.log("usage: node grok-enable.js <connectionId>  (list ids with grok-connections.js)"); process.exit(1); }
  const p0 = await api.getProviders(); const ps0 = (p0.data && (p0.data.connections || p0.data)) || [];
  const target = ps0.find(c => c.id === ID);
  if (!target || !/xai|grok/.test(target.provider)) { console.log("not a Grok connection:", ID); process.exit(1); }
  console.log("before", JSON.stringify(pick(target)));
  const u = await api.updateConnection(ID, { isActive: true });
  console.log("enable", u.success, u.statusCode, u.success ? "" : JSON.stringify(u.error).slice(0, 200));
  const p = await api.getProviders(); const ps = (p.data && (p.data.connections || p.data)) || [];
  for (const c of ps.filter(c => /xai|grok/.test(c.provider))) {
    const t0 = Date.now(); const t = await api.testProvider(c.id); const d = t.data || {};
    // note: grok-cli test treats 402 as "connected but credits exhausted", so a passed test does not prove quota remains.
    console.log("test", c.provider, c.email, JSON.stringify({ success: t.success, status: t.statusCode, ms: Date.now() - t0,
      valid: d.valid, error: String(d.error || t.error || "").slice(0, 200) }));
  }
  const p2 = await api.getProviders(); const ps2 = (p2.data && (p2.data.connections || p2.data)) || [];
  for (const c of ps2.filter(c => /xai|grok/.test(c.provider))) console.log("after", JSON.stringify(pick(c)));
})();
