// Sits in front of the dashboard so users only ever see our own domain

const UPSTREAM = "viking-dashboard-746685680538.europe-west2.run.app";

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const publicHost = url.hostname;
    url.hostname = UPSTREAM;
    const forwarded = new Request(url, request);
    // The secret handshake that gets us past the bouncer
    forwarded.headers.set("x-proxy-secret", env.PROXY_SECRET);
    const response = await fetch(forwarded, { redirect: "manual" });
    const location = response.headers.get("location");
    if (!location) return response;
    // Keep the long Google address out of sight
    const target = new URL(location, url);
    if (target.hostname === UPSTREAM) target.hostname = publicHost;
    const rewritten = new Response(response.body, response);
    rewritten.headers.set("location", target.toString());
    return rewritten;
  },

  async scheduled() {
    // Cloudflare clocks ignore British Summer Time so we check for ourselves
    const format = { hour: "2-digit", hourCycle: "h23", timeZone: "Europe/London" };
    const hour = Number(new Date().toLocaleTimeString("en-GB", format));
    if (hour < 7 || hour >= 17) return;
    const response = await fetch(`https://${UPSTREAM}/health`);
    if (!response.ok) console.warn(`Wake-up call got a ${response.status}`);
  },
};
