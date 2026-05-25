"""
app.py - Flask Application Entry Point for Mini NOC System

Starts the network simulator, monitoring engine, and Flask web server.
Exposes REST API endpoints consumed by the dashboard frontend.
"""

import threading
from datetime import datetime
from flask import Flask, render_template, jsonify, request

import database as db
from simulator import NetworkSimulator
from monitor import MonitoringEngine

# ─── App Init ─────────────────────────────────────────────────────────────────
app = Flask(__name__)

# Global singletons
simulator = NetworkSimulator()
monitor = MonitoringEngine(simulator)


def bootstrap():
    """Initialize DB and register devices, then start monitoring."""
    db.init_db()

    # Register all simulated devices in the database
    for snap in simulator.get_all_snapshots():
        db.upsert_device(
            snap["hostname"], snap["ip"], snap["device_type"], snap["role"]
        )

    monitor.start()


# ─── Page Routes ──────────────────────────────────────────────────────────────

@app.route("/")
def dashboard():
    return render_template("dashboard.html")


@app.route("/devices")
def devices_page():
    return render_template("devices.html")


@app.route("/simulation")
def simulation_page():
    return render_template("simulation.html")


# ─── API: Live Topology / Dashboard Data ─────────────────────────────────────

@app.route("/api/topology")
def api_topology():
    """Return live device status for the topology map and KPI cards."""
    snapshots = simulator.get_all_snapshots()
    latest_latency = {r["hostname"]: r for r in db.get_latest_latency_all()}

    result = []
    for snap in snapshots:
        if not snap:
            continue
        h = snap["hostname"]
        db_row = latest_latency.get(h, {})
        result.append({
            "hostname": snap["hostname"],
            "ip": snap["ip"],
            "device_type": snap["device_type"],
            "role": snap["role"],
            "status": snap["status"],
            "latency_ms": snap.get("latency_ms"),
            "packet_loss_pct": snap.get("packet_loss_pct", 0),
            "cpu_pct": snap.get("cpu_pct", 0),
            "memory_pct": snap.get("memory_pct", 0),
            "uptime_seconds": snap.get("uptime_seconds", 0),
        })
    return jsonify(result)


@app.route("/api/alerts/active")
def api_active_alerts():
    alerts = db.get_active_alerts()
    return jsonify(alerts)


@app.route("/api/alerts/history")
def api_alert_history():
    limit = request.args.get("limit", 50, type=int)
    alerts = db.get_alert_history(limit)
    return jsonify(alerts)


@app.route("/api/alerts/counts")
def api_alert_counts():
    active = db.get_active_alerts()
    critical = sum(1 for a in active if a["severity"] == "CRITICAL")
    warning = sum(1 for a in active if a["severity"] == "WARNING")
    return jsonify({"total": len(active), "critical": critical, "warning": warning})


# ─── API: Device Detail ───────────────────────────────────────────────────────

@app.route("/api/devices")
def api_devices():
    devices = db.get_all_devices()
    return jsonify(devices)


@app.route("/api/device/<hostname>")
def api_device_detail(hostname):
    snap = simulator.get_device_snapshot(hostname)
    if not snap:
        return jsonify({"error": "Device not found"}), 404

    telemetry = db.get_latest_telemetry(hostname)
    interfaces = db.get_latest_interfaces(hostname)
    latency_hist = db.get_latency_history(hostname, limit=30)
    telemetry_hist = db.get_telemetry_history(hostname, limit=30)

    return jsonify({
        "device": snap,
        "telemetry": telemetry,
        "interfaces": interfaces,
        "latency_history": list(reversed(latency_hist)),
        "telemetry_history": list(reversed(telemetry_hist)),
    })


@app.route("/api/device/<hostname>/latency")
def api_device_latency(hostname):
    limit = request.args.get("limit", 60, type=int)
    history = db.get_latency_history(hostname, limit=limit)
    return jsonify(list(reversed(history)))


# ─── API: Fault Injection (Simulation Lab) ────────────────────────────────────

@app.route("/api/simulate/device_down", methods=["POST"])
def api_device_down():
    data = request.json
    hostname = data.get("hostname")
    down = data.get("down", True)
    simulator.set_device_down(hostname, down)
    action = "taken DOWN" if down else "brought UP"
    return jsonify({"status": "ok", "message": f"{hostname} {action}"})


@app.route("/api/simulate/latency", methods=["POST"])
def api_set_latency():
    data = request.json
    hostname = data.get("hostname")
    offset_ms = float(data.get("offset_ms", 0))
    simulator.set_device_latency(hostname, offset_ms)
    return jsonify({"status": "ok", "message": f"{hostname} latency offset set to +{offset_ms}ms"})


@app.route("/api/simulate/packet_loss", methods=["POST"])
def api_set_packet_loss():
    data = request.json
    hostname = data.get("hostname")
    loss_pct = float(data.get("loss_pct", 0))
    simulator.set_device_packet_loss(hostname, loss_pct)
    return jsonify({"status": "ok", "message": f"{hostname} packet loss set to {loss_pct}%"})


@app.route("/api/simulate/high_cpu", methods=["POST"])
def api_set_high_cpu():
    data = request.json
    hostname = data.get("hostname")
    high = data.get("high", True)
    simulator.set_high_cpu(hostname, high)
    return jsonify({"status": "ok", "message": f"{hostname} CPU stress {'enabled' if high else 'disabled'}"})


@app.route("/api/simulate/interface_down", methods=["POST"])
def api_interface_down():
    data = request.json
    hostname = data.get("hostname")
    interface = data.get("interface")
    down = data.get("down", True)
    simulator.set_interface_down(hostname, interface, down)
    state = "DOWN" if down else "UP"
    return jsonify({"status": "ok", "message": f"{hostname} interface {interface} set to {state}"})


@app.route("/api/simulate/reset", methods=["POST"])
def api_reset():
    data = request.json or {}
    hostname = data.get("hostname")
    if hostname:
        simulator.reset_device(hostname)
        msg = f"{hostname} faults cleared"
    else:
        simulator.reset_all()
        msg = "All device faults cleared"
    return jsonify({"status": "ok", "message": msg})


@app.route("/api/simulate/fault_states")
def api_fault_states():
    return jsonify(simulator.get_all_fault_states())


@app.route("/api/simulate/device_interfaces/<hostname>")
def api_device_interfaces(hostname):
    snap = simulator.get_device_snapshot(hostname)
    if not snap:
        return jsonify([])
    return jsonify([i["name"] for i in snap.get("interfaces", [])])


# ─── API: Summary Stats ───────────────────────────────────────────────────────

@app.route("/api/stats/summary")
def api_summary():
    snapshots = simulator.get_all_snapshots()
    total = len(snapshots)
    up = sum(1 for s in snapshots if s and s["status"] == "UP")
    down = sum(1 for s in snapshots if s and s["status"] == "DOWN")
    degraded = sum(1 for s in snapshots if s and s["status"] == "DEGRADED")
    active_alerts = db.get_active_alerts()
    critical = sum(1 for a in active_alerts if a["severity"] == "CRITICAL")
    warning = sum(1 for a in active_alerts if a["severity"] == "WARNING")

    latencies = [s["latency_ms"] for s in snapshots if s and s.get("latency_ms")]
    avg_latency = round(sum(latencies) / len(latencies), 2) if latencies else 0

    return jsonify({
        "total_devices": total,
        "devices_up": up,
        "devices_down": down,
        "devices_degraded": degraded,
        "active_alerts": len(active_alerts),
        "critical_alerts": critical,
        "warning_alerts": warning,
        "avg_latency_ms": avg_latency,
        "monitor_running": monitor.is_running,
        "timestamp": datetime.now().isoformat(),
    })


# ─── Entry Point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    bootstrap()
    print("\n" + "=" * 60)
    print("  🖥️  Mini NOC System")
    print("  Dashboard: http://127.0.0.1:5000")
    print("=" * 60 + "\n")
    app.run(debug=False, host="0.0.0.0", port=5000, use_reloader=False)
