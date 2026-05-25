"""
simulator.py - Network Device Simulator for Mini NOC System

Simulates a small network topology with routers, switches, and servers.
Provides fault injection capabilities to simulate real-world network failures.
"""

import random
import threading
import time
from typing import Dict, List, Optional


class SimulatedInterface:
    def __init__(self, name, oper_status="up", speed_mbps=1000.0):
        self.name = name
        self.oper_status = oper_status
        self.speed_mbps = speed_mbps
        self.rx_mbps = 0.0
        self.tx_mbps = 0.0
        self._forced_down = False


class SimulatedDevice:
    def __init__(self, hostname, ip, device_type, role, base_latency_ms,
                 interfaces=None, cpu_pct=10.0, memory_pct=30.0):
        self.hostname = hostname
        self.ip = ip
        self.device_type = device_type
        self.role = role
        self.base_latency_ms = base_latency_ms
        self.interfaces = interfaces or []

        # Dynamic state
        self.cpu_pct = cpu_pct
        self.memory_pct = memory_pct
        self.uptime_seconds = 0

        # Fault injection state
        self._admin_down = False
        self._latency_offset_ms = 0.0
        self._packet_loss_pct = 0.0
        self._high_cpu = False

        # Track boot time for uptime
        self._start_time = time.time() - random.randint(3600, 86400 * 30)

    def get_current_latency(self):
        """Calculate current latency with jitter. Returns None if device is down."""
        if self._admin_down:
            return None
        jitter = random.uniform(-1.5, 2.5)
        latency = self.base_latency_ms + self._latency_offset_ms + jitter
        return max(0.1, latency)

    def get_current_packet_loss(self):
        if self._admin_down:
            return 100.0
        return min(100.0, max(0.0, self._packet_loss_pct + random.uniform(-0.5, 0.5)))

    def get_status(self):
        if self._admin_down:
            return "DOWN"
        loss = self.get_current_packet_loss()
        latency = self.get_current_latency()
        if loss > 20:
            return "DEGRADED"
        if latency and latency > 100:
            return "DEGRADED"
        return "UP"

    def update_dynamic_metrics(self):
        """Simulate natural fluctuation in CPU/memory."""
        self.uptime_seconds = int(time.time() - self._start_time)

        if self._admin_down:
            self.cpu_pct = 0.0
            self.memory_pct = 0.0
            return

        if self._high_cpu:
            target_cpu = random.uniform(75, 98)
        else:
            target_cpu = random.uniform(5, 45)

        # Smooth CPU transition
        self.cpu_pct = self.cpu_pct * 0.7 + target_cpu * 0.3
        self.cpu_pct = round(min(100.0, max(0.0, self.cpu_pct + random.uniform(-2, 2))), 1)

        target_mem = random.uniform(20, 70)
        self.memory_pct = self.memory_pct * 0.85 + target_mem * 0.15
        self.memory_pct = round(min(100.0, max(0.0, self.memory_pct + random.uniform(-1, 1))), 1)

        # Update interface traffic
        for iface in self.interfaces:
            if iface._forced_down or iface.oper_status == "down":
                iface.rx_mbps = 0.0
                iface.tx_mbps = 0.0
                continue
            max_bw = iface.speed_mbps * 0.8
            iface.rx_mbps = round(random.uniform(1, max(2, max_bw * 0.4)), 2)
            iface.tx_mbps = round(random.uniform(1, max(2, max_bw * 0.3)), 2)


class NetworkSimulator:
    """
    Manages a simulated network topology and provides fault injection.
    Thread-safe for use with the monitoring engine.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self.devices: Dict[str, SimulatedDevice] = {}
        self._build_topology()

    def _build_topology(self):
        """Create the default simulated network topology."""
        topology = [
            SimulatedDevice(
                hostname="Router-Core",
                ip="192.168.1.1",
                device_type="router",
                role="Core Gateway",
                base_latency_ms=1.2,
                interfaces=[
                    SimulatedInterface("GigE0/0", speed_mbps=1000),
                    SimulatedInterface("GigE0/1", speed_mbps=1000),
                    SimulatedInterface("GigE0/2", speed_mbps=1000),
                    SimulatedInterface("Loopback0"),
                ],
                cpu_pct=12.0,
                memory_pct=35.0,
            ),
            SimulatedDevice(
                hostname="Router-Branch",
                ip="192.168.1.2",
                device_type="router",
                role="Branch Office Router",
                base_latency_ms=8.5,
                interfaces=[
                    SimulatedInterface("GigE0/0", speed_mbps=1000),
                    SimulatedInterface("GigE0/1", speed_mbps=1000),
                    SimulatedInterface("Serial0/0", speed_mbps=100),
                ],
                cpu_pct=8.0,
                memory_pct=28.0,
            ),
            SimulatedDevice(
                hostname="Switch-Distribution",
                ip="192.168.1.10",
                device_type="switch",
                role="Distribution Switch",
                base_latency_ms=0.4,
                interfaces=[
                    SimulatedInterface("Gi1/0/1", speed_mbps=1000),
                    SimulatedInterface("Gi1/0/2", speed_mbps=1000),
                    SimulatedInterface("Gi1/0/3", speed_mbps=1000),
                    SimulatedInterface("Gi1/0/4", speed_mbps=1000),
                    SimulatedInterface("Gi1/0/24", speed_mbps=10000),
                ],
                cpu_pct=5.0,
                memory_pct=22.0,
            ),
            SimulatedDevice(
                hostname="Switch-Access",
                ip="192.168.1.11",
                device_type="switch",
                role="Access Switch - Floor 1",
                base_latency_ms=0.3,
                interfaces=[SimulatedInterface(f"Fa0/{i}", speed_mbps=100) for i in range(1, 9)],
                cpu_pct=3.0,
                memory_pct=18.0,
            ),
            SimulatedDevice(
                hostname="Server-Web",
                ip="192.168.2.10",
                device_type="server",
                role="Web Application Server",
                base_latency_ms=2.0,
                interfaces=[
                    SimulatedInterface("eth0", speed_mbps=10000),
                    SimulatedInterface("eth1", speed_mbps=10000),
                ],
                cpu_pct=45.0,
                memory_pct=62.0,
            ),
            SimulatedDevice(
                hostname="Server-DB",
                ip="192.168.2.20",
                device_type="server",
                role="Primary Database Server",
                base_latency_ms=1.5,
                interfaces=[
                    SimulatedInterface("eth0", speed_mbps=10000),
                    SimulatedInterface("eth1", speed_mbps=10000),
                    SimulatedInterface("bond0", speed_mbps=20000),
                ],
                cpu_pct=60.0,
                memory_pct=75.0,
            ),
            SimulatedDevice(
                hostname="Server-Backup",
                ip="192.168.2.30",
                device_type="server",
                role="Backup & Storage Server",
                base_latency_ms=3.0,
                interfaces=[
                    SimulatedInterface("eth0", speed_mbps=1000),
                ],
                cpu_pct=15.0,
                memory_pct=40.0,
            ),
        ]

        for dev in topology:
            self.devices[dev.hostname] = dev

    def tick(self):
        """Called every monitoring cycle to update simulated metrics."""
        with self._lock:
            for dev in self.devices.values():
                dev.update_dynamic_metrics()

    def _build_snapshot(self, dev) -> dict:
        """Build a snapshot dict from a device object. Must be called with lock held."""
        return {
            "hostname": dev.hostname,
            "ip": dev.ip,
            "device_type": dev.device_type,
            "role": dev.role,
            "latency_ms": dev.get_current_latency(),
            "packet_loss_pct": dev.get_current_packet_loss(),
            "status": dev.get_status(),
            "cpu_pct": dev.cpu_pct,
            "memory_pct": dev.memory_pct,
            "uptime_seconds": dev.uptime_seconds,
            "interfaces": [
                {
                    "name": iface.name,
                    "oper_status": "down" if (iface._forced_down or iface.oper_status == "down") else "up",
                    "rx_mbps": iface.rx_mbps,
                    "tx_mbps": iface.tx_mbps,
                    "speed_mbps": iface.speed_mbps,
                }
                for iface in dev.interfaces
            ],
        }

    def get_device_snapshot(self, hostname: str) -> Optional[dict]:
        """Return a safe snapshot of device metrics. Thread-safe."""
        with self._lock:
            dev = self.devices.get(hostname)
            if not dev:
                return None
            return self._build_snapshot(dev)

    def get_all_snapshots(self) -> List[dict]:
        """Return snapshots for all devices. Thread-safe, no nested lock."""
        with self._lock:
            return [self._build_snapshot(dev) for dev in self.devices.values()]

    # ─── Fault Injection Methods ───────────────────────────────────────────────

    def set_device_down(self, hostname: str, down: bool):
        """Take a device completely offline or bring it back up."""
        with self._lock:
            if hostname in self.devices:
                self.devices[hostname]._admin_down = down
                if not down:
                    self.devices[hostname]._start_time = time.time()

    def set_device_latency(self, hostname: str, offset_ms: float):
        """Add extra latency offset to a device."""
        with self._lock:
            if hostname in self.devices:
                self.devices[hostname]._latency_offset_ms = offset_ms

    def set_device_packet_loss(self, hostname: str, loss_pct: float):
        """Set simulated packet loss percentage."""
        with self._lock:
            if hostname in self.devices:
                self.devices[hostname]._packet_loss_pct = loss_pct

    def set_high_cpu(self, hostname: str, high: bool):
        """Simulate high CPU utilization on a device."""
        with self._lock:
            if hostname in self.devices:
                self.devices[hostname]._high_cpu = high

    def set_interface_down(self, hostname: str, interface_name: str, down: bool):
        """Force a specific interface up or down."""
        with self._lock:
            dev = self.devices.get(hostname)
            if dev:
                for iface in dev.interfaces:
                    if iface.name == interface_name:
                        iface._forced_down = down
                        iface.oper_status = "down" if down else "up"
                        break

    def reset_device(self, hostname: str):
        """Clear all fault injections on a device."""
        with self._lock:
            dev = self.devices.get(hostname)
            if dev:
                dev._admin_down = False
                dev._latency_offset_ms = 0.0
                dev._packet_loss_pct = 0.0
                dev._high_cpu = False
                for iface in dev.interfaces:
                    iface._forced_down = False
                    iface.oper_status = "up"

    def reset_all(self):
        """Clear all fault injections on all devices."""
        with self._lock:
            for hostname in self.devices:
                dev = self.devices[hostname]
                dev._admin_down = False
                dev._latency_offset_ms = 0.0
                dev._packet_loss_pct = 0.0
                dev._high_cpu = False
                for iface in dev.interfaces:
                    iface._forced_down = False
                    iface.oper_status = "up"

    def get_fault_state(self, hostname: str) -> dict:
        """Return current fault injection state for a device."""
        with self._lock:
            dev = self.devices.get(hostname)
            if not dev:
                return {}
            return {
                "admin_down": dev._admin_down,
                "latency_offset_ms": dev._latency_offset_ms,
                "packet_loss_pct": dev._packet_loss_pct,
                "high_cpu": dev._high_cpu,
                "interfaces_forced_down": [
                    iface.name for iface in dev.interfaces if iface._forced_down
                ],
            }

    def get_all_fault_states(self) -> dict:
        with self._lock:
            return {h: self.get_fault_state(h) for h in self.devices}
