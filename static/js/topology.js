/**
 * topology.js - Canvas-based Network Topology Map
 * Matrix / Terminal themed — green phosphor on black
 */

const TOPOLOGY_LINKS = [
    { from: 'Router-Core',        to: 'Router-Branch'       },
    { from: 'Router-Core',        to: 'Switch-Distribution' },
    { from: 'Switch-Distribution',to: 'Switch-Access'       },
    { from: 'Switch-Distribution',to: 'Server-Web'          },
    { from: 'Switch-Distribution',to: 'Server-DB'           },
    { from: 'Switch-Access',      to: 'Server-Backup'       },
];

const NODE_LAYOUT = {
    'Router-Core':         { col: 2, row: 0 },
    'Router-Branch':       { col: 0, row: 1 },
    'Switch-Distribution': { col: 2, row: 1 },
    'Switch-Access':       { col: 4, row: 1 },
    'Server-Web':          { col: 1, row: 2 },
    'Server-DB':           { col: 3, row: 2 },
    'Server-Backup':       { col: 4, row: 2 },
};

const DEVICE_ICONS = {
    router: '⬡',
    switch: '◈',
    server: '▣',
};

const STATUS_COLORS = {
    UP:       '#00FF41',
    DOWN:     '#FF0040',
    DEGRADED: '#CCFF00',
};

let topoDevices = {};
let animFrame = null;
let packets = [];
let canvas, ctx;
let nodePositions = {};

function initTopology() {
    canvas = document.getElementById('topology-canvas');
    if (!canvas) return;
    ctx = canvas.getContext('2d');
    resizeCanvas();
    window.addEventListener('resize', () => { resizeCanvas(); computeNodePositions(); });
    computeNodePositions();
    fetchAndRender();
    setInterval(fetchAndRender, 5000);
    animate();
}

function resizeCanvas() {
    const parent = canvas.parentElement;
    canvas.width = parent.clientWidth;
    canvas.height = parent.clientHeight - 49;
}

function computeNodePositions() {
    const w = canvas.width;
    const h = canvas.height;
    const COLS = 5, ROWS = 3;
    const padX = 80, padY = 60;
    const cellW = (w - padX * 2) / (COLS - 1);
    const cellH = (h - padY * 2) / (ROWS - 1);

    for (const [hostname, layout] of Object.entries(NODE_LAYOUT)) {
        nodePositions[hostname] = {
            x: padX + layout.col * cellW,
            y: padY + layout.row * cellH,
        };
    }
}

async function fetchAndRender() {
    try {
        const resp = await fetch('/api/topology');
        const devs = await resp.json();
        topoDevices = {};
        devs.forEach(d => { topoDevices[d.hostname] = d; });
        spawnPackets();
    } catch (e) { /* ignore */ }
}

function spawnPackets() {
    TOPOLOGY_LINKS.forEach(link => {
        const fromDev = topoDevices[link.from];
        const toDev = topoDevices[link.to];
        if (!fromDev || !toDev) return;
        if (fromDev.status === 'DOWN' || toDev.status === 'DOWN') return;
        if (Math.random() < 0.4) {
            packets.push({
                from: link.from, to: link.to,
                progress: 0,
                speed: 0.005 + Math.random() * 0.008,
                color: fromDev.status === 'DEGRADED' ? '#CCFF00' : '#00FF41',
                size: 2.5,
            });
        }
    });
    if (packets.length > 40) packets = packets.slice(-40);
}

function animate() {
    animFrame = requestAnimationFrame(animate);
    render();
}

function render() {
    if (!ctx || !canvas.width) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    drawLinks();
    drawPackets();
    drawNodes();
}

function drawLinks() {
    TOPOLOGY_LINKS.forEach(link => {
        const fromPos = nodePositions[link.from];
        const toPos   = nodePositions[link.to];
        if (!fromPos || !toPos) return;

        const fromDev = topoDevices[link.from];
        const toDev   = topoDevices[link.to];
        const isDown  = (fromDev && fromDev.status === 'DOWN') || (toDev && toDev.status === 'DOWN');
        const isWarn  = (fromDev && fromDev.status === 'DEGRADED') || (toDev && toDev.status === 'DEGRADED');

        ctx.beginPath();
        ctx.moveTo(fromPos.x, fromPos.y);
        ctx.lineTo(toPos.x, toPos.y);

        if (isDown) {
            ctx.strokeStyle = 'rgba(255,0,64,0.25)';
            ctx.setLineDash([5, 5]);
            ctx.lineWidth = 1.5;
        } else if (isWarn) {
            ctx.strokeStyle = 'rgba(204,255,0,0.3)';
            ctx.setLineDash([]);
            ctx.lineWidth = 1.5;
        } else {
            ctx.strokeStyle = 'rgba(0,255,65,0.12)';
            ctx.setLineDash([]);
            ctx.lineWidth = 1.5;
        }
        ctx.stroke();
        ctx.setLineDash([]);
    });
}

function drawPackets() {
    packets = packets.filter(p => p.progress < 1);
    packets.forEach(p => {
        p.progress += p.speed;
        const fromPos = nodePositions[p.from];
        const toPos   = nodePositions[p.to];
        if (!fromPos || !toPos) return;

        const x = fromPos.x + (toPos.x - fromPos.x) * p.progress;
        const y = fromPos.y + (toPos.y - fromPos.y) * p.progress;

        ctx.beginPath();
        ctx.arc(x, y, p.size, 0, Math.PI * 2);
        ctx.fillStyle = p.color;
        ctx.shadowBlur = 10;
        ctx.shadowColor = p.color;
        ctx.fill();
        ctx.shadowBlur = 0;
    });
}

function drawNodes() {
    for (const [hostname, pos] of Object.entries(nodePositions)) {
        const dev = topoDevices[hostname];
        const status = dev ? dev.status : 'UP';
        const color = STATUS_COLORS[status] || STATUS_COLORS.UP;
        const devType = dev ? dev.device_type : 'server';

        const r = 28;

        // Pulsing glow ring for DOWN
        if (status === 'DOWN') {
            ctx.beginPath();
            ctx.arc(pos.x, pos.y, r + 8, 0, Math.PI * 2);
            const t = Date.now() / 600;
            ctx.strokeStyle = `rgba(255,0,64,${0.3 + 0.3 * Math.sin(t)})`;
            ctx.lineWidth = 3;
            ctx.stroke();
        }

        // Outer ring
        ctx.beginPath();
        ctx.arc(pos.x, pos.y, r + 3, 0, Math.PI * 2);
        ctx.strokeStyle = `${color}33`;
        ctx.lineWidth = 2;
        ctx.stroke();

        // Node background — dark black
        ctx.beginPath();
        ctx.arc(pos.x, pos.y, r, 0, Math.PI * 2);
        const grad = ctx.createRadialGradient(pos.x - 5, pos.y - 5, 2, pos.x, pos.y, r);
        grad.addColorStop(0, 'rgba(8,18,8,0.95)');
        grad.addColorStop(1, 'rgba(0,4,0,0.98)');
        ctx.fillStyle = grad;
        ctx.shadowBlur = 16;
        ctx.shadowColor = color;
        ctx.fill();
        ctx.shadowBlur = 0;

        // Border
        ctx.beginPath();
        ctx.arc(pos.x, pos.y, r, 0, Math.PI * 2);
        ctx.strokeStyle = color;
        ctx.lineWidth = 2;
        ctx.stroke();

        // Icon
        ctx.fillStyle = color;
        ctx.font = 'bold 16px "JetBrains Mono", monospace';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        const icon = DEVICE_ICONS[devType] || '●';
        ctx.fillText(icon, pos.x, pos.y - 5);

        // Hostname label — green on black terminal style
        ctx.fillStyle = '#00FF41';
        ctx.font = '600 10px "JetBrains Mono", monospace';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'top';
        const shortName = hostname.replace(/^(Router|Switch|Server)-/, '').toUpperCase();
        ctx.shadowBlur = 6;
        ctx.shadowColor = 'rgba(0,255,65,0.4)';
        ctx.fillText(shortName, pos.x, pos.y + r + 6);
        ctx.shadowBlur = 0;

        // Latency / Status label
        if (dev) {
            ctx.font = '400 10px "JetBrains Mono", monospace';
            ctx.fillStyle = status === 'DOWN' ? '#FF0040' : (status === 'DEGRADED' ? '#CCFF00' : '#0A6B2A');
            const latStr = dev.latency_ms ? `${dev.latency_ms.toFixed(1)}ms` : 'DOWN';
            ctx.fillText(latStr, pos.x, pos.y + r + 19);
        }
    }
}
