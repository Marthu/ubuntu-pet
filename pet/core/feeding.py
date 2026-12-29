"""用勺子喂酸奶的规则：在碗里划一下才能㧟起来，送到嘴边才算吃到（纯逻辑，不依赖 Qt）。"""

Point = tuple[float, float]
Box = tuple[float, float, float, float]  # left, top, right, bottom


class SpoonFeeding:
    SERVINGS = 6

    def __init__(self, servings: int = SERVINGS):
        self.servings = servings  # 还没被吃掉的勺数，包括勺子上的
        self.loaded = False
        self._last: Point | None = None  # 上一次在碗里的位置
        self._stroke = 0.0

    @property
    def level(self) -> float:
        """碗里剩余的比例。"""
        return (self.servings - self.loaded) / self.SERVINGS

    @property
    def finished(self) -> bool:
        return self.servings == 0

    def move(self, tip: Point, bowl: Box, mouth: Point | None, reach: float) -> str | None:
        """勺头移动到 tip。返回 "scooped"、"eaten" 或 None。mouth 为 None 表示现在喂不了。"""
        if self.loaded:
            if mouth is not None and _distance(tip, mouth) <= reach:
                self.loaded = False
                self.servings -= 1
                return "eaten"
            return None
        inside = bowl[0] <= tip[0] <= bowl[2] and bowl[1] <= tip[1] <= bowl[3]
        if not inside or self.finished:
            self._stroke = 0.0
            self._last = None
            return None
        if self._last is not None:
            self._stroke += _distance(self._last, tip)
        self._last = tip
        if self._stroke >= (bowl[2] - bowl[0]) * 0.3:
            self._stroke = 0.0
            self._last = None
            self.loaded = True
            return "scooped"
        return None

    def put_down(self):
        """放下勺子，没喂出去的酸奶倒回碗里。"""
        self.loaded = False
        self._last = None
        self._stroke = 0.0


def _distance(a: Point, b: Point) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
