import { useState, useMemo } from 'react';

interface Relationship {
  from: string;
  to: string;
  type: string;
}

interface Props {
  relationships: Relationship[];
}

const NODE_PALETTE = [
  { base: '#3b82f6', light: '#60a5fa' },
  { base: '#0d9488', light: '#2dd4bf' },
  { base: '#8b5cf6', light: '#a78bfa' },
  { base: '#f97316', light: '#fb923c' },
  { base: '#06b6d4', light: '#22d3ee' },
  { base: '#ec4899', light: '#f472b6' },
];

const EDGE_COLOR = '#94a3b8';
const NODE_H = 36;
const NODE_RX = 10;
const PAD = 30;

function measureNodeWidth(label: string): number {
  return Math.max(80, Math.min(160, label.length * 8 + 28));
}

function layoutNodes(nodeNames: string[]) {
  const n = nodeNames.length;
  const widths = nodeNames.map(measureNodeWidth);

  if (n === 1) {
    const w = widths[0];
    return {
      positions: new Map([[nodeNames[0], { x: PAD, y: PAD, w }]]),
      svgW: w + PAD * 2,
      svgH: NODE_H + PAD * 2,
    };
  }

  if (n === 2) {
    const gap = 80;
    const totalW = widths[0] + gap + widths[1] + PAD * 2;
    return {
      positions: new Map([
        [nodeNames[0], { x: PAD, y: PAD, w: widths[0] }],
        [nodeNames[1], { x: PAD + widths[0] + gap, y: PAD, w: widths[1] }],
      ]),
      svgW: totalW,
      svgH: NODE_H + PAD * 2,
    };
  }

  if (n <= 4) {
    const gap = 60;
    const rowGap = 70;
    const topRow = nodeNames.slice(0, Math.ceil(n / 2));
    const botRow = nodeNames.slice(Math.ceil(n / 2));
    const topWidths = topRow.map((_, i) => widths[i]);
    const botWidths = botRow.map((_, i) => widths[Math.ceil(n / 2) + i]);

    const topTotalW = topWidths.reduce((a, b) => a + b, 0) + gap * (topRow.length - 1);
    const botTotalW = botWidths.reduce((a, b) => a + b, 0) + gap * (botRow.length - 1);
    const maxRowW = Math.max(topTotalW, botTotalW);
    const svgW = maxRowW + PAD * 2;

    const positions = new Map<string, { x: number; y: number; w: number }>();
    let x = PAD + (maxRowW - topTotalW) / 2;
    topRow.forEach((name, i) => {
      positions.set(name, { x, y: PAD, w: topWidths[i] });
      x += topWidths[i] + gap;
    });
    x = PAD + (maxRowW - botTotalW) / 2;
    botRow.forEach((name, i) => {
      positions.set(name, { x, y: PAD + NODE_H + rowGap, w: botWidths[i] });
      x += botWidths[i] + gap;
    });

    return { positions, svgW, svgH: NODE_H * 2 + rowGap + PAD * 2 };
  }

  const cx = 200;
  const cy = 150;
  const radius = Math.max(100, n * 22);
  const positions = new Map<string, { x: number; y: number; w: number }>();
  nodeNames.forEach((name, i) => {
    const angle = (2 * Math.PI * i) / n - Math.PI / 2;
    const w = widths[i];
    positions.set(name, {
      x: cx + radius * Math.cos(angle) - w / 2,
      y: cy + radius * Math.sin(angle) - NODE_H / 2,
      w,
    });
  });
  const allX = Array.from(positions.values());
  const minX = Math.min(...allX.map((p) => p.x));
  const minY = Math.min(...allX.map((p) => p.y));
  if (minX < PAD || minY < PAD) {
    const dx = minX < PAD ? PAD - minX : 0;
    const dy = minY < PAD ? PAD - minY : 0;
    positions.forEach((v, k) => positions.set(k, { ...v, x: v.x + dx, y: v.y + dy }));
  }
  const finalX = Array.from(positions.values());
  const svgW = Math.max(...finalX.map((p) => p.x + p.w)) + PAD;
  const svgH = Math.max(...finalX.map((p) => p.y + NODE_H)) + PAD;
  return { positions, svgW, svgH };
}

function edgePath(
  from: { x: number; y: number; w: number },
  to: { x: number; y: number; w: number },
  curveAmt: number,
) {
  const sx = from.x + from.w / 2;
  const sy = from.y + NODE_H / 2;
  const ex = to.x + to.w / 2;
  const ey = to.y + NODE_H / 2;
  const dx = ex - sx;
  const dy = ey - sy;
  const len = Math.sqrt(dx * dx + dy * dy) || 1;
  const mx = (sx + ex) / 2 + (-dy / len) * curveAmt;
  const my = (sy + ey) / 2 + (dx / len) * curveAmt;
  return { d: `M${sx},${sy} Q${mx},${my} ${ex},${ey}`, mx, my };
}

export default function RelationshipGraph({ relationships }: Props) {
  const [hovered, setHovered] = useState<string | null>(null);

  const { nodes, positions, edges, svgW, svgH } = useMemo(() => {
    const nodeSet = new Set<string>();
    relationships.forEach((r) => {
      if (r.from) nodeSet.add(r.from);
      if (r.to) nodeSet.add(r.to);
    });
    const nodeList = Array.from(nodeSet);
    if (nodeList.length === 0) return { nodes: [], positions: new Map(), edges: [], svgW: 0, svgH: 0 };

    const { positions: pos, svgW: w, svgH: h } = layoutNodes(nodeList);

    const edgeList = relationships
      .map((rel, i) => {
        const fp = pos.get(rel.from);
        const tp = pos.get(rel.to);
        if (!fp || !tp) return null;
        const dupes = relationships.filter((r, j) => j < i && r.from === rel.from && r.to === rel.to).length;
        const curve = 30 + dupes * 25;
        const { d, mx, my } = edgePath(fp, tp, curve);
        return { ...rel, d, mx, my };
      })
      .filter((e): e is NonNullable<typeof e> => e !== null);

    return { nodes: nodeList, positions: pos, edges: edgeList, svgW: w, svgH: h };
  }, [relationships]);

  if (nodes.length === 0) return null;

  const connected = (name: string, from: string, to: string) => name === from || name === to;

  return (
    <div className="w-full overflow-x-auto">
      <svg
        viewBox={`0 0 ${svgW} ${svgH}`}
        width={Math.min(svgW, 700)}
        style={{ maxWidth: '100%', height: 'auto' }}
      >
        <defs>
          <marker id="rel-arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">
            <path d="M0,0 L0,6 L8,3 z" fill={EDGE_COLOR} />
          </marker>
          <filter id="nshadow" x="-10%" y="-20%" width="120%" height="150%">
            <feDropShadow dx="0" dy="1.5" stdDeviation="2.5" floodOpacity="0.12" floodColor="#000" />
          </filter>
          {NODE_PALETTE.map(({ base, light }, i) => (
            <linearGradient key={i} id={`ng-${i}`} x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor={base} />
              <stop offset="100%" stopColor={light} />
            </linearGradient>
          ))}
        </defs>

        {edges.map((e, i) => (
          <g key={i} style={{ opacity: hovered ? (connected(hovered, e.from, e.to) ? 1 : 0.15) : 1, transition: 'opacity 0.25s' }}>
            <path d={e.d} fill="none" stroke={EDGE_COLOR} strokeWidth="1.5" markerEnd="url(#rel-arrow)" />
            <rect x={e.mx - 28} y={e.my - 8} width={56} height={16} rx={4} fill="white" stroke="#e2e8f0" strokeWidth="0.5" />
            <text x={e.mx} y={e.my} textAnchor="middle" dominantBaseline="central" fontSize="9" fill="#64748b" fontWeight={500}>
              {e.type.length > 10 ? e.type.slice(0, 9) + '…' : e.type}
            </text>
          </g>
        ))}

        {nodes.map((name, i) => {
          const p = positions.get(name);
          if (!p) return null;
          const o = hovered ? (hovered === name ? 1 : 0.15) : 1;
          const hl = hovered === name;
          return (
            <g
              key={name}
              transform={`translate(${p.x},${p.y})`}
              style={{ opacity: o, transition: 'opacity 0.25s' }}
              onMouseEnter={() => setHovered(name)}
              onMouseLeave={() => setHovered(null)}
              className="cursor-pointer"
            >
              <rect
                width={p.w}
                height={NODE_H}
                rx={NODE_RX}
                fill={`url(#ng-${i % NODE_PALETTE.length})`}
                filter="url(#nshadow)"
                stroke={hl ? 'white' : 'transparent'}
                strokeWidth={hl ? 2.5 : 0}
              />
              <text
                x={p.w / 2}
                y={NODE_H / 2}
                textAnchor="middle"
                dominantBaseline="central"
                fontSize="11"
                fontWeight={600}
                fill="white"
              >
                {name.length > 18 ? name.slice(0, 17) + '…' : name}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
