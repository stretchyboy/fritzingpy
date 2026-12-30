"""A small single-layer grid router for PCB traces."""
import heapq
import math

STEP = 2.25  # 25 mil
# Traces prefer to stay this far beyond the minimum keep_out, if there is room:
# running right at the minimum costs 1 + CROWDING times the open board.
COMFORT = 5.3  # 1.5 mm
CROWDING = 3
TURN = 1  # cost of a bend, to stop traces zigzagging
MOVES = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]


class RoutingError(Exception):
    pass


def _distance(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    length = dx * dx + dy * dy
    t = max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / length)) if length else 0
    return math.hypot(px - x1 - t * dx, py - y1 - t * dy)


def _segment_distance(x1, y1, x2, y2, x3, y3, x4, y4):
    dx1, dy1, dx2, dy2 = x2 - x1, y2 - y1, x4 - x3, y4 - y3
    cross = dx1 * dy2 - dy1 * dx2
    if cross:
        t = ((x3 - x1) * dy2 - (y3 - y1) * dx2) / cross
        u = ((x3 - x1) * dy1 - (y3 - y1) * dx1) / cross
        if 0 <= t <= 1 and 0 <= u <= 1:
            return 0
    return min(_distance(x1, y1, x3, y3, x4, y4),
               _distance(x2, y2, x3, y3, x4, y4),
               _distance(x3, y3, x1, y1, x2, y2),
               _distance(x4, y4, x1, y1, x2, y2))


def route(start, goal, obstacles, bounds, comfort=COMFORT):
    """Return the corner points of a path from start to goal.

    obstacles is a list of (x1, y1, x2, y2, keep_out) thick line segments (a
    point for round pads), and bounds is (left, top, right, bottom). The path
    stays comfort further than keep_out from obstacles where there is room.
    """
    sx, sy = start

    def point(node):
        return sx + node[0] * STEP, sy + node[1] * STEP

    blocked, nearby, crowding = set(), {}, {}
    for obstacle in obstacles:
        x1, y1, x2, y2, r = obstacle
        reach = r + max(1.5 * STEP, comfort)
        for i in range(math.ceil((min(x1, x2) - reach - sx) / STEP),
                       math.floor((max(x1, x2) + reach - sx) / STEP) + 1):
            for j in range(math.ceil((min(y1, y2) - reach - sy) / STEP),
                           math.floor((max(y1, y2) + reach - sy) / STEP) + 1):
                distance = _distance(*point((i, j)), x1, y1, x2, y2)
                if distance < r + 1.5 * STEP:
                    nearby.setdefault((i, j), []).append(obstacle)
                if distance < r:
                    blocked.add((i, j))
                elif distance < r + comfort:
                    penalty = CROWDING * (1 - (distance - r) / comfort)
                    crowding[i, j] = max(penalty, crowding.get((i, j), 0))

    def clear_segment(node, end):
        x, y = point(node)
        return all(_segment_distance(x, y, *end, *obstacle[:4]) >= obstacle[4]
                   for obstacle in nearby.get(node, ()))

    left, top, right, bottom = bounds
    origin = (0, 0)
    cost, parent = {origin: 0}, {origin: None}
    queue = [(0, 0, origin)]
    while queue:
        _, so_far, node = heapq.heappop(queue)
        if so_far > cost[node]:
            continue
        x, y = point(node)
        if math.dist((x, y), goal) <= 1.5 * STEP and clear_segment(node, goal):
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
            if not clear_segment(node, (px, py)):
                continue
            turned = previous and (node[0] - previous[0], node[1] - previous[1]) != (dx, dy)
            new = (so_far + math.hypot(dx, dy) * (1 + crowding.get(step, 0))
                   + (TURN if turned else 0))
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
