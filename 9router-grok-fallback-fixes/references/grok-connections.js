// List Grok connections (grok-cli / xai). Prints no secrets.
const api = require("./nr.js");
(async () => {
  const r = await api.getProviders(); const cs = (r.data && (r.data.connections || r.data)) || [];
  for (const c of cs) {
    if (!/xai|grok/.test(c.provider)) continue;
    console.log(JSON.stringify({ id: c.id, provider: c.provider, email: c.email, isActive: c.isActive, priority: c.priority,
      testStatus: c.testStatus, errorCode: c.errorCode, lastError: (c.lastError || "").slice(0, 120), lastErrorAt: c.lastErrorAt }));
  }
  const s = await api.getSettings(); const st = (s.data && (s.data.settings || s.data)) || {};
  console.log("fallbackStrategy(global):", st.fallbackStrategy || "(unset -> fill-first)",
    "grok-cli strategy:", JSON.stringify((st.providerStrategies || {})["grok-cli"] || null));
})();
