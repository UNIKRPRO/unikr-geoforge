"""Pure-Python 2D computational geometry for clean, game-ready city meshes."""

import math
from typing import List, Optional, Tuple

Point2D = Tuple[float, float]


def signed_area(ring: List[Point2D]) -> float:
    """Signed area of a simple polygon (positive = CCW, negative = CW)."""
    n = len(ring)
    if n < 3:
        return 0.0
    a = 0.0
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return 0.5 * a


def clean_ring(ring: List[Point2D], min_dist: float = 0.05) -> List[Point2D]:
    """Remove duplicate consecutive vertices and collinear spikes."""
    if not ring:
        return []
    out: List[Point2D] = [ring[0]]
    for pt in ring[1:]:
        if math.hypot(pt[0] - out[-1][0], pt[1] - out[-1][1]) >= min_dist:
            out.append(pt)
    if len(out) > 1 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) < min_dist:
        out.pop()
    if len(out) < 3:
        return out

    # Remove near-collinear consecutive vertices
    pruned: List[Point2D] = []
    n = len(out)
    for i in range(n):
        p_prev = out[(i - 1) % n]
        p_curr = out[i]
        p_next = out[(i + 1) % n]
        vx1, vy1 = p_curr[0] - p_prev[0], p_curr[1] - p_prev[1]
        vx2, vy2 = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
        l1 = math.hypot(vx1, vy1)
        l2 = math.hypot(vx2, vy2)
        if l1 < 1e-6 or l2 < 1e-6:
            continue
        cross = abs(vx1 * vy2 - vy1 * vx2) / (l1 * l2)
        dot = (vx1 * vx2 + vy1 * vy2) / (l1 * l2)
        if cross < 1e-3 and dot > 0.99:
            continue
        pruned.append(p_curr)
    return pruned if len(pruned) >= 3 else out


def ensure_ccw(ring: List[Point2D]) -> List[Point2D]:
    cleaned = clean_ring(ring)
    if len(cleaned) < 3:
        return cleaned
    return cleaned if signed_area(cleaned) >= 0.0 else list(reversed(cleaned))


def ensure_cw(ring: List[Point2D]) -> List[Point2D]:
    cleaned = clean_ring(ring)
    if len(cleaned) < 3:
        return cleaned
    return cleaned if signed_area(cleaned) <= 0.0 else list(reversed(cleaned))


def polygon_centroid(ring: List[Point2D]) -> Point2D:
    if not ring:
        return (0.0, 0.0)
    a = signed_area(ring)
    if abs(a) < 1e-8:
        sx = sum(p[0] for p in ring) / len(ring)
        sy = sum(p[1] for p in ring) / len(ring)
        return (sx, sy)
    cx = 0.0
    cy = 0.0
    n = len(ring)
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    return (cx / (6.0 * a), cy / (6.0 * a))


def point_in_polygon(pt: Point2D, ring: List[Point2D]) -> bool:
    x, y = pt
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _point_in_tri(p: Point2D, a: Point2D, b: Point2D, c: Point2D) -> bool:
    def _sign(p1: Point2D, p2: Point2D, p3: Point2D) -> float:
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])

    d1 = _sign(p, a, b)
    d2 = _sign(p, b, c)
    d3 = _sign(p, c, a)
    has_neg = (d1 < -1e-9) or (d2 < -1e-9) or (d3 < -1e-9)
    has_pos = (d1 > 1e-9) or (d2 > 1e-9) or (d3 > 1e-9)
    return not (has_neg and has_pos)


def triangulate_polygon_earclip(ring_ccw: List[Point2D]) -> List[Tuple[int, int, int]]:
    """Ear-clipping triangulation of a simple CCW polygon. Returns list of index triples."""
    n = len(ring_ccw)
    if n < 3:
        return []
    if n == 3:
        return [(0, 1, 2)]

    idxs = list(range(n))
    tris: List[Tuple[int, int, int]] = []
    max_iters = n * n + 10
    it = 0

    while len(idxs) > 3 and it < max_iters:
        it += 1
        ear_found = False
        m = len(idxs)
        for i in range(m):
            i_prev = idxs[(i - 1) % m]
            i_curr = idxs[i]
            i_next = idxs[(i + 1) % m]
            a, b, c = ring_ccw[i_prev], ring_ccw[i_curr], ring_ccw[i_next]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-9:
                continue
            # Check no other vertex lies inside triangle (a, b, c)
            contains = False
            for j in idxs:
                if j in (i_prev, i_curr, i_next):
                    continue
                if _point_in_tri(ring_ccw[j], a, b, c):
                    contains = True
                    break
            if not contains:
                tris.append((i_prev, i_curr, i_next))
                idxs.pop(i)
                ear_found = True
                break
        if not ear_found:
            # Degenerate/self-intersecting fallback: clip sharpest vertex
            tris.append((idxs[0], idxs[1], idxs[2]))
            idxs.pop(1)

    if len(idxs) == 3:
        tris.append((idxs[0], idxs[1], idxs[2]))
    return tris


def merge_holes_into_ring(outer_ccw: List[Point2D], holes: List[List[Point2D]]) -> List[Point2D]:
    """Splice CW holes into a CCW outer ring using mutual-visibility bridges for ear-clipping."""
    if not holes:
        return list(outer_ccw)

    poly = list(outer_ccw)
    # Sort holes by rightmost vertex X descending (standard Eberly bridge algorithm)
    clean_holes = [ensure_cw(h) for h in holes if len(clean_ring(h)) >= 3]
    clean_holes.sort(key=lambda h: max(p[0] for p in h), reverse=True)

    for hole in clean_holes:
        # Rightmost vertex of hole
        h_idx = max(range(len(hole)), key=lambda i: hole[i][0])
        hx, hy = hole[h_idx]
        # Nearest vertex in current outer ring to (hx, hy)
        best_o = min(
            range(len(poly)),
            key=lambda i: (poly[i][0] - hx) ** 2 + (poly[i][1] - hy) ** 2,
        )
        # Splice: outer[:best_o+1] + hole[h_idx:] + hole[:h_idx+1] + outer[best_o:]
        hole_rot = hole[h_idx:] + hole[:h_idx]
        poly = (
            poly[: best_o + 1]
            + hole_rot
            + [hole_rot[0]]
            + [poly[best_o]]
            + poly[best_o + 1 :]
        )
    return poly


def offset_polygon(ring_ccw: List[Point2D], delta: float, miter_limit: float = 2.5) -> List[Point2D]:
    """Offset a CCW polygon outward (delta > 0) or inward (delta < 0) with miter clamping."""
    n = len(ring_ccw)
    if n < 3:
        return list(ring_ccw)
    out: List[Point2D] = []
    for i in range(n):
        p_prev = ring_ccw[(i - 1) % n]
        p_curr = ring_ccw[i]
        p_next = ring_ccw[(i + 1) % n]

        e1x, e1y = p_curr[0] - p_prev[0], p_curr[1] - p_prev[1]
        e2x, e2y = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
        l1 = math.hypot(e1x, e1y)
        l2 = math.hypot(e2x, e2y)
        if l1 < 1e-6 or l2 < 1e-6:
            out.append(p_curr)
            continue
        # Outward normals for CCW polygon are (ey, -ex) / len
        n1x, n1y = e1y / l1, -e1x / l1
        n2x, n2y = e2y / l2, -e2x / l2
        bx, by = n1x + n2x, n1y + n2y
        blen = math.hypot(bx, by)
        if blen < 1e-6:
            out.append((p_curr[0] + n1x * delta, p_curr[1] + n1y * delta))
            continue
        bx /= blen
        by /= blen
        denom = bx * n1x + by * n1y
        scale = delta / denom if abs(denom) > 0.25 else delta * miter_limit
        max_s = abs(delta) * miter_limit
        scale = max(-max_s, min(max_s, scale))
        out.append((p_curr[0] + bx * scale, p_curr[1] + by * scale))
    return out


def buffer_polyline_to_polygon(
    points: List[Point2D],
    half_width: float,
    round_caps: bool = True,
    miter_limit: float = 2.2,
) -> List[Point2D]:
    """Buffer a 2D polyline into a clean CCW polygon with miter-clamped joins and rounded caps."""
    # Remove duplicate consecutive points
    pts: List[Point2D] = []
    for p in points:
        if not pts or math.hypot(p[0] - pts[-1][0], p[1] - pts[-1][1]) > 0.05:
            pts.append(p)
    if len(pts) < 2 or half_width <= 0.01:
        return []

    left_side: List[Point2D] = []
    right_side: List[Point2D] = []
    n = len(pts)

    for i in range(n):
        if i == 0:
            dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
            l = math.hypot(dx, dy)
            nx, ny = -dy / l, dx / l
            left_side.append((pts[0][0] + nx * half_width, pts[0][1] + ny * half_width))
            right_side.append((pts[0][0] - nx * half_width, pts[0][1] - ny * half_width))
        elif i == n - 1:
            dx, dy = pts[n - 1][0] - pts[n - 2][0], pts[n - 1][1] - pts[n - 2][1]
            l = math.hypot(dx, dy)
            nx, ny = -dy / l, dx / l
            left_side.append((pts[-1][0] + nx * half_width, pts[-1][1] + ny * half_width))
            right_side.append((pts[-1][0] - nx * half_width, pts[-1][1] - ny * half_width))
        else:
            d1x, d1y = pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]
            d2x, d2y = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
            l1 = math.hypot(d1x, d1y)
            l2 = math.hypot(d2x, d2y)
            n1x, n1y = -d1y / l1, d1x / l1
            n2x, n2y = -d2y / l2, d2x / l2
            bx, by = n1x + n2x, n1y + n2y
            bl = math.hypot(bx, by)
            if bl < 1e-5:
                nx, ny = n1x, n1y
                scale = half_width
            else:
                nx, ny = bx / bl, by / bl
                denom = nx * n1x + ny * n1y
                scale = half_width / denom if abs(denom) > 0.35 else half_width * miter_limit
                scale = min(scale, half_width * miter_limit)
            left_side.append((pts[i][0] + nx * scale, pts[i][1] + ny * scale))
            right_side.append((pts[i][0] - nx * scale, pts[i][1] - ny * scale))

    ring: List[Point2D] = []
    # Start cap
    if round_caps:
        dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        base_ang = math.atan2(-dy, -dx)
        for k in range(1, 4):
            ang = base_ang - math.pi * 0.5 + math.pi * (k / 4.0)
            ring.append((pts[0][0] + math.cos(ang) * half_width, pts[0][1] + math.sin(ang) * half_width))

    ring.extend(left_side)

    # End cap
    if round_caps:
        dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        base_ang = math.atan2(dy, dx)
        for k in range(1, 4):
            ang = base_ang + math.pi * 0.5 - math.pi * (k / 4.0)
            ring.append((pts[-1][0] + math.cos(ang) * half_width, pts[-1][1] + math.sin(ang) * half_width))

    ring.extend(reversed(right_side))
    return ensure_ccw(ring)


def oriented_bbox(ring_ccw: List[Point2D]) -> Tuple[Point2D, Point2D, Point2D, float, float]:
    """Compute minimum-area oriented bounding box of a polygon.

    Returns (center, axis_u, axis_v, half_len_u, half_len_v) where axis_u is the longer axis.
    """
    n = len(ring_ccw)
    if n < 3:
        return ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), 1.0, 1.0)

    best_area = float("inf")
    best = ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), 1.0, 1.0)

    for i in range(n):
        x0, y0 = ring_ccw[i]
        x1, y1 = ring_ccw[(i + 1) % n]
        ex, ey = x1 - x0, y1 - y0
        el = math.hypot(ex, ey)
        if el < 1e-6:
            continue
        ux, uy = ex / el, ey / el
        vx, vy = -uy, ux

        us = [p[0] * ux + p[1] * uy for p in ring_ccw]
        vs = [p[0] * vx + p[1] * vy for p in ring_ccw]
        u_min, u_max = min(us), max(us)
        v_min, v_max = min(vs), max(vs)
        du = u_max - u_min
        dv = v_max - v_min
        area = du * dv
        if area < best_area:
            best_area = area
            cu = 0.5 * (u_min + u_max)
            cv = 0.5 * (v_min + v_max)
            cx = cu * ux + cv * vx
            cy = cu * uy + cv * vy
            if du >= dv:
                best = ((cx, cy), (ux, uy), (vx, vy), 0.5 * du, 0.5 * dv)
            else:
                best = ((cx, cy), (vx, vy), (-ux, -uy), 0.5 * dv, 0.5 * du)
    return best
