import math


# 윤곽을 계산할 이미지의 픽셀 수와 무관하게 그림판 픽셀 기준으로 비교한다.
OUTLINE_MIN_WIDTH_PX = 5.5


def _otsu_threshold(histogram):
    total = sum(histogram)
    weighted_total = sum(value * count for value, count in enumerate(histogram))
    background_count = 0
    background_sum = 0
    best_score = -1
    threshold = 127
    for value, count in enumerate(histogram):
        background_count += count
        background_sum += value * count
        foreground_count = total - background_count
        if not background_count or not foreground_count:
            continue
        difference = background_sum / background_count - (weighted_total - background_sum) / foreground_count
        score = background_count * foreground_count * difference * difference
        if score > best_score:
            best_score = score
            threshold = value
    return threshold


def _trace_contours(binary, width, height):
    # 채워진 픽셀과 배경이 만나는 경계만 따라가서 닫힌 윤곽을 만든다.
    edges = {}

    def add(start, end):
        edges.setdefault(start, set()).add(end)

    for y in range(height):
        for x in range(width):
            index = y * width + x
            if not binary[index]:
                continue
            if y == 0 or not binary[index - width]:
                add((x, y), (x + 1, y))
            if x == width - 1 or not binary[index + 1]:
                add((x + 1, y), (x + 1, y + 1))
            if y == height - 1 or not binary[index + width]:
                add((x + 1, y + 1), (x, y + 1))
            if x == 0 or not binary[index - 1]:
                add((x, y + 1), (x, y))

    directions = {(1, 0): 0, (0, 1): 1, (-1, 0): 2, (0, -1): 3}
    turn_priority = {1: 0, 0: 1, 3: 2, 2: 3}
    contours = []
    while edges:
        start = next(iter(edges))
        current = start
        incoming = None
        contour = [start]
        while True:
            candidates = edges.get(current)
            if not candidates:
                raise ValueError("이미지 윤곽 연결에 실패했습니다. 다른 이미지로 시험해주세요.")
            if incoming is None:
                following = min(candidates)
            else:
                following = min(
                    candidates,
                    key=lambda point: turn_priority[
                        (directions[(point[0] - current[0], point[1] - current[1])] - incoming) % 4
                    ],
                )
            incoming = directions[(following[0] - current[0], following[1] - current[1])]
            candidates.remove(following)
            if not candidates:
                del edges[current]
            contour.append(following)
            current = following
            if current == start:
                break
        area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(contour, contour[1:]))) / 2
        if area >= 4:
            contours.append(contour)
    return contours


def _thin(mask, width):
    # Zhang-Suen: 선 두께의 양쪽 윤곽 대신 중심선을 남긴다.
    active = {index for index, value in enumerate(mask) if value}
    while True:
        changed = False
        for phase in (0, 1):
            remove = []
            for index in active:
                p2 = mask[index - width]
                p3 = mask[index - width + 1]
                p4 = mask[index + 1]
                p5 = mask[index + width + 1]
                p6 = mask[index + width]
                p7 = mask[index + width - 1]
                p8 = mask[index - 1]
                p9 = mask[index - width - 1]
                neighbors = (p2, p3, p4, p5, p6, p7, p8, p9)
                if not 2 <= sum(neighbors) <= 6:
                    continue
                transitions = sum(neighbors[i] == 0 and neighbors[(i + 1) % 8] == 1 for i in range(8))
                if transitions != 1:
                    continue
                if phase == 0:
                    eligible = not (p2 and p4 and p6) and not (p4 and p6 and p8)
                else:
                    eligible = not (p2 and p4 and p8) and not (p2 and p6 and p8)
                if eligible:
                    remove.append(index)
            if remove:
                changed = True
                for index in remove:
                    mask[index] = 0
                active.difference_update(remove)
        if not changed:
            break
    return {(index % width, index // width) for index in active}


def _trace_lines(pixels):
    def neighbors(point):
        x, y = point
        result = []
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0), (1, -1), (1, 1), (-1, 1), (-1, -1)):
            other = (x + dx, y + dy)
            if other not in pixels:
                continue
            # 직각 모퉁이에 대각선 연결을 중복해서 만들지 않는다.
            if dx and dy and ((x + dx, y) in pixels or (x, y + dy) in pixels):
                continue
            result.append(other)
        return result

    graph = {point: neighbors(point) for point in pixels}
    visited = set()
    paths = []

    def edge(a, b):
        return (a, b) if a < b else (b, a)

    def walk(start, next_point):
        path = [start, next_point]
        visited.add(edge(start, next_point))
        previous, current = start, next_point
        while len(graph[current]) == 2:
            following = next(point for point in graph[current] if point != previous)
            key = edge(current, following)
            if key in visited:
                break
            visited.add(key)
            path.append(following)
            previous, current = current, following
        return path

    ordered = sorted(pixels, key=lambda point: (point[1], point[0]))
    # 끝점과 분기점 사이를 각각 한 획으로 추적한다.
    for point in ordered:
        if len(graph[point]) == 2:
            continue
        for other in graph[point]:
            if edge(point, other) not in visited:
                paths.append(walk(point, other))
    # 끝점이 없는 원/폐곡선도 추적한다.
    for point in ordered:
        for other in graph[point]:
            if edge(point, other) not in visited:
                paths.append(walk(point, other))
    paths = [path for path in paths if sum(math.dist(a, b) for a, b in zip(path, path[1:])) >= 3]
    # 짧은 잡가지를 버린 뒤 두 선만 만나는 끝점은 다시 이어준다.
    endpoints = {}
    for index, path in enumerate(paths):
        if path[0] != path[-1]:
            endpoints.setdefault(path[0], []).append(index)
            endpoints.setdefault(path[-1], []).append(index)
    used = set()
    joined = []
    for index, original in enumerate(paths):
        if index in used:
            continue
        used.add(index)
        path = list(original)
        for _ in range(2):
            while path[0] != path[-1]:
                matches = endpoints.get(path[-1], [])
                if len(matches) != 2:
                    break
                following = [candidate for candidate in matches if candidate not in used]
                if not following:
                    break
                following_index = following[0]
                segment = paths[following_index]
                if segment[0] != path[-1]:
                    segment = segment[::-1]
                path.extend(segment[1:])
                used.add(following_index)
            path.reverse()
        joined.append(path)
    return joined


def _keep_path_turns(points):
    # 픽셀 격자에서 같은 방향으로 이어지는 점만 줄인다. 대각선에도 적용된다.
    corners = [points[0]]
    previous_direction = None
    for start, end in zip(points, points[1:]):
        direction = end[0] - start[0], end[1] - start[1]
        if previous_direction is not None and direction != previous_direction:
            corners.append(start)
        previous_direction = direction
    corners.append(points[-1])
    return corners


def _connected_regions(binary, width, height):
    remaining = bytearray(binary)
    for index in range(len(remaining)):
        if not remaining[index]:
            continue
        remaining[index] = 0
        region = [(index % width, index // width)]
        for x, y in region:
            for ny in range(max(0, y - 1), min(height, y + 2)):
                for nx in range(max(0, x - 1), min(width, x + 2)):
                    neighbor = ny * width + nx
                    if remaining[neighbor]:
                        remaining[neighbor] = 0
                        region.append((nx, ny))
        if len(region) >= 4:
            yield region


def _trace_by_width(binary, width, height, trace_scale):
    paths = []
    for region in _connected_regions(binary, width, height):
        xs, ys = zip(*region)
        left, top = min(xs), min(ys)
        # 세선화에서 가장자리 픽셀의 이웃을 읽도록 1픽셀 여백을 둔다.
        stride = max(xs) - left + 3
        mask_height = max(ys) - top + 3
        mask = bytearray(stride * mask_height)
        indices = [(y - top + 1) * stride + x - left + 1 for x, y in region]
        for index in indices:
            mask[index] = 1
        perimeter = sum(
            4 - mask[index - stride] - mask[index + 1] - mask[index + stride] - mask[index - 1]
            for index in indices
        )
        # 길쭉한 획에서 면적의 두 배를 둘레로 나누면 대략적인 획 폭이 된다.
        width_px = 2 * len(region) / perimeter / trace_scale
        if width_px > OUTLINE_MIN_WIDTH_PX:
            local_paths = _trace_contours(mask, stride, mask_height)
            offset = -1
        else:
            skeleton = _thin(mask, stride)
            local_paths = _trace_lines(skeleton)
            if not local_paths and skeleton:
                # 아주 작은 점도 그림판과 DART에 보낼 수 있도록 저장한다.
                x, y = min(skeleton)
                local_paths = [[(x, y), (x, y)]]
            offset = -0.5
        for path in local_paths:
            paths.append([(x + left + offset, y + top + offset) for x, y in _keep_path_turns(path)])
    return paths


def extract_image_strokes(path, canvas_size=320, max_points=1000):
    try:
        from PIL import Image, ImageOps
    except ImportError as error:
        raise RuntimeError("이미지 처리용 Pillow가 필요합니다. 실행 중인 Python에 Pillow를 설치해주세요.") from error

    margin = 10
    # 그림판보다 2배 큰 영상에서 경계를 찾은 뒤 축소해 곡선과 글자 형태를 보존한다.
    trace_scale = 2
    inner_size = (canvas_size - margin * 2) * trace_scale
    with Image.open(path) as source:
        if source.width * source.height > 20_000_000:
            raise ValueError("이미지가 너무 큽니다. 크기를 줄인 뒤 다시 선택해주세요.")
        image = ImageOps.exif_transpose(source)
        scale = inner_size / max(image.size)
        image = image.resize(
            (max(1, round(image.width * scale)), max(1, round(image.height * scale))),
            Image.Resampling.LANCZOS,
        )
        rgba = image.convert("RGBA")
    background = Image.new("RGBA", rgba.size, "white")
    background.alpha_composite(rgba)
    gray = ImageOps.autocontrast(background.convert("L"))
    threshold = _otsu_threshold(gray.histogram())
    binary = [value <= threshold for value in gray.tobytes()]
    width, height = gray.size
    border = [binary[x] for x in range(width)] + [binary[(height - 1) * width + x] for x in range(width)]
    border += [binary[y * width] for y in range(height)] + [binary[y * width + width - 1] for y in range(height)]
    if sum(border) > len(border) / 2:
        binary = [not value for value in binary]

    paths = _trace_by_width(binary, width, height, trace_scale)
    if not paths:
        raise ValueError("그릴 경로를 추출하지 못했습니다. 배경과 그림이 뚜렷한 이미지를 선택해주세요.")
    count = sum(len(points) + 2 for points in paths)
    if count > max_points:
        raise ValueError(f"추출한 경로가 너무 복잡합니다({count}개 항목, 전송 한도 {max_points}개).")
    offset_x = (canvas_size - 1 - width / trace_scale) / 2.0
    offset_y = (canvas_size - 1 - height / trace_scale) / 2.0
    return [[(x / trace_scale + offset_x, y / trace_scale + offset_y) for x, y in points] for points in paths]
