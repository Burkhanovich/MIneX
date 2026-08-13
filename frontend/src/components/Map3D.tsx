"use client";

import React, { useEffect, useRef, useState, useCallback } from "react";
import { apiFetch } from "@/lib/api";

// ─── Types ────────────────────────────────────────────────────────────────────
interface WP   { lat: number; lon: number; alt: number; }
interface Vehicle {
  vehicle_id: number; plate: string;
  latitude: number; longitude: number; altitude_m: number;
  speed_kmh: number;
  status: "loading" | "empty" | "full" | "idle" | "active" | "returning";
  geofence_ok: boolean;
  path?: WP[];
  path_progress?: number;
}
interface Excavator {
  id: number; name: string;
  latitude: number; longitude: number; altitude_m: number;
  bucket_count: number; status: "working" | "idle";
}
interface DumpPoint {
  id: number; name: string;
  latitude: number; longitude: number; altitude_m: number;
  total_received_m3: number;
}
interface TerrainStep {
  step: number; elevation: number;
  polygon: [number, number][]; color: [number, number, number];
}
// Per-vehicle smooth interpolation record
interface InterpEntry {
  fromProgress: number; toProgress: number;
  path: WP[];
  pathCum?: number[];   // cumulative real-world distance (m) at each waypoint
  fromLat: number; fromLon: number; fromAlt: number;
  toLat:   number; toLon:   number; toAlt:   number;
  startMs: number; durationMs: number;
  status: string; speed: number;
}

// ─── Visual constants ─────────────────────────────────────────────────────────
const STATUS_COLOR: Record<string, string> = {
  loading: "#f59e0b",  // amber
  empty:   "#60a5fa",  // blue
  full:    "#34d399",  // green
  active:  "#34d399",
  idle:    "#94a3b8",
  returning: "#60a5fa",
};
const STATUS_LABEL: Record<string, string> = {
  loading:   "Yuk ortilmoqda / tushirilmoqda",
  empty:     "Bo'sh — qaytmoqda",
  full:      "Yuk bilan to'la",
  idle:      "Kutmoqda",
  active:    "Faol",
  returning: "Qaytmoqda",
};

const BENCH_FLOOR: [number,number,number][] = [
  [190,158,115],[175,145,104],[160,132, 94],[146,120, 84],
  [131,108, 74],[117, 96, 65],[103, 85, 56],[ 90, 74, 48],
  [ 77, 63, 40],[ 65, 53, 34],[ 53, 43, 28],[ 42, 34, 22],
];
const BENCH_WALL: [number,number,number][] = BENCH_FLOOR.map(
  ([r,g,b]) => [Math.max(0,r-38), Math.max(0,g-30), Math.max(0,b-22)]
);

const CENTER_LAT   = 41.4967;
const CENTER_LON   = 64.5778;
const POLL_MS      = 2000;    // server poll interval
const INTERP_MS    = 2300;    // slightly longer → smooth overlap between polls

// Backend (fleet_simulation.py) compresses truck speed 8x so a multi-km haul
// road is watchable live (200/120 km/h sim ≈ 25/15 km/h real). Divide back
// out only for the displayed tooltip value — the on-map motion itself stays
// at the compressed pace.
const DEMO_SPEED_COMPRESSION = 8;

// ─── Linear (constant speed) interpolation — no acceleration/deceleration ────
function easeInOut(t: number): number {
  return t; // Linear: perfectly constant speed, no ease-in or ease-out
}

// ─── Arc-length helpers ───────────────────────────────────────────────────────
// Waypoints along the spiral haul road are NOT evenly spaced in real distance
// (tight arcs deep in the pit vs. long rim-to-dump runs), so interpolating by
// raw waypoint index made vehicles crawl on some segments and jump hundreds of
// metres on others. Mirrors backend/app/services/terrain_service.py.
function segmentLengthM(a: WP, b: WP): number {
  const dlat = (b.lat - a.lat) * 111_000;
  const dlon = (b.lon - a.lon) * 83_000;
  const dalt = b.alt - a.alt;
  return Math.sqrt(dlat * dlat + dlon * dlon + dalt * dalt);
}

function cumulativeDistances(waypoints: WP[]): number[] {
  const cum = [0];
  for (let i = 1; i < waypoints.length; i++) {
    cum.push(cum[i - 1] + segmentLengthM(waypoints[i - 1], waypoints[i]));
  }
  return cum;
}

interface Map3DProps { showcaseMode?: boolean; }

export default function Map3D({ showcaseMode = false }: Map3DProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const animRef   = useRef<number>(0);
  const tickRef   = useRef<number>(0);
  const camRef    = useRef({ rotation: -30, pitch: 58, zoom: 1.0, panX: 0, panY: 0 });
  const dragging  = useRef(false);
  const rightDrag = useRef(false);
  const lastMouse = useRef({ x: 0, y: 0 });
  const hasInteracted = useRef(false);

  // Smooth interpolation state — updated on each server response
  const interpMap = useRef<Map<number, InterpEntry>>(new Map());

  const [terrain,    setTerrain]    = useState<TerrainStep[]>([]);
  const [vehicles,   setVehicles]   = useState<Vehicle[]>([]);
  const [excavators, setExcavators] = useState<Excavator[]>([]);
  const [dumpPoints, setDumpPoints] = useState<DumpPoint[]>([]);
  const [hovered,    setHovered]    = useState<{type:string;data:any;x:number;y:number}|null>(null);
  const [autoRotate, setAutoRotate] = useState(showcaseMode);
  const [showRoutes, setShowRoutes] = useState(true);
  const [showLabels, setShowLabels] = useState(true);

  // ── When vehicles update: set new interpolation targets ──────────────────
  useEffect(() => {
    const now = Date.now();
    vehicles.forEach(v => {
      const prev = interpMap.current.get(v.vehicle_id);
      const currentStatus = v.status;
      
      let pathChanged = false;
      if (prev && prev.path && v.path) {
        if (prev.path.length !== v.path.length) pathChanged = true;
        else if (prev.path[0].lat !== v.path[0].lat || prev.path[0].lon !== v.path[0].lon) pathChanged = true;
      } else if (!prev || (!prev.path && v.path)) {
        pathChanged = true;
      }

      let curProg = v.path_progress || 0;
      let curLat = v.latitude, curLon = v.longitude, curAlt = v.altitude_m;
      
      if (prev && !pathChanged) {
        const t = Math.min(1, (now - prev.startMs) / prev.durationMs);
        if (prev.path && prev.path.length > 0) {
            curProg = prev.fromProgress + (prev.toProgress - prev.fromProgress) * t;
        } else {
            curLat = prev.fromLat + (prev.toLat - prev.fromLat) * t;
            curLon = prev.fromLon + (prev.toLon - prev.fromLon) * t;
            curAlt = prev.fromAlt + (prev.toAlt - prev.fromAlt) * t;
        }
      }
      
      let duration = POLL_MS;
      if (prev) {
        // Measure exact time elapsed between server updates with safeguard clamping
        duration = Math.max(POLL_MS * 0.8, Math.min(POLL_MS * 3.0, now - prev.startMs));
      }

      // Only recompute cumulative distances when the path actually changed —
      // avoids ~75 sqrt ops/vehicle/frame for a value that's static within a leg.
      const pathCum = pathChanged || !prev?.pathCum
        ? (v.path && v.path.length > 0 ? cumulativeDistances(v.path) : undefined)
        : prev.pathCum;

      interpMap.current.set(v.vehicle_id, {
        fromProgress: curProg, toProgress: v.path_progress || 0,
        path: v.path || [],
        pathCum,
        fromLat: curLat, fromLon: curLon, fromAlt: curAlt,
        toLat: v.latitude, toLon: v.longitude, toAlt: v.altitude_m,
        startMs: now, durationMs: duration,
        status: currentStatus, speed: v.speed_kmh,
      });
    });
  }, [vehicles]);

  // ── Fetch static data once ─────────────────────────────────────────────────
  useEffect(() => {
    apiFetch("/gps/terrain").then(r => r.json())
      .then(d => setTerrain(d.terrain || [])).catch(() => {});
  }, []);

  // ── Auto-fit zoom so the pit fills the canvas instead of looking tiny ──────
  // The base scale (0.055 px/m) was tuned for a small pit; the real Muruntov
  // rim is ~1.3–1.6km radius, so at zoom=1 it only occupies a small fraction
  // of the canvas. Fit the zoom to the actual rim size and canvas dimensions.
  const autoFitZoom = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas || terrain.length === 0) return;
    const dpr = window.devicePixelRatio || 1;
    const W = canvas.width  / dpr;
    const H = canvas.height / dpr;
    if (W <= 0 || H <= 0) return;

    const rim = terrain.reduce((a, b) => (a.step < b.step ? a : b));
    let maxR = 0;
    rim.polygon.forEach(([lon, lat]) => {
      const dLat = (lat - CENTER_LAT) * 111_000;
      const dLon = (lon - CENTER_LON) *  83_000;
      const r = Math.hypot(dLat, dLon);
      if (r > maxR) maxR = r;
    });
    if (maxR <= 0) return;

    const BASE_S    = 0.055;
    const targetPx  = Math.min(W, H) * 0.42; // rim radius ≈ 42% of the shorter side
    const zoom      = targetPx / (maxR * BASE_S);
    camRef.current.zoom = Math.max(0.2, Math.min(6, zoom));
  }, [terrain]);

  // Fit once terrain data is in, and again on canvas resize — but only until
  // the user has manually zoomed/dragged, so we never fight their input.
  useEffect(() => {
    if (!hasInteracted.current) autoFitZoom();
  }, [terrain, autoFitZoom]);

  // ── Poll live data ─────────────────────────────────────────────────────────
  useEffect(() => {
    const load = () => Promise.all([
      apiFetch("/gps/positions").then(r => r.json()).catch(() => null),
      apiFetch("/gps/excavators").then(r => r.json()).catch(() => null),
      apiFetch("/gps/dump_points").then(r => r.json()).catch(() => null),
    ]).then(([pos, exc, dp]) => {
      if (pos?.positions)  setVehicles(pos.positions);
      if (exc?.excavators) setExcavators(exc.excavators);
      if (dp?.dump_points) setDumpPoints(dp.dump_points);
    });
    load();
    const id = setInterval(load, POLL_MS);
    return () => clearInterval(id);
  }, []);

  // ── Projection ─────────────────────────────────────────────────────────────
  const project = useCallback((lat: number, lon: number, altM: number, W: number, H: number) => {
    const cam   = camRef.current;
    const dLat  = (lat - CENTER_LAT) * 111_000;
    const dLon  = (lon - CENTER_LON) *  83_000;
    const rad   = (cam.rotation * Math.PI) / 180;
    const rx    =  dLon * Math.cos(rad) - dLat * Math.sin(rad);
    const ry    =  dLon * Math.sin(rad) + dLat * Math.cos(rad);
    const cosP  = Math.cos((cam.pitch  * Math.PI) / 180);
    const sinP  = Math.sin((cam.pitch  * Math.PI) / 180);
    const projY = ry * cosP + altM * sinP;
    const S     = 0.055 * cam.zoom;
    return { sx: W/2 + cam.panX + rx * S, sy: H/2 + cam.panY - projY * S };
  }, []);

  // ── Draw ───────────────────────────────────────────────────────────────────
  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const dpr = window.devicePixelRatio || 1;
    const W   = canvas.width  / dpr;
    const H   = canvas.height / dpr;
    const now = Date.now();

    tickRef.current += 0.033;
    if (autoRotate) camRef.current.rotation = (camRef.current.rotation + 0.15) % 360;

    // Background
    const bg = ctx.createLinearGradient(0, 0, 0, H);
    bg.addColorStop(0, "#0a1628");
    bg.addColorStop(1, "#050a12");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    const proj = (lat: number, lon: number, alt: number) => project(lat, lon, alt, W, H);
    const projPoly = (poly: [number, number][], alt: number) =>
      poly.map(([lon, lat]) => proj(lat, lon, alt));

    // ── Terrain ────────────────────────────────────────────────────────────
    const sorted = [...terrain].sort((a, b) => a.step - b.step);

    // Draw rings (evenodd) from innermost outward
    for (let i = sorted.length - 2; i >= 0; i--) {
      const outer    = sorted[i];
      const inner    = sorted[i + 1];
      const outerPts = projPoly(outer.polygon, outer.elevation);
      const innerPts = projPoly(inner.polygon, inner.elevation);
      if (!outerPts.length || !innerPts.length) continue;

      const [r,g,b] = BENCH_FLOOR[Math.min(outer.step, BENCH_FLOOR.length-1)];
      ctx.beginPath();
      outerPts.forEach((p, k) => k === 0 ? ctx.moveTo(p.sx, p.sy) : ctx.lineTo(p.sx, p.sy));
      ctx.closePath();
      const rev = [...innerPts].reverse();
      ctx.moveTo(rev[0].sx, rev[0].sy);
      rev.slice(1).forEach(p => ctx.lineTo(p.sx, p.sy));
      ctx.closePath();
      ctx.fillStyle = `rgb(${r},${g},${b})`;
      ctx.fill("evenodd");
    }

    // Deepest bench floor
    if (sorted.length > 0) {
      const d = sorted[sorted.length - 1];
      const pts = projPoly(d.polygon, d.elevation);
      if (pts.length) {
        ctx.beginPath();
        pts.forEach((p, k) => k === 0 ? ctx.moveTo(p.sx, p.sy) : ctx.lineTo(p.sx, p.sy));
        ctx.closePath();
        const [r,g,b] = BENCH_FLOOR[Math.min(d.step, BENCH_FLOOR.length-1)];
        ctx.fillStyle = `rgb(${r},${g},${b})`;
        ctx.fill();
      }
    }

    // Bench walls
    for (let i = 0; i < sorted.length - 1; i++) {
      const lo = sorted[i], hi = sorted[i+1];
      const pLo = projPoly(lo.polygon, lo.elevation);
      const pHi = projPoly(hi.polygon, hi.elevation);
      if (!pLo.length || !pHi.length) continue;
      const [wr,wg,wb] = BENCH_WALL[Math.min(lo.step, BENCH_WALL.length-1)];
      const n   = Math.min(pLo.length, pHi.length);
      const gap = Math.max(1, Math.floor(n / 48));
      for (let j = 0; j < n; j += gap) {
        const j2  = (j + gap) % n;
        const midY = (pLo[j].sy + pLo[j2].sy + pHi[j].sy + pHi[j2].sy) / 4;
        const b2   = midY < H/2 ? 1.18 : 0.82;
        ctx.beginPath();
        ctx.moveTo(pLo[j].sx, pLo[j].sy);
        ctx.lineTo(pLo[j2].sx, pLo[j2].sy);
        ctx.lineTo(pHi[j2].sx, pHi[j2].sy);
        ctx.lineTo(pHi[j].sx, pHi[j].sy);
        ctx.closePath();
        ctx.fillStyle = `rgb(${Math.min(255,Math.round(wr*b2))},${Math.min(255,Math.round(wg*b2))},${Math.min(255,Math.round(wb*b2))})`;
        ctx.fill();
      }
      // Bench crest highlight
      ctx.beginPath();
      pLo.forEach((p,k) => k===0 ? ctx.moveTo(p.sx,p.sy) : ctx.lineTo(p.sx,p.sy));
      ctx.closePath();
      ctx.strokeStyle = "rgba(255,240,190,0.22)";
      ctx.lineWidth = 0.9;
      ctx.stroke();
    }

    // Pit rim
    if (sorted.length) {
      const rim = sorted[0];
      const pts = projPoly(rim.polygon, rim.elevation);
      ctx.beginPath();
      pts.forEach((p,k) => k===0 ? ctx.moveTo(p.sx,p.sy) : ctx.lineTo(p.sx,p.sy));
      ctx.closePath();
      ctx.strokeStyle = "rgba(255,245,200,0.45)";
      ctx.lineWidth = 2;
      ctx.stroke();
    }

    // ── Route paths ─────────────────────────────────────────────────────
    if (showRoutes) {
      vehicles.forEach(v => {
        if (!v.path || v.path.length === 0) return;
        const dash = v.status === "empty" ? [3, 11] : [5, 9];
        const color = v.status === "empty" ? "rgba(96,165,250,0.30)" : "rgba(245,158,11,0.35)";
        
        ctx.setLineDash(dash);
        ctx.lineWidth   = 1.0;
        ctx.strokeStyle = color;
        ctx.beginPath();
        v.path.forEach((wp, k) => {
          const { sx, sy } = proj(wp.lat, wp.lon, wp.alt);
          k === 0 ? ctx.moveTo(sx, sy) : ctx.lineTo(sx, sy);
        });
        ctx.stroke();
        ctx.setLineDash([]);
      });
    }

    // ── Helpers ────────────────────────────────────────────────────────
    const glow = (sx: number, sy: number, r: number, hex: string) => {
      const g = ctx.createRadialGradient(sx, sy, 0, sx, sy, r * 3);
      g.addColorStop(0, hex + "55");
      g.addColorStop(1, hex + "00");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(sx, sy, r * 3, 0, Math.PI * 2);
      ctx.fill();
    };

    const drawLabel = (sx: number, sy: number, text: string, color: string) => {
      if (!showLabels) return;
      ctx.font = "9px 'Courier New',monospace";
      const tw  = ctx.measureText(text).width + 8;
      ctx.fillStyle = "rgba(4,8,20,0.82)";
      ctx.beginPath();
      ctx.roundRect(sx - tw/2, sy - 31, tw, 14, 3);
      ctx.fill();
      ctx.fillStyle    = color;
      ctx.textAlign    = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(text, sx, sy - 24);
    };

    // ── Dump points ─────────────────────────────────────────────────────
    const dumpHits: {sx:number;sy:number;d:DumpPoint}[] = [];
    dumpPoints.forEach(dp => {
      const { sx, sy } = proj(dp.latitude, dp.longitude, dp.altitude_m);
      const hov = hovered?.type === "dump" && hovered.data.id === dp.id;
      const r   = hov ? 14 : 11;
      glow(sx, sy, r, "#a78bfa");
      ctx.beginPath();
      for (let i = 0; i < 6; i++) {
        const a = (Math.PI/3)*i - Math.PI/6;
        i === 0 ? ctx.moveTo(sx+r*Math.cos(a), sy+r*Math.sin(a))
                : ctx.lineTo(sx+r*Math.cos(a), sy+r*Math.sin(a));
      }
      ctx.closePath();
      ctx.fillStyle   = hov ? "#7c3aed" : "#6d28d9";
      ctx.fill();
      ctx.strokeStyle = "rgba(255,255,255,0.7)";
      ctx.lineWidth   = 1.5;
      ctx.stroke();
      ctx.font = `${r}px sans-serif`;
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText("📦", sx, sy);
      drawLabel(sx, sy, dp.name, "#c4b5fd");
      dumpHits.push({ sx, sy, d: dp });
    });

    // ── Excavators ──────────────────────────────────────────────────────
    const excHits: {sx:number;sy:number;e:Excavator}[] = [];
    excavators.forEach(ex => {
      const { sx, sy } = proj(ex.latitude, ex.longitude, ex.altitude_m);
      const hov    = hovered?.type === "excavator" && hovered.data.id === ex.id;
      const r      = hov ? 14 : 11;
      const active = ex.status === "working";
      glow(sx, sy, r, active ? "#fbbf24" : "#6b7280");
      ctx.beginPath();
      ctx.moveTo(sx,     sy - r);
      ctx.lineTo(sx + r, sy    );
      ctx.lineTo(sx,     sy + r);
      ctx.lineTo(sx - r, sy    );
      ctx.closePath();
      ctx.fillStyle   = active ? "#f59e0b" : "#4b5563";
      ctx.fill();
      ctx.strokeStyle = "rgba(255,255,255,0.85)";
      ctx.lineWidth   = 1.5; ctx.stroke();
      ctx.font = `${r-1}px sans-serif`;
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText("⛏", sx, sy);
      drawLabel(sx, sy, ex.name, "#fde68a");
      excHits.push({ sx, sy, e: ex });
    });

    // ── Vehicles with Decoupled Path Interpolation ──────────────────────────────
    const vehHits: {sx:number;sy:number;v:Vehicle;iLat:number;iLon:number;iAlt:number}[] = [];
    
    // Path interpolator helper — by real cumulative distance, not waypoint index
    // (see cumulativeDistances() above for why index-based broke movement).
    const interpolateWP = (waypoints: WP[], progress: number, cumulative?: number[]): WP => {
      if (!waypoints || waypoints.length === 0) return { lat: 0, lon: 0, alt: 0 };
      if (progress <= 0) return waypoints[0];
      if (progress >= 1) return waypoints[waypoints.length - 1];

      const cum = cumulative || cumulativeDistances(waypoints);
      const total = cum[cum.length - 1];
      if (total <= 0) return waypoints[0];

      const target = progress * total;
      let lo = 0, hi = waypoints.length - 1;
      while (lo < hi - 1) {
        const mid = (lo + hi) >> 1;
        if (cum[mid] <= target) lo = mid; else hi = mid;
      }
      const a = waypoints[lo];
      const b = waypoints[hi];
      const segLen = cum[hi] - cum[lo];
      const frac = segLen > 0 ? (target - cum[lo]) / segLen : 0;
      return {
        lat: a.lat + (b.lat - a.lat) * frac,
        lon: a.lon + (b.lon - a.lon) * frac,
        alt: a.alt + (b.alt - a.alt) * frac,
      };
    };

    vehicles.forEach(v => {
      const entry = interpMap.current.get(v.vehicle_id);
      let iLat = v.latitude, iLon = v.longitude, iAlt = v.altitude_m;
      
      if (entry) {
        const elapsed = now - entry.startMs;
        // Allow up to 1.15 extrapolation to prevent freezes during minor poll jitter
        const clampT = Math.max(0, Math.min(1.15, elapsed / entry.durationMs));
        
        if (entry.path && entry.path.length > 0) {
            const p = entry.fromProgress + (entry.toProgress - entry.fromProgress) * clampT;
            const wp = interpolateWP(entry.path, p, entry.pathCum);
            iLat = wp.lat; iLon = wp.lon; iAlt = wp.alt;
        } else {
            iLat = entry.fromLat + (entry.toLat - entry.fromLat) * clampT;
            iLon = entry.fromLon + (entry.toLon - entry.fromLon) * clampT;
            iAlt = entry.fromAlt + (entry.toAlt - entry.fromAlt) * clampT;
        }
      }

      const { sx, sy } = proj(iLat, iLon, iAlt);
      const hov        = hovered?.type === "vehicle" && hovered.data.vehicle_id === v.vehicle_id;
      const r          = hov ? 13 : 10;
      const color      = STATUS_COLOR[entry?.status || v.status] || "#94a3b8";
      const moving     = (entry?.speed ?? v.speed_kmh) > 5;

      // Animated pulse rings (only while moving)
      if (moving) {
        const t2 = tickRef.current;
        for (let ring = 0; ring < 2; ring++) {
          const phase = (t2 * 3.5 + v.vehicle_id * 0.7 + ring * 0.5) % (Math.PI * 2);
          const pv    = (Math.sin(phase) * 0.5 + 0.5);
          const ringR = r * (1.5 + ring * 0.7 + pv * 0.6);
          const alpha = Math.round((1 - pv) * 70).toString(16).padStart(2, "0");
          ctx.beginPath();
          ctx.arc(sx, sy, ringR, 0, Math.PI * 2);
          ctx.strokeStyle = color + alpha;
          ctx.lineWidth   = 1.1;
          ctx.stroke();
        }
      }

      glow(sx, sy, r, color);

      ctx.beginPath();
      ctx.arc(sx, sy, r, 0, Math.PI * 2);
      ctx.fillStyle   = color;
      ctx.fill();
      ctx.strokeStyle = "rgba(255,255,255,0.92)";
      ctx.lineWidth   = 2; ctx.stroke();

      // Inner dot
      ctx.beginPath();
      ctx.arc(sx, sy, r * 0.34, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(0,0,0,0.55)";
      ctx.fill();

      drawLabel(sx, sy, v.plate, "#e2e8f0");
      vehHits.push({ sx, sy, v, iLat, iLon, iAlt });
    });

    (canvas as any).__hit = { vehHits, excHits, dumpHits };
  }, [terrain, vehicles, excavators, dumpPoints, hovered,
      autoRotate, showRoutes, showLabels, project]);

  // ── 60fps loop ─────────────────────────────────────────────────────────────
  useEffect(() => {
    const loop = () => { draw(); animRef.current = requestAnimationFrame(loop); };
    animRef.current = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(animRef.current);
  }, [draw]);

  // ── DPI-aware resize ───────────────────────────────────────────────────────
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const resize = () => {
      const dpr  = window.devicePixelRatio || 1;
      const rect = canvas.getBoundingClientRect();
      canvas.width  = Math.round(rect.width  * dpr);
      canvas.height = Math.round(rect.height * dpr);
      const ctx = canvas.getContext("2d");
      if (ctx) ctx.scale(dpr, dpr);
      if (!hasInteracted.current) autoFitZoom();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(canvas);
    resize();
    return () => ro.disconnect();
  }, [autoFitZoom]);

  // ── Mouse ──────────────────────────────────────────────────────────────────
  const onDown = (e: React.MouseEvent) => {
    dragging.current  = true;
    rightDrag.current = e.button === 2;
    lastMouse.current = { x: e.clientX, y: e.clientY };
    hasInteracted.current = true;
    setAutoRotate(false);
  };
  const onMove = (e: React.MouseEvent) => {
    const dx = e.clientX - lastMouse.current.x;
    const dy = e.clientY - lastMouse.current.y;
    if (dragging.current) {
      if (rightDrag.current) {
        camRef.current.pitch    = Math.max(5, Math.min(88, camRef.current.pitch    + dy * 0.35));
        camRef.current.rotation = (camRef.current.rotation + dx * 0.35) % 360;
      } else {
        camRef.current.panX += dx;
        camRef.current.panY += dy;
      }
      lastMouse.current = { x: e.clientX, y: e.clientY };
    }

    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;
    const hit = (canvas as any).__hit;
    if (!hit) return;
    const R = 18;
    let found: any = null;
    for (const { sx, sy, v, iLat, iLon, iAlt } of hit.vehHits || []) {
      if (Math.hypot(sx-mx, sy-my) < R) {
        found = { type:"vehicle", data: { ...v, latitude: iLat, longitude: iLon, altitude_m: iAlt },
                  x: e.clientX, y: e.clientY };
        break;
      }
    }
    if (!found) for (const { sx, sy, e: ex } of hit.excHits || []) {
      if (Math.hypot(sx-mx, sy-my) < R) { found = { type:"excavator", data:ex, x:e.clientX, y:e.clientY }; break; }
    }
    if (!found) for (const { sx, sy, d } of hit.dumpHits || []) {
      if (Math.hypot(sx-mx, sy-my) < R) { found = { type:"dump", data:d, x:e.clientX, y:e.clientY }; break; }
    }
    setHovered(found);
  };
  const onUp    = () => { dragging.current = false; };
  const onWheel = (e: React.WheelEvent) => {
    hasInteracted.current = true;
    camRef.current.zoom = Math.max(0.2, Math.min(6, camRef.current.zoom - e.deltaY * 0.0008));
  };
  const resetCam = () => {
    const c = camRef.current;
    c.panX = 0; c.panY = 0; c.rotation = -30; c.pitch = 58;
    hasInteracted.current = false;
    autoFitZoom();
  };

  return (
    <div className="relative w-full h-full select-none">
      {/* Canvas */}
      <canvas
        ref={canvasRef}
        className="w-full h-full rounded-xl cursor-grab active:cursor-grabbing"
        style={{ imageRendering: "crisp-edges" }}
        onMouseDown={onDown} onMouseMove={onMove} onMouseUp={onUp}
        onMouseLeave={onUp} onWheel={onWheel}
        onContextMenu={e => e.preventDefault()}
      />

      {/* Legend */}
      <div className="absolute top-4 left-4 bg-[#060e1e]/90 border border-slate-700/60 rounded-xl p-4 backdrop-blur text-xs space-y-3 pointer-events-none w-54">
        <div>
          <p className="text-slate-400 font-semibold uppercase tracking-wider text-[10px] mb-2">Yuk mashinalar holati</p>
          {[
            { s:"loading", label:"Yuk ortilmoqda / tushirilmoqda" },
            { s:"full",    label:"Yuk bilan to'la (safarda)" },
            { s:"empty",   label:"Bo'sh (qaytmoqda)" },
          ].map(({ s, label }) => (
            <div key={s} className="flex items-center gap-2 mb-1.5">
              <div className="w-3 h-3 rounded-full border-2 border-white/30 flex-shrink-0"
                   style={{ background: STATUS_COLOR[s] }} />
              <span className="text-slate-300 leading-tight text-[10px]">{label}</span>
            </div>
          ))}
        </div>
        <div className="border-t border-slate-800 pt-2">
          <div className="flex items-center gap-2 mb-1.5">⛏ <span className="text-slate-300">Ekskavator (faol/dam)</span></div>
          <div className="flex items-center gap-2 mb-2">📦 <span className="text-slate-300">To'kish punkti</span></div>
          <div className="flex items-center gap-2 mb-1">
            <div className="w-6 border-t-2 border-dashed border-amber-400/50" />
            <span className="text-slate-400 text-[10px]">Borayotgan yo'l</span>
          </div>
          <div className="flex items-center gap-2">
            <div className="w-6 border-t-2 border-dashed border-blue-400/50" />
            <span className="text-slate-400 text-[10px]">Qaytish yo'li</span>
          </div>
        </div>
        <p className="text-slate-600 text-[9px] border-t border-slate-800 pt-2 leading-snug">
          60 fps silliq interpolatsiya · Holat faqat<br/>
          ekskavator yoki to'kish joyida o'zgaradi
        </p>
      </div>

      {/* Controls */}
      <div className="absolute top-4 right-4 flex flex-col gap-2 w-40">
        <button onClick={() => setAutoRotate(v => !v)}
          className={`px-3 py-2 rounded-lg text-xs font-medium border transition-all
            ${autoRotate ? "bg-blue-600 border-blue-500 text-white" : "bg-slate-800/80 border-slate-700 text-slate-300 hover:bg-slate-700"}`}
        >{autoRotate ? "⏹ To'xtat" : "▶ Auto-aylantirish"}</button>
        <button onClick={() => setShowRoutes(v => !v)}
          className="px-3 py-2 rounded-lg text-xs font-medium border bg-slate-800/80 border-slate-700 text-slate-300 hover:bg-slate-700 transition-all"
        >{showRoutes ? "🛣 Yo'llar o'ch" : "🛣 Yo'llar yoq"}</button>
        <button onClick={() => setShowLabels(v => !v)}
          className="px-3 py-2 rounded-lg text-xs font-medium border bg-slate-800/80 border-slate-700 text-slate-300 hover:bg-slate-700 transition-all"
        >{showLabels ? "🏷 Teglarsiz" : "🏷 Teglar"}</button>
        <button onClick={resetCam}
          className="px-3 py-2 rounded-lg text-xs font-medium border bg-slate-800/80 border-slate-700 text-slate-300 hover:bg-slate-700 transition-all"
        >🎯 Markazga</button>
        <div className="flex gap-1">
          <button onClick={() => { hasInteracted.current = true; camRef.current.zoom = Math.min(6, camRef.current.zoom + 0.3); }}
            className="flex-1 py-1.5 rounded-lg text-sm font-bold bg-slate-800/80 border border-slate-700 text-slate-300 hover:bg-slate-700">+</button>
          <button onClick={() => { hasInteracted.current = true; camRef.current.zoom = Math.max(0.2, camRef.current.zoom - 0.3); }}
            className="flex-1 py-1.5 rounded-lg text-sm font-bold bg-slate-800/80 border border-slate-700 text-slate-300 hover:bg-slate-700">-</button>
        </div>
        <div className="bg-slate-800/80 border border-slate-700 rounded-lg px-2 py-2">
          <div className="text-[10px] text-slate-400 mb-1">Ko'rish burchagi</div>
          <input type="range" min={5} max={88} defaultValue={58} className="w-full accent-blue-500"
            onChange={e => { camRef.current.pitch = +e.target.value; }} />
        </div>
      </div>

      {/* Stats */}
      <div className="absolute bottom-4 left-4 flex gap-2 flex-wrap">
        {[
          { label:"Mashinalar",        val: vehicles.length,   color:"#60a5fa" },
          { label:"Ekskavatorlar",     val: excavators.length, color:"#fbbf24" },
          { label:"To'kish punktlari", val: dumpPoints.length, color:"#a78bfa" },
          { label:"Yuklangan",
            val: vehicles.filter(v => v.status === "full").length,
            color:"#34d399" },
        ].map(({ label, val, color }) => (
          <div key={label} className="bg-[#060e1e]/85 border border-slate-700/60 rounded-lg px-3 py-1.5 text-xs backdrop-blur">
            <span className="text-slate-400">{label}: </span>
            <span className="font-bold" style={{ color }}>{val}</span>
          </div>
        ))}
      </div>

      {/* Hint */}
      <div className="absolute bottom-4 right-4 text-[10px] text-slate-600 bg-[#060e1e]/60 px-3 py-2 rounded leading-relaxed">
        🖱 Chap: ko'chirish · O'ng: aylantirish · Scroll: zoom
      </div>

      {/* Tooltip */}
      {hovered && (
        <div className="fixed z-50 bg-[#060e1e]/98 border border-slate-600/80 rounded-xl p-3 text-xs text-slate-200 shadow-2xl backdrop-blur pointer-events-none min-w-[200px]"
          style={{ left: hovered.x + 14, top: hovered.y + 14 }}>
          {hovered.type === "vehicle" && (
            <>
              <div className="font-bold text-white text-sm mb-2 flex items-center gap-2">
                <div className="w-3 h-3 rounded-full"
                     style={{ background: STATUS_COLOR[hovered.data.status] }} />
                🚛 {hovered.data.plate}
              </div>
              <div className="grid grid-cols-2 gap-x-4 gap-y-1">
                <span className="text-slate-400">Holat:</span>
                <span style={{ color: STATUS_COLOR[hovered.data.status] }} className="font-semibold">
                  {STATUS_LABEL[hovered.data.status] || hovered.data.status}
                </span>
                <span className="text-slate-400">Tezlik:</span>
                <span className="font-mono">{Math.round(hovered.data.speed_kmh / DEMO_SPEED_COMPRESSION)} km/soat</span>
                <span className="text-slate-400">Chuqurlik:</span>
                <span className="font-mono text-red-400">{Math.abs(Math.round(hovered.data.altitude_m))} m</span>
                <span className="text-slate-400">Geofence:</span>
                <span className={hovered.data.geofence_ok ? "text-green-400" : "text-red-400"}>
                  {hovered.data.geofence_ok ? "Xavfsiz" : "Buzilgan"}
                </span>
              </div>
            </>
          )}
          {hovered.type === "excavator" && (
            <>
              <div className="font-bold text-white text-sm mb-2">⛏ {hovered.data.name}</div>
              <div className="grid grid-cols-2 gap-x-4 gap-y-1">
                <span className="text-slate-400">Holat:</span>
                <span className={hovered.data.status === "working" ? "text-amber-400" : "text-slate-400"}>
                  {hovered.data.status === "working" ? "Ishlayapti" : "Dam olmoqda"}
                </span>
                <span className="text-slate-400">Chuqurlik:</span>
                <span className="font-mono text-red-400">{Math.abs(Math.round(hovered.data.altitude_m))} m</span>
                <span className="text-slate-400">Kovshlar:</span>
                <span className="font-mono">{hovered.data.bucket_count} ta</span>
              </div>
            </>
          )}
          {hovered.type === "dump" && (
            <>
              <div className="font-bold text-white text-sm mb-2">📦 {hovered.data.name}</div>
              <div className="grid grid-cols-2 gap-x-4 gap-y-1">
                <span className="text-slate-400">Qabul qilingan:</span>
                <span className="font-mono text-purple-400">{Number(hovered.data.total_received_m3).toFixed(0)} m³</span>
                <span className="text-slate-400">Balandlik:</span>
                <span className="font-mono">Yer usti (0 m)</span>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
