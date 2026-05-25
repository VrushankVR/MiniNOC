# MiniNOC — A Network Operations Center I Built From Scratch

I wanted to build something that shows I actually understand networking, monitoring, and infrastructure — not just "I took a course." So I built a fully working NOC (Network Operations Center) system from the ground up. No templates, no boilerplate generators. Just Python, Flask, SQLite, and a lot of caffeine.

It simulates a real network with 7 devices (routers, switches, servers), monitors them in real time, detects outages, fires alerts with proper cooldown and deduplication logic, and gives you a live dashboard to watch it all happen. There's even a simulation lab where you can break things on purpose and watch the system catch it.

Oh, and the UI looks like The Matrix. Because why not.

---

## What It Actually Does

When you start the app, it spins up a simulated network — two routers, two switches, and three servers, all connected in a realistic topology. A background monitoring thread polls every device every 5 seconds, collecting latency, packet loss, CPU usage, memory, and interface status. All of that gets written to a SQLite database as time-series data.

If something goes wrong — a device goes down, latency spikes, packet loss crosses a threshold — the alerting engine kicks in. But it's not just a dumb "fire alert every time." I built in:

- **Anti-flap protection**: A device has to be down for 2 consecutive polling cycles before an alert fires. No more false positives from a single dropped ping.
- **Cooldown periods**: Once an alert fires, it won't re-fire for the same issue for at least 60 seconds. No alert storms.
- **Deduplication**: Only one active alert per device per alert type at any time.
- **Auto-resolution**: When the device comes back up, the alert resolves itself and logs how long the outage lasted.

The dashboard updates in real time — you can literally watch a device go red on the topology map, see the alert pop up, and then watch it resolve when you bring it back online.

## The Simulation Lab

This is the part that makes it fun. Instead of waiting for things to break, you can break them yourself:

- **Kill a device** — Toggle it offline and watch 100% packet loss cascade through the system. The monitoring engine detects it after 2 cycles and fires a CRITICAL alert.
- **Spike the latency** — Drag a slider to add 0–500ms of delay. There are presets for "High" (80ms) and "Severe" (250ms) if you don't want to fiddle.
- **Inject packet loss** — Same idea. Crank it to 40% and watch the alert go from WARNING to CRITICAL.
- **Stress the CPU** — Push a device to 75-98% CPU utilization.
- **Kill individual interfaces** — Take down a single GigE port on a switch and see it show up in the interface table.
- **Reset everything** — One button to clear all faults and go back to normal.

Every action you take gets logged in a timestamped activity feed on the page, so you can trace what you did and when.

## The Dashboard

Three main pages:

**Dashboard** (`/`) — The main NOC view. You get KPI cards across the top (total devices, UP/DOWN/degraded counts, active alerts, average latency), a live topology map with animated data packets flowing between nodes, an active alerts panel with severity indicators, a device status grid, a latency/packet-loss chart (dual Y-axis, device-selectable), and an alert history table.

**Devices** (`/devices`) — Click on any device in the sidebar to see its detailed telemetry. Animated gauge bars for latency, packet loss, CPU, and memory. Historical charts showing the last 30 data points. An interface table showing every port's status, RX/TX bandwidth, and utilization.

**Simulation Lab** (`/simulation`) — The fault injection panel. Device cards on the left show current status with fault badges. The control panel on the right lets you toggle faults, drag sliders, and hit presets. Everything updates live.

The whole UI is styled to look like a terminal — black background, green monospace text, CRT scanline overlay, and animated Matrix digital rain falling behind everything. It sounds gimmicky but it actually looks really clean for a monitoring tool.

## How It's Built

The whole thing is a single-process Flask app. Here's how the pieces fit together:

- **`simulator.py`** — A `NetworkSimulator` class that holds 7 `SimulatedDevice` objects in memory. Each device has realistic attributes (IP address, interfaces, base latency) and methods for fault injection. A `tick()` method updates dynamic metrics with natural-looking fluctuation (smoothed CPU transitions, random jitter on latency, etc.). Thread-safe with a lock so the monitoring thread and Flask threads don't step on each other.

- **`monitor.py`** — A `MonitoringEngine` that runs in a daemon thread. Every 5 seconds it calls `simulator.tick()`, grabs snapshots of all devices, writes metrics to SQLite, and evaluates alert conditions. The alert logic tracks per-device state (consecutive failure count, active alert IDs, last alert timestamps) to handle suppression and cooldown correctly.

- **`database.py`** — Five SQLite tables: `devices`, `latency_metrics`, `device_telemetry`, `interface_telemetry`, and `alerts`. Helper functions for everything — upserts, inserts, queries for latest data, time-range queries for charts, alert lifecycle operations.

- **`app.py`** — Flask server with 14+ REST endpoints. Page routes for the three dashboard views. API routes for topology data, device detail, alert management, summary stats, and all the simulation control endpoints. On startup, it initializes the DB, registers all simulated devices, and kicks off the monitoring thread.

- **Frontend** — Jinja2 templates extending a base layout. Vanilla CSS (no Tailwind, no Bootstrap). JavaScript with Chart.js for graphs and raw Canvas API for the topology map. All data polling is done via `setInterval` + `fetch` — no websockets needed for 5-second update intervals.

## The Network

```
                    Router-Core (192.168.1.1)
                   /           |             \
          Router-Branch   Switch-Dist    (WAN uplink)
          (192.168.1.2)   (192.168.1.10)
                               |          \
                         Switch-Access   Server-Web (192.168.2.10)
                         (192.168.1.11)  Server-DB  (192.168.2.20)
                               |
                         Server-Backup (192.168.2.30)
```

Seven devices, six links. Router-Core is the gateway. Switch-Distribution is the backbone connecting everything downstream. Server-DB has a bonded 20Gbps interface. Switch-Access has 8 FastEthernet ports. It's a simple topology but it's enough to demonstrate monitoring, alerting, and failure propagation.

## Running It

```bash
git clone https://github.com/VrushankVR/MiniNOC.git
cd MiniNOC
pip install -r requirements.txt
python app.py
```

That's it. Open `http://127.0.0.1:5000`. No Docker, no environment variables, no config files. The SQLite database gets created automatically on first run.

On Windows you can also just double-click `start_noc.bat`.

## Why I Built This

I wanted a project that covers the skills that actually matter for infrastructure and networking roles — not just "I can write a REST API." This project touches:

- **Networking fundamentals** — Latency, packet loss, interface status, device reachability, topology
- **Monitoring and observability** — Polling engines, time-series metrics, threshold-based alerting
- **Operational thinking** — Alert fatigue prevention (cooldown, dedup, anti-flap), outage duration tracking, auto-resolution
- **Python** — Threading, concurrency, OOP, data modeling
- **Databases** — Schema design, time-series storage patterns, SQLite
- **Automation** — Background polling, self-healing detection, notification hooks
- **Frontend** — Real-time dashboards, Canvas rendering, data visualization

It's basically a simplified version of what tools like SolarWinds, Nagios, or Datadog do internally — except I wrote every piece myself and can explain exactly how it works.

## Dependencies

Just two:

```
Flask==3.0.3
requests==2.31.0
```

`requests` is only used for the optional Discord webhook notifications. The rest is all standard library.

## License

MIT — do whatever you want with it.
