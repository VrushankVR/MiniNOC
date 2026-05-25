"""
monitor.py - Monitoring Engine for Mini NOC System

Background thread that polls the simulator for metrics, writes to the database,
and manages alert lifecycle (triggering, suppression, cooldown, and resolution).
"""

import threading
import time
import logging
from datetime import datetime
from typing import Dict, Optional

import database as db
import simulator as sim_module

# ─── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("NOC-Monitor")

# ─── Config ───────────────────────────────────────────────────────────────────
POLL_INTERVAL_SECONDS = 5         # How often the monitoring engine polls
ALERT_TRIGGER_CYCLES = 2          # Must be down N consecutive cycles to fire alert
ALERT_COOLDOWN_SECONDS = 60       # Minimum time between re-alerts for same issue
HIGH_LATENCY_THRESHOLD_MS = 80    # Latency above this = DEGRADED/WARNING
PACKET_LOSS_WARNING_PCT = 5       # Packet loss above this = WARNING
PACKET_LOSS_CRITICAL_PCT = 25     # Packet loss above this = CRITICAL
DISCORD_WEBHOOK_URL = None        # Optional: set a Discord webhook URL here


class DeviceAlertState:
    """Tracks per-device alert history and suppression state."""

    def __init__(self):
        self.consecutive_down_cycles: int = 0
        self.active_alert_ids: Dict[str, int] = {}   # alert_type -> alert DB id
        self.last_alert_time: Dict[str, float] = {}  # alert_type -> unix timestamp


class MonitoringEngine:
    """
    Continuously polls the NetworkSimulator and writes metrics to SQLite.
    Manages alert lifecycle with cooldown and suppression.
    """

    def __init__(self, simulator: sim_module.NetworkSimulator):
        self.simulator = simulator
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._device_states: Dict[str, DeviceAlertState] = {}

    def start(self):
        """Start the monitoring background thread."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, name="noc-monitor", daemon=True)
        self._thread.start()
        log.info("Monitoring engine started (poll interval: %ds)", POLL_INTERVAL_SECONDS)

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=10)
        log.info("Monitoring engine stopped.")

    def _get_device_state(self, hostname: str) -> DeviceAlertState:
        if hostname not in self._device_states:
            self._device_states[hostname] = DeviceAlertState()
        return self._device_states[hostname]

    def _run_loop(self):
        while self._running:
            try:
                self.simulator.tick()
                self._poll_all_devices()
            except Exception as e:
                log.error("Monitoring loop error: %s", e, exc_info=True)
            time.sleep(POLL_INTERVAL_SECONDS)

    def _poll_all_devices(self):
        """Poll every device in the simulator and process the results."""
        snapshots = self.simulator.get_all_snapshots()
        for snapshot in snapshots:
            if snapshot:
                self._process_device(snapshot)

    def _process_device(self, snap: dict):
        """Process a single device snapshot: write metrics and evaluate alerts."""
        hostname = snap["hostname"]
        state = self._get_device_state(hostname)

        # ── Write Latency Metrics ──
        db.insert_latency(
            hostname,
            latency_ms=snap.get("latency_ms"),
            packet_loss_pct=snap.get("packet_loss_pct", 0.0),
            status=snap["status"],
        )

        # ── Write Device Telemetry ──
        db.insert_telemetry(
            hostname,
            cpu_pct=snap.get("cpu_pct", 0.0),
            memory_pct=snap.get("memory_pct", 0.0),
            uptime_seconds=snap.get("uptime_seconds", 0),
        )

        # ── Write Interface Telemetry ──
        for iface in snap.get("interfaces", []):
            db.insert_interface_telemetry(
                hostname,
                interface_name=iface["name"],
                oper_status=iface["oper_status"],
                rx_mbps=iface["rx_mbps"],
                tx_mbps=iface["tx_mbps"],
            )

        # ── Alert Evaluation ──
        self._evaluate_alerts(snap, state)

    def _evaluate_alerts(self, snap: dict, state: DeviceAlertState):
        hostname = snap["hostname"]
        status = snap["status"]
        latency = snap.get("latency_ms") or 0
        loss = snap.get("packet_loss_pct", 0)

        # ── DOWN Alert ──
        if status == "DOWN":
            state.consecutive_down_cycles += 1
            if state.consecutive_down_cycles >= ALERT_TRIGGER_CYCLES:
                self._fire_alert(
                    hostname, state, alert_type="DOWN",
                    severity="CRITICAL",
                    message=f"{hostname} is UNREACHABLE. 100% packet loss.",
                )
        else:
            # Device is back up - resolve any active DOWN alert
            if "DOWN" in state.active_alert_ids:
                alert_id = state.active_alert_ids.pop("DOWN")
                db.resolve_alert(alert_id)
                log.info("✅ RESOLVED: %s is back UP (alert #%d)", hostname, alert_id)
                self._send_notification(
                    f"✅ RESOLVED: {hostname} is back ONLINE",
                    color=0x00FF88,
                )
            state.consecutive_down_cycles = 0

        # ── HIGH LATENCY Alert ──
        if status != "DOWN" and latency > HIGH_LATENCY_THRESHOLD_MS:
            self._fire_alert(
                hostname, state, alert_type="HIGH_LATENCY",
                severity="WARNING",
                message=f"{hostname} HIGH LATENCY: {latency:.1f}ms (threshold: {HIGH_LATENCY_THRESHOLD_MS}ms)",
            )
        else:
            if "HIGH_LATENCY" in state.active_alert_ids and latency <= HIGH_LATENCY_THRESHOLD_MS * 0.8:
                alert_id = state.active_alert_ids.pop("HIGH_LATENCY")
                db.resolve_alert(alert_id)
                log.info("✅ RESOLVED: %s latency normalized (alert #%d)", hostname, alert_id)

        # ── PACKET LOSS Alert ──
        if status != "DOWN" and loss >= PACKET_LOSS_WARNING_PCT:
            severity = "CRITICAL" if loss >= PACKET_LOSS_CRITICAL_PCT else "WARNING"
            self._fire_alert(
                hostname, state, alert_type="PACKET_LOSS",
                severity=severity,
                message=f"{hostname} PACKET LOSS: {loss:.1f}% (threshold: {PACKET_LOSS_WARNING_PCT}%)",
            )
        else:
            if "PACKET_LOSS" in state.active_alert_ids and loss < PACKET_LOSS_WARNING_PCT * 0.5:
                alert_id = state.active_alert_ids.pop("PACKET_LOSS")
                db.resolve_alert(alert_id)
                log.info("✅ RESOLVED: %s packet loss cleared (alert #%d)", hostname, alert_id)

        # ── Interface DOWN Alerts ──
        for iface in snap.get("interfaces", []):
            if iface["oper_status"] == "down":
                alert_key = f"INTERFACE_DOWN:{iface['name']}"
                self._fire_alert(
                    hostname, state, alert_type=alert_key,
                    severity="WARNING",
                    message=f"{hostname} interface {iface['name']} is DOWN",
                )
            else:
                alert_key = f"INTERFACE_DOWN:{iface['name']}"
                if alert_key in state.active_alert_ids:
                    alert_id = state.active_alert_ids.pop(alert_key)
                    db.resolve_alert(alert_id)
                    log.info("✅ RESOLVED: %s interface %s back UP (alert #%d)", hostname, iface["name"], alert_id)

    def _fire_alert(self, hostname: str, state: DeviceAlertState, alert_type: str, severity: str, message: str):
        """Fire an alert respecting cooldown and deduplication."""
        now = time.time()

        # Suppress if already active
        if alert_type in state.active_alert_ids:
            return

        # Cooldown check - don't retrigger too fast
        last_fired = state.last_alert_time.get(alert_type, 0)
        if now - last_fired < ALERT_COOLDOWN_SECONDS:
            return

        alert_id = db.insert_alert(hostname, alert_type, severity, message)
        state.active_alert_ids[alert_type] = alert_id
        state.last_alert_time[alert_type] = now

        emoji = "🔴" if severity == "CRITICAL" else "🟡"
        log.warning("%s ALERT #%d [%s] %s: %s", emoji, alert_id, severity, hostname, message)

        self._send_notification(f"{emoji} NOC ALERT [{severity}]\n{message}", color=0xFF4444 if severity == "CRITICAL" else 0xFFAA00)

    def _send_notification(self, message: str, color: int = 0xFF4444):
        """Send a Discord webhook notification if configured."""
        if not DISCORD_WEBHOOK_URL:
            return
        try:
            import requests
            payload = {
                "embeds": [{
                    "title": "🖥️ NOC System Alert",
                    "description": message,
                    "color": color,
                    "footer": {"text": f"NOC System • {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"}
                }]
            }
            requests.post(DISCORD_WEBHOOK_URL, json=payload, timeout=5)
        except Exception as e:
            log.warning("Failed to send Discord notification: %s", e)

    @property
    def is_running(self):
        return self._running
