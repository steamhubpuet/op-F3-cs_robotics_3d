"""Переведення балів (0–100) у шкалу ЄКТС та національну шкалу (навчальний приклад)."""

ECTS_SCALE = [
    (90, "A", "відмінно"),
    (82, "B", "добре"),
    (74, "C", "добре"),
    (64, "D", "задовільно"),
    (60, "E", "задовільно"),
    (35, "FX", "незадовільно"),
    (0, "F", "незадовільно"),
]


def to_ects(points: int) -> tuple[str, str]:
    """Повертає (оцінка ЄКТС, оцінка за національною шкалою)."""
    if isinstance(points, bool) or not isinstance(points, int):
        raise TypeError("кількість балів має бути цілим числом")
    if not 0 <= points <= 100:
        raise ValueError("кількість балів має бути в межах 0–100")
    for threshold, ects, national in ECTS_SCALE:
        if points >= threshold:
            return ects, national
    raise AssertionError("недосяжно")
