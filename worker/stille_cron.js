/**
 * Stille Wendungen — $0 Exact-Second 24/7 Cloudflare Cron Dispatcher
 *
 * Trigger: "0,30 * * * *" (every 30 minutes UTC on Cloudflare Edge Free Tier)
 * Dispatches GitHub Actions `daily_story_production.yml` across 4 DACH Prime-Time Slots:
 *   06:30 UTC (07:30 CET / 13:30 VN) -> Slot 1 (arbeitsplatz)
 *   11:00 UTC (12:00 CET / 18:00 VN) -> Slot 2 (familie_erbe)
 *   16:00 UTC (17:00 CET / 23:00 VN) -> Slot 3 (ehe_verrat)
 *   19:30 UTC (20:30 CET / 02:30 VN) -> Slot 4 (nachbarschaft_alltag)
 *   05:00 UTC (Daily)                -> Analytics + Radar Refill
 */

const REPO = "lehunghup6-lang/stille-wendungen-youtube";

const PRODUCTION_SLOTS_UTC = {
  "06:30": "1",
  "11:00": "2",
  "16:00": "3",
  "19:30": "4",
};

const RADAR_ANALYTICS_UTC = "05:00";

function utcSlotKey(ms) {
  const d = new Date(ms);
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = d.getUTCMinutes() < 15 ? "00" : d.getUTCMinutes() < 45 ? "30" : "00";
  return `${hh}:${mm}`;
}

async function dispatchWorkflow(env, workflowFile, inputs = null) {
  const url = `https://api.github.com/repos/${REPO}/actions/workflows/${workflowFile}/dispatches`;
  const payload = inputs ? { ref: "main", inputs } : { ref: "main" };
  const resp = await fetch(url, {
    method: "POST",
    headers: {
      "Accept": "application/vnd.github+json",
      "Authorization": `Bearer ${env.GH_TOKEN}`,
      "X-GitHub-Api-Version": "2022-11-28",
      "Content-Type": "application/json",
      "User-Agent": "stille-wendungen-cron/1.0",
    },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) {
    const body = await resp.text();
    throw new Error(`GitHub dispatch ${workflowFile} failed (${resp.status}): ${body}`);
  }
  return resp.status;
}

export default {
  async fetch(_request, env) {
    return new Response(
      JSON.stringify(
        {
          service: "stille-wendungen-cron",
          status: "active",
          repo: REPO,
          now_utc: new Date().toISOString(),
          production_slots_utc: PRODUCTION_SLOTS_UTC,
          radar_analytics_utc: RADAR_ANALYTICS_UTC,
          has_token: Boolean(env.GH_TOKEN),
        },
        null,
        2
      ),
      { headers: { "content-type": "application/json; charset=utf-8" } }
    );
  },

  async scheduled(event, env) {
    const key = utcSlotKey(event.scheduledTime || Date.now());
    const slot = PRODUCTION_SLOTS_UTC[key];

    if (slot) {
      const code = await dispatchWorkflow(env, "daily_story_production.yml", {
        slot,
        backend: "api",
        publish_mode: "public",
        target_minutes: "12",
      });
      console.log(`[StilleWendungen Cron] Dispatched Slot ${slot} @ ${key} UTC -> HTTP ${code}`);
      return;
    }

    if (key === RADAR_ANALYTICS_UTC) {
      const code = await dispatchWorkflow(env, "weekly_radar_and_analytics.yml");
      console.log(`[StilleWendungen Cron] Dispatched weekly_radar_and_analytics.yml @ ${key} UTC -> HTTP ${code}`);
      return;
    }

    console.log(`[StilleWendungen Cron] Heartbeat @ ${key} UTC`);
  },
};
