// LCD geometry is integral. Snap distances are measured in displayed CSS pixels.
globalThis.L99Alignment = (() => {
  const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
  const TOLERANCE = 5;

  function axis(start, size, limit, minSize, delta, edge, scale) {
    let base = start, low = 0, high = limit - size;
    if (edge === "start") high = start + size - minSize;
    if (edge === "end") {
      base = start + size;
      low = start + minSize;
      high = limit;
    }
    return {start, size, limit, edge, low, high, raw: clamp(base + delta, low, high),
      tolerance: delta === 0 ? 0 : TOLERANCE / scale};
  }

  function interval(axis, at) {
    if (axis.edge === "start") return [at, axis.start + axis.size - at];
    if (axis.edge === "end") return [axis.start, at - axis.start];
    return [at, axis.size];
  }

  function anchors(start, size) {
    return [start, start + size / 2, start + size];
  }

  function closer(a, b) {
    if (!a) return b;
    if (!b) return a;
    if (a.distance !== b.distance) return a.distance < b.distance ? a : b;
    if (a.rank !== b.rank) return a.rank < b.rank ? a : b;
    // The lower coordinate breaks remaining ties independently of layer order.
    if (a.at !== b.at) return a.at < b.at ? a : b;
    return (a.line ?? 0) <= (b.line ?? 0) ? a : b;
  }

  function alignment(axis, peers) {
    let best;
    const offsets = axis.edge ? [0] : anchors(0, axis.size);
    function compare(targets, screen) {
      for (const [from, offset] of offsets.entries()) {
        for (const [to, line] of targets.entries()) {
          // On moves, compare centers to centers and edges to either edge.
          // A resize handle may also meet a center line.
          if (!axis.edge && (from === 1) !== (to === 1)) continue;
          const ideal = line - offset;
          const distance = Math.abs(ideal - axis.raw);
          if (ideal < axis.low || ideal > axis.high || distance > axis.tolerance) continue;
          const rank = screen ? 0 : from === to ? 1 : 2;
          best = closer(best, {at: Math.round(ideal), line, distance, rank});
        }
      }
    }
    compare(anchors(0, axis.limit), true);
    for (const p of peers) compare(anchors(p.start, p.size), false);
    return best;
  }

  function overlap(start, size, other, extent) {
    return Math.min(start + size, other + extent) - Math.max(start, other);
  }

  function spacing(axis, cross, peers) {
    let before, after;
    for (const p of peers) {
      if (overlap(cross[0], cross[1], p.cross, p.extent) <= 0) continue;
      const end = p.start + p.size;
      if (end <= axis.raw) {
        if (!before || end > before.start + before.size ||
            (end === before.start + before.size && p.cross < before.cross)) before = p;
      } else if (p.start >= axis.raw + axis.size) {
        if (!after || p.start < after.start || (p.start === after.start && p.cross < after.cross)) after = p;
      } else return; // A widget already occupies the space between these neighbors.
    }
    if (!before || !after) return;
    const left = before.start + before.size;
    const gap = (after.start - left - axis.size) / 2;
    const at = left + gap;
    const distance = Math.abs(at - axis.raw);
    if (gap <= 0 || !Number.isInteger(gap) || distance > axis.tolerance) return;
    return {at, distance, rank: 3, gap, before, after};
  }

  function guides(snap, cross, size, axis) {
    if (!snap) return [];
    if (snap.line !== undefined) return [{axis, position: snap.line}];
    const spans = [[snap.before, snap.at - snap.gap], [snap.after, snap.at + size]];
    return spans.map(([peer, start]) => {
      const low = Math.max(peer.cross, cross[0]);
      const high = Math.min(peer.cross + peer.extent, cross[0] + cross[1]);
      return {axis, gap: snap.gap, start, cross: (low + high) / 2};
    });
  }

  function placeWidget(origin, dx, dy, {corner = "", min = [1, 1], peers = [], scale = 1, bypass = false} = {}) {
    const x = axis(origin.x, origin.w, 320, min[0], dx, corner && (corner.includes("w") ? "start" : "end"), scale);
    const y = axis(origin.y, origin.h, 480, min[1], dy, corner && (corner.includes("n") ? "start" : "end"), scale);
    const bx = Math.round(x.raw), by = Math.round(y.raw);
    const rect = (xx, yy) => ({x: xx[0], y: yy[0], w: xx[1], h: yy[1]});
    if (bypass) return {rect: rect(interval(x, bx), interval(y, by)), guides: []};
    const xp = peers.map(p => ({start: p.x, size: p.w, cross: p.y, extent: p.h}));
    const yp = peers.map(p => ({start: p.y, size: p.h, cross: p.x, extent: p.w}));
    const xl = alignment(x, xp), yl = alignment(y, yp);
    let xs = xl, ys = yl;
    if (!corner) {
      xs = closer(xl, spacing(x, interval(y, yl?.at ?? by), xp));
      ys = closer(yl, spacing(y, interval(x, xl?.at ?? bx), yp));
      // Keep a gap only when the final position still shares that neighborhood.
      // Dropping one axis can change the neighboring rectangles on the other.
      for (let pass = 0; pass < 2 && (xs?.gap || ys?.gap); pass++) {
        if (xs?.gap) {
          const revised = spacing(x, interval(y, ys?.at ?? by), xp);
          xs = revised?.at === xs.at ? revised : xl;
        }
        if (ys?.gap) {
          const revised = spacing(y, interval(x, xs?.at ?? bx), yp);
          ys = revised?.at === ys.at ? revised : yl;
        }
      }
    }
    const xx = interval(x, xs?.at ?? bx), yy = interval(y, ys?.at ?? by);
    return {rect: rect(xx, yy), guides: [...guides(xs, yy, xx[1], "x"), ...guides(ys, xx, yy[1], "y")]};
  }

  return Object.freeze({placeWidget});
})();
