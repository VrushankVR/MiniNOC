"""
database.py - SQLite Database Layer for Mini NOC System
Handles schema initialization, telemetry insertion, and query helpers.
"""

import sqlite3
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "noc_metrics.db")


def get_connection():
    """Return a thread-safe SQLite connection."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Initialize the database schema if it doesn't exist."""
    conn = get_connection()
    c = conn.cursor()

    # Devices table - static device config
    c.execute("""
        CREATE TABLE IF NOT EXISTS devices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hostname TEXT UNIQUE NOT NULL,
            ip TEXT NOT NULL,
            device_type TEXT NOT NULL,  -- router, switch, server
            role TEXT,
            added_at TEXT DEFAULT (datetime('now'))
        )
    """)

    # Latency metrics - time series
    c.execute("""
        CREATE TABLE IF NOT EXISTS latency_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hostname TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            latency_ms REAL,
            packet_loss_pct REAL,
            status TEXT NOT NULL  -- UP, DOWN, DEGRADED
        )
    """)

    # Device telemetry - CPU, memory, uptime
    c.execute("""
        CREATE TABLE IF NOT EXISTS device_telemetry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hostname TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            cpu_pct REAL,
            memory_pct REAL,
            uptime_seconds INTEGER
        )
    """)

    # Interface telemetry
    c.execute("""
        CREATE TABLE IF NOT EXISTS interface_telemetry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hostname TEXT NOT NULL,
            interface_name TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            oper_status TEXT,  -- up, down
            rx_mbps REAL,
            tx_mbps REAL
        )
    """)

    # Alerts table
    c.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hostname TEXT NOT NULL,
            alert_type TEXT NOT NULL,  -- DOWN, HIGH_LATENCY, PACKET_LOSS, INTERFACE_DOWN
            severity TEXT NOT NULL,    -- CRITICAL, WARNING, INFO
            message TEXT NOT NULL,
            state TEXT NOT NULL,       -- ACTIVE, RESOLVED
            triggered_at TEXT NOT NULL,
            resolved_at TEXT,
            outage_duration_seconds REAL,
            suppressed INTEGER DEFAULT 0
        )
    """)

    conn.commit()
    conn.close()
    print("[DB] Database initialized.")


# ─── Latency Metrics ──────────────────────────────────────────────────────────

def insert_latency(hostname, latency_ms, packet_loss_pct, status):
    conn = get_connection()
    conn.execute(
        "INSERT INTO latency_metrics (hostname, timestamp, latency_ms, packet_loss_pct, status) VALUES (?,?,?,?,?)",
        (hostname, datetime.now().isoformat(), latency_ms, packet_loss_pct, status)
    )
    conn.commit()
    conn.close()


def get_latency_history(hostname, limit=60):
    """Get recent latency records for a device."""
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM latency_metrics WHERE hostname=? ORDER BY timestamp DESC LIMIT ?",
        (hostname, limit)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_latest_latency_all():
    """Get the most recent latency record for all devices."""
    conn = get_connection()
    rows = conn.execute("""
        SELECT l.* FROM latency_metrics l
        INNER JOIN (
            SELECT hostname, MAX(timestamp) as max_ts
            FROM latency_metrics GROUP BY hostname
        ) latest ON l.hostname = latest.hostname AND l.timestamp = latest.max_ts
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ─── Device Telemetry ─────────────────────────────────────────────────────────

def insert_telemetry(hostname, cpu_pct, memory_pct, uptime_seconds):
    conn = get_connection()
    conn.execute(
        "INSERT INTO device_telemetry (hostname, timestamp, cpu_pct, memory_pct, uptime_seconds) VALUES (?,?,?,?,?)",
        (hostname, datetime.now().isoformat(), cpu_pct, memory_pct, uptime_seconds)
    )
    conn.commit()
    conn.close()


def get_latest_telemetry(hostname):
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM device_telemetry WHERE hostname=? ORDER BY timestamp DESC LIMIT 1",
        (hostname,)
    ).fetchone()
    conn.close()
    return dict(row) if row else {}


def get_telemetry_history(hostname, limit=60):
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM device_telemetry WHERE hostname=? ORDER BY timestamp DESC LIMIT ?",
        (hostname, limit)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ─── Interface Telemetry ──────────────────────────────────────────────────────

def insert_interface_telemetry(hostname, interface_name, oper_status, rx_mbps, tx_mbps):
    conn = get_connection()
    conn.execute(
        "INSERT INTO interface_telemetry (hostname, interface_name, timestamp, oper_status, rx_mbps, tx_mbps) VALUES (?,?,?,?,?,?)",
        (hostname, interface_name, datetime.now().isoformat(), oper_status, rx_mbps, tx_mbps)
    )
    conn.commit()
    conn.close()


def get_latest_interfaces(hostname):
    """Get the most recent row for each interface on a device."""
    conn = get_connection()
    rows = conn.execute("""
        SELECT it.* FROM interface_telemetry it
        INNER JOIN (
            SELECT hostname, interface_name, MAX(timestamp) as max_ts
            FROM interface_telemetry
            WHERE hostname=?
            GROUP BY hostname, interface_name
        ) latest ON it.hostname=latest.hostname
            AND it.interface_name=latest.interface_name
            AND it.timestamp=latest.max_ts
    """, (hostname,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ─── Alerts ───────────────────────────────────────────────────────────────────

def insert_alert(hostname, alert_type, severity, message):
    conn = get_connection()
    cursor = conn.execute(
        """INSERT INTO alerts (hostname, alert_type, severity, message, state, triggered_at)
           VALUES (?,?,?,?,?,?)""",
        (hostname, alert_type, severity, message, "ACTIVE", datetime.now().isoformat())
    )
    alert_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return alert_id


def resolve_alert(alert_id):
    """Mark an alert as resolved and calculate outage duration."""
    conn = get_connection()
    row = conn.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone()
    if row:
        triggered = datetime.fromisoformat(row["triggered_at"])
        resolved = datetime.now()
        duration = (resolved - triggered).total_seconds()
        conn.execute(
            "UPDATE alerts SET state='RESOLVED', resolved_at=?, outage_duration_seconds=? WHERE id=?",
            (resolved.isoformat(), duration, alert_id)
        )
        conn.commit()
    conn.close()


def get_active_alerts():
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM alerts WHERE state='ACTIVE' ORDER BY triggered_at DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_alert_history(limit=50):
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM alerts ORDER BY triggered_at DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_active_alert_for_device(hostname, alert_type):
    """Check if there's already an active alert of this type for the device."""
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM alerts WHERE hostname=? AND alert_type=? AND state='ACTIVE' ORDER BY triggered_at DESC LIMIT 1",
        (hostname, alert_type)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


# ─── Devices ──────────────────────────────────────────────────────────────────

def upsert_device(hostname, ip, device_type, role):
    conn = get_connection()
    conn.execute(
        """INSERT INTO devices (hostname, ip, device_type, role)
           VALUES (?,?,?,?)
           ON CONFLICT(hostname) DO UPDATE SET ip=excluded.ip, device_type=excluded.device_type, role=excluded.role""",
        (hostname, ip, device_type, role)
    )
    conn.commit()
    conn.close()


def get_all_devices():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM devices ORDER BY device_type, hostname").fetchall()
    conn.close()
    return [dict(r) for r in rows]
