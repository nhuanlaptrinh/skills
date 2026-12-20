// usage: node tiny-test.js <model-or-combo> [port=20129]
// Creates a temporary 9router API key, sends ONE tiny chat request through the given port, prints the result,
// then deletes the key. Never prints the key. Based on /root/grokcli-switch/astra-test.js on VPS1.
const api = require("./nr.js"), http = require("http");
(async () => {
  const model = process.argv[2];
  if (!model) { console.log("usage: node tiny-test.js <model-or-combo> [port]"); return; }
  const port = +process.argv[3] || 20129;
  const k = await api.createApiKey("tmp-grok-skill-test"); const kd = k.data || {};
  const key = kd.key || (kd.apiKey && kd.apiKey.key) || kd.apiKey; const kid = kd.id || (kd.apiKey && kd.apiKey.id);
  if (!key) { console.log("no key created"); return; }
  try {
    const body = JSON.stringify({ model, messages: [{ role: "user", content: "Reply with the single word: pong" }], max_tokens: 16, stream: false });
    const t = Date.now();
    const out = await new Promise(res => {
      const r = http.request({ host: "127.0.0.1", port, path: "/v1/chat/completions", method: "POST",
        headers: { "content-type": "application/json", "authorization": "Bearer " + key, "content-length": Buffer.byteLength(body) } },
        x => { let b = ""; x.on("data", c => b += c); x.on("end", () => res({ status: x.statusCode, b, h: x.headers })); });
      r.on("error", e => res({ status: 0, b: e.message, h: {} })); r.setTimeout(120000, () => r.destroy()); r.end(body);
    });
    let d = {}; try { d = JSON.parse(out.b); } catch {}
    const hh = Object.fromEntries(Object.entries(out.h).filter(([k]) => /provider|model|combo|route|fallback/i.test(k)));
    console.log(JSON.stringify({ port, model, status: out.status, ms: Date.now() - t, responseModel: d.model,
      content: d.choices && d.choices[0] && d.choices[0].message && d.choices[0].message.content, usage: d.usage, headers: hh,
      error: out.status === 200 ? undefined : out.b.replace(/Bearer\s+\S+/g, "Bearer ***").slice(0, 500) }));
  } finally { const del = await api.deleteApiKey(kid); console.log("temp key deleted:", del.success); }
})();
