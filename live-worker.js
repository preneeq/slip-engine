// Slip Engine live scores helper (Cloudflare Worker).
// It keeps your API key secret, asks API-Football for one day's fixtures, and caches the answer for 30 seconds.
// Settings in Cloudflare: secret APIFOOTBALL_KEY, variable ALLOWED_ORIGIN (your page address, e.g. https://yourname.github.io)
let cache = {};

export default {
  async fetch(request, env) {
    const cors = { "Access-Control-Allow-Origin": env.ALLOWED_ORIGIN || "*", "Vary": "Origin" };
    if (request.method === "OPTIONS") {
      return new Response(null, { headers: { ...cors, "Access-Control-Allow-Methods": "GET", "Access-Control-Allow-Headers": "*" } });
    }
    const day = (n) => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
    const allowed = [day(-1), day(0), day(1)];                      // yesterday, today, tomorrow only: keeps your request count safe
    let date = new URL(request.url).searchParams.get("date") || day(0);
    if (!allowed.includes(date)) date = day(0);

    const hit = cache[date];
    if (hit && Date.now() - hit.t < 30000) return reply(hit.body, cors);
    try {
      const r = await fetch("https://v3.football.api-sports.io/fixtures?date=" + date, { headers: { "x-apisports-key": env.APIFOOTBALL_KEY } });
      const j = await r.json();
      if (!r.ok || (j.errors && Object.keys(j.errors).length)) throw new Error("api");
      const fixtures = (j.response || []).map((m) => ({ id: m.fixture.id, s: m.fixture.status.short, m: m.fixture.status.elapsed, h: m.goals.home, a: m.goals.away }));
      const body = JSON.stringify({ t: Date.now(), date, fixtures });
      cache[date] = { t: Date.now(), body };
      return reply(body, cors);
    } catch (e) {
      if (hit) return reply(hit.body, cors);                         // serve the last good answer if the service has a hiccup
      return new Response(JSON.stringify({ error: "unavailable", fixtures: [] }), { status: 502, headers: { ...cors, "Content-Type": "application/json" } });
    }
  },
};

function reply(body, cors) {
  return new Response(body, { headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "public, max-age=15" } });
}
