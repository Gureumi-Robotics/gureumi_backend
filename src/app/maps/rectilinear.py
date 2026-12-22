from dataclasses import dataclass
import cv2
import numpy as np


# 수평·수직 선분의 기준 좌표와 원본 방향을 보관한다.
@dataclass
class _Run:
    axis: int
    start: np.ndarray
    end: np.ndarray
    value: float
    weight: float
    samples: np.ndarray


def _make_run(axis, start, end, samples=None):
    samples = np.asarray([start, end]) if samples is None else samples
    weight = float(np.linalg.norm(end - start))
    return _Run(
        axis,
        start,
        end,
        float(np.mean(samples[:, 1 - axis])),
        max(weight, 1e-6),
        samples,
    )


def _merge(a, b):
    return _Run(
        a.axis,
        a.start,
        b.end,
        (a.value * a.weight + b.value * b.weight) / (a.weight + b.weight),
        a.weight + b.weight,
        np.concatenate([a.samples, b.samples]),
    )


def _collapse(runs, closed):
    result = []
    for run in runs:
        if result and result[-1].axis == run.axis:
            result[-1] = _merge(result[-1], run)
        else:
            result.append(run)
    if closed and len(result) > 1 and result[0].axis == result[-1].axis:
        result[0] = _merge(result[-1], result[0])
        result.pop()
    return result


def orthogonal_path(points, epsilon=2, feature=6, closed=True):
    simple = cv2.approxPolyDP(
        np.asarray(points, dtype=np.float32), epsilon, closed
    ).reshape(-1, 2)
    if len(simple) < (3 if closed else 2):
        simple = np.asarray(points, dtype=np.float32)
    ends = np.roll(simple, -1, axis=0) if closed else simple[1:]
    starts = simple if closed else simple[:-1]
    runs = []
    for a, b in zip(starts, ends):
        delta = b - a
        if np.linalg.norm(delta) < 1e-6:
            continue
        axis = int(abs(delta[1]) > abs(delta[0]))
        runs.append(_make_run(axis, a, b))
    runs = _collapse(runs, closed)
    while closed and len(runs) > 4:
        vertices = []
        for i, run in enumerate(runs):
            prev = runs[(i - 1) % len(runs)]
            point = np.zeros(2)
            point[1 - run.axis] = run.value
            point[1 - prev.axis] = prev.value
            vertices.append(point)
        changed = False
        for i, m in enumerate(runs):
            a, b = runs[(i - 1) % len(runs)], runs[(i + 1) % len(runs)]
            first = vertices[(i - 1) % len(runs)]
            start = vertices[i]
            end = vertices[(i + 1) % len(runs)]
            last = vertices[(i + 2) % len(runs)]
            da = start[a.axis] - first[a.axis]
            db = last[b.axis] - end[b.axis]
            length = float(np.linalg.norm(end - start))
            short = min(abs(da), abs(db))
            long = max(abs(da), abs(db))
            # 같은 방향으로 이어지는 긴 벽의 작은 단차를 합친다.
            if (
                da * db > 0
                and length < feature
                and (
                    length < feature / 2 or (short < feature * 2 and short < long * 0.5)
                )
            ):
                offset = (i - 1) % len(runs)
                runs = runs[offset:] + runs[:offset]
                runs = [_merge(runs[0], runs[2])] + runs[3:]
                runs = _collapse(runs, closed)
                changed = True
                break
            # 방향이 되돌아오는 짧은 돌출부는 가까운 이웃 벽까지 줄인다.
            if da * db < 0 and length < feature:
                candidates = (first[a.axis], last[a.axis])
                value = min(candidates, key=lambda v: abs(v - m.value))
                m.value = float(value)
                remove = (
                    (i - 1) % len(runs)
                    if abs(first[a.axis] - value) < 1e-6
                    else (i + 1) % len(runs)
                )
                runs = [r for j, r in enumerate(runs) if j != remove]
                runs = _collapse(runs, closed)
                changed = True
                break
        if not changed:
            break
    if closed and len(runs) < 4:
        source = np.asarray(points, dtype=float)
        low, high = source.min(axis=0), source.max(axis=0)
        if (high - low < 1e-6).any():
            raise ValueError("수평·수직 외곽을 구성할 수 없습니다.")
        rectangle = np.array([low, [high[0], low[1]], high, [low[0], high[1]]])
        return orthogonal_path(rectangle, 0, 0, True)
    vertices = []
    if not closed:
        start = runs[0].start.copy()
        start[1 - runs[0].axis] = runs[0].value
        vertices.append(start)
    for i, run in enumerate(runs):
        if i == 0 and not closed:
            continue
        prev = runs[(i - 1) % len(runs)]
        point = np.zeros(2)
        point[1 - run.axis] = run.value
        point[1 - prev.axis] = prev.value
        vertices.append(point)
    if not closed:
        end = runs[-1].end.copy()
        end[1 - runs[-1].axis] = runs[-1].value
        vertices.append(end)
    return np.asarray(vertices), runs


def outline_segments(polygon, runs, wall_points, tolerance):
    segments = []
    for index, run in enumerate(runs):
        start = polygon[index]
        end = polygon[(index + 1) % len(polygon)]
        axis = run.axis
        low, high = sorted((start[axis], end[axis]))
        # 픽셀 벽 두께와 정리 전 굴곡을 포함한 범위에서 벽 근거를 찾는다.
        band = max(
            1.5, float(np.max(np.abs(run.samples[:, 1 - axis] - run.value))) + tolerance
        )
        near = wall_points[np.abs(wall_points[:, 1 - axis] - run.value) <= band]
        values = sorted(
            float(value) for value in near[:, axis] if low - 1 <= value <= high + 1
        )
        intervals = []
        for value in values:
            # 픽셀 중심 주변을 선 구간으로 넓혀 이웃 픽셀 사이의 틈을 없앤다.
            left, right = max(low, value - 0.75), min(high, value + 0.75)
            if right <= left:
                continue
            if intervals and left <= intervals[-1][1] + 1e-6:
                intervals[-1][1] = max(intervals[-1][1], right)
            else:
                intervals.append([left, right])
        if intervals and intervals[0][0] - low <= tolerance + 1:
            intervals[0][0] = low
        if intervals and high - intervals[-1][1] <= tolerance + 1:
            intervals[-1][1] = high
        for left, right in intervals:
            points = np.array([start, end], dtype=float)
            points[:, axis] = [left, right]
            segments.append(points)
    return segments


def attach_to_outline(line, polygons, at_start, at_end, distance):
    result = line.copy()
    for index, adjacent, enabled in ((0, 1, at_start), (-1, -2, at_end)):
        if not enabled:
            continue
        point = result[index]
        direction = result[adjacent] - point
        axis = int(abs(direction[1]) > abs(direction[0]))
        candidates = []
        for polygon in polygons:
            for a, b in zip(polygon, np.roll(polygon, -1, axis=0)):
                if abs(a[axis] - b[axis]) > 1e-6:
                    continue
                lo, hi = sorted((a[1 - axis], b[1 - axis]))
                if (
                    lo - 1e-6 <= point[1 - axis] <= hi + 1e-6
                    and abs(point[axis] - a[axis]) <= distance
                ):
                    candidate = point.copy()
                    candidate[axis] = a[axis]
                    candidates.append(candidate)
        if candidates:
            result[index] = min(
                candidates, key=lambda candidate: np.linalg.norm(candidate - point)
            )
    return result


def source_grid_transform(shapes, linear, width, height):
    source_points = np.concatenate(shapes) @ linear
    low, high = source_points.min(axis=0), source_points.max(axis=0)
    scale = min(
        1.0,
        (width - 1) / max(high[0] - low[0], 1e-6),
        (height - 1) / max(high[1] - low[1], 1e-6),
    )
    shift = np.zeros(2)
    if scale < 1 or (low < 0.5).any() or (high > np.array([width, height]) - 0.5).any():
        shift = np.array([width / 2, height / 2]) - (low + high) * scale / 2
    return [points @ linear * scale + shift for points in shapes]
