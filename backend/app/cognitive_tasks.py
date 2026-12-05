from statistics import median
from typing import Literal

Code = Literal["reaction", "flanker", "stroop", "nback", "switching"]
CATALOG = {
    "reaction": {"name": "Простая реакция", "description": "Нажмите пробел или кнопку как можно быстрее после появления круга.", "count": 12, "keys": ["space"]},
    "flanker": {"name": "Задание Фланкера", "description": "Укажите направление средней стрелки. Соседние стрелки могут отвлекать.", "count": 24, "keys": ["left", "right"]},
    "stroop": {"name": "Цвет и слово", "description": "Выберите цвет букв. Значение написанного слова может отличаться.", "count": 24, "keys": ["red", "blue", "green"]},
    "nback": {"name": "Рабочая память · 2-back", "description": "Сравнивайте текущую букву с буквой, показанной два шага назад. Результат разделяет обнаруженные совпадения и ложные срабатывания.", "count": 42, "keys": ["match", "different"]},
    "switching": {"name": "Переключение правил", "description": "Классифицируйте цифры по чётности или величине. Результат сравнивает пробы со сменой и повторением правила.", "count": 41, "keys": ["left", "right"]},
}


def memory_trials(rng):
    letters = "БКМРСТФШ"
    targets = [True] * 12 + [False] * 28
    rng.shuffle(targets)
    trials = [{"label": rng.choice(letters), "delay_ms": 400, "window_ms": 2200, "seed": True} for _ in range(2)]
    for target in targets:
        previous = trials[-2]["label"]
        label = previous if target else rng.choice([letter for letter in letters if letter != previous])
        trials.append({"label": label, "delay_ms": 400, "window_ms": 2200, "key": "match" if target else "different",
                       "condition": "target" if target else "foil"})
    return trials


def switching_trials(rng):
    transitions = [True] * 20 + [False] * 20
    rng.shuffle(transitions)
    digits = [1, 2, 3, 4, 6, 7, 8, 9]
    decks = {change: digits * 2 + rng.choice([[1, 2, 7, 8], [3, 4, 6, 9]]) for change in (True, False)}
    for deck in decks.values():
        rng.shuffle(deck)
    parity = rng.choice([True, False])
    trials = []
    for change in (None, *transitions):
        if change:
            parity = not parity
        digit = rng.choice(digits) if change is None else decks[change].pop()
        trials.append({"label": str(digit), "delay_ms": 350, "window_ms": 3500,
                       "cue": "parity" if parity else "size",
                       "condition": None if change is None else "switch" if change else "repeat",
                       "key": "left" if (digit % 2 == 0 if parity else digit < 5) else "right"})
    return trials


def condition_metrics(trials, answers):
    def summary(condition):
        group = [answer for trial, answer in zip(trials, answers, strict=True) if trial.get("condition") == condition]
        times = [answer["reaction_ms"] for answer in group if answer["correct"]]
        return {"correct": len(times), "total": len(group),
                "median_ms": median(times) if times else None}

    conditions = {trial.get("condition") for trial in trials}
    if "target" in conditions:
        target, foil = summary("target"), summary("foil")
        false_alarms = sum(trial.get("condition") == "foil" and answer["key"] == "match"
                           for trial, answer in zip(trials, answers, strict=True))
        return {"memory": {"targets": target["total"], "hits": target["correct"], "foils": foil["total"],
                           "correct_rejections": foil["correct"], "false_alarms": false_alarms}}
    if "switch" in conditions:
        repeat, switch = summary("repeat"), summary("switch")
        cost = switch["median_ms"] - repeat["median_ms"] if None not in (switch["median_ms"], repeat["median_ms"]) else None
        return {"switching": {"repeat": repeat, "switch": switch, "cost_ms": cost}}
    return {}
