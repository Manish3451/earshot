// Cloudflare Worker "earshot": serves the site (the site/ folder) and takes waitlist sign-ups.
//
//   browser ──GET /, /india, /privacy──► static files in site/ (Cloudflare serves them, this code does not run)
//   browser ──POST /api/waitlist──────► join() below ──► D1 database "earshot-waitlist", table waitlist
//
// The form works with and without JavaScript:
//   with JS   (site/waitlist.js) sends Accept: application/json and gets {ok: true} or {ok: false, error}
//   without   a normal form post: success redirects to /thanks, an error returns a short page with a link back
//
// Read the sign-ups:  npx wrangler d1 execute earshot-waitlist --remote --command "select * from waitlist order by id desc"

const USE_CASES = ["inbound", "booking", "leads", "reminders", "orders", "feedback", "other"];
const VOLUMES = ["under-500", "500-2000", "2000-10000", "over-10000", "not-sure"];
const MARKETS = ["us", "in"];
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/api/waitlist") {
      if (request.method !== "POST") return new Response("Use POST.", { status: 405, headers: { Allow: "POST" } });
      return join(request, env);
    }
    return env.ASSETS.fetch(request); // anything else: a static file from site/
  },
};

async function join(request, env) {
  const wantsJson = (request.headers.get("Accept") || "").includes("application/json");
  let form;
  try {
    form = await request.formData();
  } catch {
    return fail(wantsJson, "We couldn't read the form. Please try again.");
  }
  const field = (name, max = 200) => String(form.get(name) || "").trim().slice(0, max);
  const oneOf = (value, allowed, fallback) => (allowed.includes(value) ? value : fallback);

  // A hidden field people never see. Bots fill in every field, so a value here means a bot:
  // answer "ok" so it moves on, and store nothing.
  if (field("website")) return done(wantsJson);

  const row = {
    name: field("name", 120),
    email: field("email", 200).toLowerCase(),
    company: field("company", 160),
    use_case: oneOf(field("use_case"), USE_CASES, "other"),
    volume: oneOf(field("volume"), VOLUMES, "not-sure"),
    market: oneOf(field("market"), MARKETS, "us"),
    country: (request.cf && request.cf.country) || null,
    utm_source: field("utm_source", 100) || null,
    utm_medium: field("utm_medium", 100) || null,
    utm_campaign: field("utm_campaign", 100) || null,
    utm_content: field("utm_content", 100) || null,
  };
  if (!row.name) return fail(wantsJson, "Please add your name.");
  if (!EMAIL.test(row.email)) return fail(wantsJson, "Please check your email address.");

  try {
    // The same email twice updates the first row (people sign up again from a second ad), so there are no duplicates.
    // A blank business name keeps the earlier one, and the utm_ tags keep the first ad that brought them (first touch).
    await env.DB.prepare(
      `INSERT INTO waitlist (name, email, company, use_case, volume, market, country,
                             utm_source, utm_medium, utm_campaign, utm_content)
       VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11)
       ON CONFLICT(email) DO UPDATE SET
         name = excluded.name, company = COALESCE(excluded.company, waitlist.company), use_case = excluded.use_case,
         volume = excluded.volume, market = excluded.market, updated_at = datetime('now')`,
    )
      .bind(row.name, row.email, row.company || null, row.use_case, row.volume, row.market, row.country,
            row.utm_source, row.utm_medium, row.utm_campaign, row.utm_content)
      .run();
  } catch (err) {
    console.error("waitlist insert failed", err); // visible in the Cloudflare dashboard logs, never shown to the visitor
    return fail(wantsJson, "Something went wrong on our side. Please try again in a minute.", 500);
  }
  return done(wantsJson);
}

function done(wantsJson) {
  if (wantsJson) return Response.json({ ok: true });
  return new Response(null, { status: 303, headers: { Location: "/thanks" } });
}

function fail(wantsJson, message, status = 400) {
  if (wantsJson) return Response.json({ ok: false, error: message }, { status });
  const page = `<!DOCTYPE html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Earshot · Waitlist</title><link rel="stylesheet" href="/earshot.css">
<main class="wrap doc"><h1>One more thing</h1><p>${message}</p><p><a class="link" href="javascript:history.back()">Go back to the form</a></p></main>`;
  return new Response(page, { status, headers: { "Content-Type": "text/html; charset=utf-8" } });
}
