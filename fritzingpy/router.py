"""A small single-layer grid router for PCB traces."""
import heapq
import math

STEP = 2.25  # 25 mil
MOVES = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]


class RoutingError(Exception):
    pass


def _distance(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    length = dx * dx + dy * dy
    t = max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / length)) if length else 0
    return math.hypot(px - x1 - t * dx, py - y1 - t * dy)


def route(start, goal, obstacles, bounds):
    """Return the corner points of a path from start to goal.

    obstacles is a list of (x1, y1, x2, y2, keep_out) thick line segments (a
    point for round pads), and bounds is (left, top, right, bottom).
    """
    sx, sy = start

    def point(node):
        return sx + node[0] * STEP, sy + node[1] * STEP

    blocked = set()
    for x1, y1, x2, y2, r in obstacles:
        for i in range(math.ceil((min(x1, x2) - r - sx) / STEP),
                       math.floor((max(x1, x2) + r - sx) / STEP) + 1):
            for j in range(math.ceil((min(y1, y2) - r - sy) / STEP),
                           math.floor((max(y1, y2) + r - sy) / STEP) + 1):
                if _distance(*point((i, j)), x1, y1, x2, y2) < r:
                    blocked.add((i, j))

    def clear_to_goal(x, y):
        samples = int(math.dist((x, y), goal) / 0.5) + 1
        return all(
            _distance(x + (goal[0] - x) * k / samples, y + (goal[1] - y) * k / samples,
                      *obstacle[:4]) >= obstacle[4]
            for k in range(samples + 1) for obstacle in obstacles)

    left, top, right, bottom = bounds
    origin = (0, 0)
    cost, parent = {origin: 0}, {origin: None}
    queue = [(0, 0, origin)]
    while queue:
        _, so_far, node = heapq.heappop(queue)
        if so_far > cost[node]:
            continue
        x, y = point(node)
        if math.dist((x, y), goal) <= 1.5 * STEP and clear_to_goal(x, y):
            path = [goal]
            while node is not None:
                path.append(point(node))
                node = parent[node]
            return _simplify(path[::-1])
        previous = parent[node]
        for dx, dy in MOVES:
            step = (node[0] + dx, node[1] + dy)
            px, py = point(step)
            if step in blocked or not (left <= px <= right and top <= py <= bottom):
                continue
            turned = previous and (node[0] - previous[0], node[1] - previous[1]) != (dx, dy)
            new = so_far + math.hypot(dx, dy) + (0.2 if turned else 0)
            if new < cost.get(step, math.inf):
                cost[step], parent[step] = new, node
                heapq.heappush(queue, (new + math.dist((px, py), goal) / STEP, new, step))
    raise RoutingError(f"no route from {start} to {goal}")


def _simplify(path):
    """Drop repeated points and points in the middle of straight runs."""
    result = [path[0]]
    for point in path[1:]:
        if math.dist(point, result[-1]) < 1e-6:
            continue
        if len(result) > 1 and _distance(*result[-1], *result[-2], *point) < 1e-6:
            result.pop()
        result.append(point)
    return result
