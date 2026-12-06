"""Shared grid helpers for the world spec (schema: docs/world-spec.md).

Coordinates are [x, y] grid cells, y grows downward. Movement is 4-directional.
A cell is walkable if it is floor (inside an area, or a door cell) and no solid object covers it.
"""
from collections import deque

REQUIRED = ("grid", "areas", "doors", "objects", "spawn", "goal", "memory")
DIRS = {"w": (0, -1), "s": (0, 1), "a": (-1, 0), "d": (1, 0)}


def footprint(obj):
    x, y = obj["pos"]
    w, h = obj.get("size", [1, 1])
    return {(x + i, y + j) for i in range(w) for j in range(h)}


def area_cells(area):
    x, y, w, h = area["rect"]
    return {(x + i, y + j) for i in range(w) for j in range(h)}


def floor_cells(spec):
    cells = set()
    for a in spec["areas"]:
        cells |= area_cells(a)
    return cells | {tuple(d["pos"]) for d in spec["doors"]}


def solid_cells(spec, skip=()):
    cells = set()
    for o in spec["objects"]:
        if o.get("solid") and o["id"] not in skip:
            cells |= footprint(o)
    return cells


def walkable(spec):
    return floor_cells(spec) - solid_cells(spec)


def neighbours(cell):
    x, y = cell
    return [(x + dx, y + dy) for dx, dy in DIRS.values()]


def bfs(walk, start):
    """Return {cell: parent} for every walkable cell reachable from start."""
    if start not in walk:
        return {}
    parent, queue = {start: None}, deque([start])
    while queue:
        cur = queue.popleft()
        for n in neighbours(cur):
            if n in walk and n not in parent:
                parent[n] = cur
                queue.append(n)
    return parent


def path_to(parent, goal):
    path = []
    while goal is not None:
        path.append(goal)
        goal = parent[goal]
    return path[::-1]


def obj_by_id(spec, oid):
    return next((o for o in spec["objects"] if o["id"] == oid), None)


def solve(spec):
    """Find a winning key sequence (w/a/s/d): spawn -> keepsake -> bump into the host. None if impossible."""
    walk = walkable(spec)
    kp, host = obj_by_id(spec, spec["goal"]["keepsake"]), obj_by_id(spec, spec["goal"]["host"])
    if not kp or not host:
        return None
    start, kcell = tuple(spec["spawn"]), tuple(kp["pos"])
    p1 = bfs(walk, start)
    if kcell not in p1:
        return None
    leg1 = path_to(p1, kcell)
    p2 = bfs(walk, kcell)
    ends = [c for c in p2 if any(n in footprint(host) for n in neighbours(c))]
    if not ends:
        return None
    end = min(ends, key=lambda c: len(path_to(p2, c)))
    cells = leg1 + path_to(p2, end)[1:]
    target = next(n for n in neighbours(end) if n in footprint(host))
    cells.append(target)
    keys = []
    for a, b in zip(cells, cells[1:]):
        keys.append(next(k for k, d in DIRS.items() if (a[0] + d[0], a[1] + d[1]) == b))
    return keys
