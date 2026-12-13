"""Связать существующие записи с ветками, разметкой и ориентирами приёма в вузы."""

import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from statistics import median, quantiles


WORK = Path(__file__).resolve().parents[2]
DATA = WORK / "Данные"
OUT = DATA / "Контекст_приёма"
BASE = DATA / "Дополненная_база"
ANNOTATIONS = DATA / "Разметка_ВИ1-ВИ5" / "annotated_metadata.csv"
MANIFEST = WORK / "Код/analysis_preprint_2026-10-15/audit/input_manifest.json"
PREFIX = {"telegram": "TG", "pikabu": "PK", "tabiturient": "TB"}
CORPUS_END = date(2026, 10, 6)
FOLLOWUP_DAYS = 7

BASE_FIELDS = {
    "annotation_id": ("ID записи в разметке ВИ1–ВИ5", "Номинальная", "Строка", "TG…, PK…, TB…",
                      "Нет при согласованных входах", "Протокол присвоения ID из prepare.py; сверка со снимком и разметкой", "Контроль уникальности", "Все"),
    "thread_root_id": ("ID корневого вопроса, поста или самого поста Telegram", "Номинальная", "Строка", "ID из annotation_id",
                       "У пустого корня неизвестен", "question_id / post_id с каналом для Telegram", "Группировка по ветке", "Все"),
    "thread_saved_size": ("Количество сохранённых записей ветки вместе с её корнем", "Отношений", "Целое", "≥ 1",
                          "У пустого корня неизвестно", "Подсчёт строк исходного снимка по thread_root_id", "Медиана; распределение размеров", "Все"),
    "admissions_phase": ("Положение даты сообщения относительно окна подачи документов в вузы", "Порядковая", "Строка", "before / during / after",
                         "Год отсутствует в календаре", "Сравнение date_local с датами в Календарь.csv; обе границы включены", "Частоты по годам", "Все"),
    "days_to_admissions_deadline": ("Сколько календарных дней осталось до ориентира окончания подачи", "Интервальная", "Целое", "0 — день окончания; отрицательно после",
                                    "Год отсутствует в календаре", "deadline_date минус date_local", "Положение относительно срока", "Все"),
    "answer_lag_days": ("Разница дат ответа и корневого вопроса", "Отношений", "Целое", "0 — один календарный день",
                        "Применимо к ответам Табитуриента со связанным вопросом", "Дата ответа минус дата вопроса", "Медиана и квартили", "Табитуриент"),
}

THREAD_FIELDS = {
    "question_annotation_id": ("ID вопроса и ключ к annotation_id в базе", "Номинальная", "Строка", "TB…", "Нет", "ID корневого вопроса", "Проверка уникальности", "Табитуриент"),
    "question_date": ("Дата вопроса", "Интервальная", "Дата ISO", "ГГГГ-ММ-ДД", "Нет", "date_local вопроса", "Охват по годам", "Табитуриент"),
    "selection_method": ("Способ обнаружения ветки", "Номинальная", "Строка", "random_id_seed42 / purposive_seed",
                         "Пусто при неизвестном способе", "Исходное поле вопроса", "Проверка устойчивости на случайных ID", "Табитуриент"),
    "question_admission": ("Тема поступления в вопросе по разметке ВИ1–ВИ5", "Номинальная", "0/1", "1 — отмечена",
                           "Нет при согласованных входах", "t_admission вопроса", "Проверка устойчивости на теме поступления", "Табитуриент"),
    "admissions_phase": BASE_FIELDS["admissions_phase"],
    "days_to_admissions_deadline": BASE_FIELDS["days_to_admissions_deadline"],
    "near_window": ("В окне подачи или в 28 календарных днях по любую сторону окна", "Номинальная", "0/1", "1 — в диапазоне",
                    "Год отсутствует в календаре", "Сравнение question_date с границами окна ± 28 дней", "Проверка устойчивости", "Табитуриент"),
    "answered_saved": ("Есть хотя бы один сохранённый ответ в ветке", "Номинальная", "0/1", "1 — есть сохранённый ответ",
                       "Нет", "По строкам answer исходного снимка", "Доля веток с сохранённым ответом", "Табитуриент"),
    "saved_answer_count": ("Число сохранённых ответов", "Отношений", "Целое", "0 — нет в выгрузке",
                           "Нет", "Подсчёт строк answer по корню", "Медиана и квартили", "Табитуриент"),
    "first_saved_answer_lag_days": ("Задержка до самого раннего из сохранённых ответов", "Отношений", "Целое", "0 — один календарный день",
                                    "Ни одного сохранённого ответа", "Минимум answer_lag_days в ветке", "Медиана и квартили", "Табитуриент"),
    "followup_days": ("Дни от публикации вопроса до даты сбора или конца охвата, что наступило раньше", "Отношений", "Целое", "≥ 0",
                      "Нет при известной дате сбора", "min(дата сбора, конец охвата) минус дата вопроса", "Контроль семидневного окна", "Табитуриент"),
    "answered_saved_7d": ("Сохранён ответ с разницей календарных дат 0–7 дней", "Номинальная", "0/1", "0 — нет такого ответа в снимке",
                          "Меньше 7 дней до границы наблюдения", "По всем сохранённым ответам ветки", "Доли и разность долей ВИ2", "Табитуриент"),
    "coded_answers_7d": ("Число пригодных ответов с разницей дат 0–7 дней", "Отношений", "Целое", "0 — таких ответов нет",
                         "Меньше 7 дней до границы наблюдения", "Исключены служебные строки и точные дубли по разметке ВИ1–ВИ5", "Знаменатель для кодов", "Табитуриент"),
    "info_7d": ("Есть хотя бы один пригодный ответ с процедурным или фактическим информированием", "Номинальная", "0/1", "1 — есть код info",
                "Нет пригодных ответов за 0–7 дней или окно неполное", "Максимум m_info среди пригодных ответов с задержкой 0–7 дней", "Доля веток с кодом ВИ2", "Табитуриент"),
    "route_7d": ("Есть хотя бы один пригодный ответ с альтернативным путём к той же цели", "Номинальная", "0/1", "1 — есть код route",
                 "Нет пригодных ответов за 0–7 дней или окно неполное", "Максимум m_route среди пригодных ответов с задержкой 0–7 дней", "Доля веток с кодом ВИ2", "Табитуриент"),
}


def read_csv(path, delimiter=","):
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, delimiter=delimiter)
        return reader.fieldnames, list(reader)


def unique_index(rows, key):
    index = {}
    for row in rows:
        value = key(row)
        if value in index:
            raise ValueError(f"Дублирующийся ключ: {value}")
        index[value] = row
    return index


def load_calendar():
    _, rows = read_csv(OUT / "Календарь.csv")
    calendar = {}
    for year, row in unique_index(rows, lambda r: int(r["year"])).items():
        opening, deadline = date.fromisoformat(row["open_date"]), date.fromisoformat(row["deadline_date"])
        if not (opening.year == year == deadline.year and opening <= deadline):
            raise ValueError(f"Несогласованные границы календаря за {year}")
        calendar[year] = opening, deadline
    return calendar


def calendar_context(day, calendar):
    if day.year not in calendar:
        return None, None, None
    opening, deadline = calendar[day.year]
    since_open = (day - opening).days
    to_deadline = (deadline - day).days
    phase = "before" if since_open < 0 else "after" if to_deadline < 0 else "during"
    return phase, to_deadline, int(since_open >= -28 and to_deadline >= -28)


def thread_key(row):
    source = row["source"]
    if source == "telegram":
        return source, row["channel"], row["post_id"]
    return source, row["question_id"] if source == "tabiturient" else row["post_id"]


def load_inputs():
    columns, rows = read_csv(BASE / "База.csv")
    key = lambda row: (row["source"], row["record_id"])
    base = unique_index(rows, key)
    _, annotations = read_csv(ANNOTATIONS)
    marks = unique_index(annotations, lambda row: row["id"])
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    id_map, roots = {}, {}
    for source, prefix in PREFIX.items():
        path = DATA / "Исходный_корпус" / f"{source}.csv"
        if hashlib.sha256(path.read_bytes()).hexdigest() != manifest[source]["sha256"]:
            raise ValueError(f"Снимок {source} изменился, сопоставление ID требует проверки")
        _, raw_rows = read_csv(path)
        # Повторяем порядок выдачи ID из prepare.py для проверенного снимка.
        raw_rows.sort(key=lambda row: (row["date_local"], row["record_id"]))
        for number, raw in enumerate(raw_rows, 1):
            identity = (source, raw["record_id"])
            annotation_id = f"{prefix}{number:04d}"
            mark, row = marks[annotation_id], base[identity]
            if identity in id_map or any(
                (mark[field], row[base_field]) != (value, value)
                for field, base_field, value in (
                    ("source", "source", source),
                    ("date", "date_local", raw["date_local"]),
                    ("row_type", "row_type", raw["row_type"]),
                )
            ) or any(row[field] != raw[field] for field in ("url", "text")):
                raise ValueError(f"Несогласованная запись {annotation_id}")
            id_map[identity] = annotation_id
            raw["source"] = source
            if thread_key(row) != thread_key(raw):
                raise ValueError(f"В базе изменён ключ ветки {annotation_id}")
            if raw["row_type"] in ("question", "post"):
                group = thread_key(row)
                if group in roots:
                    raise ValueError(f"Два корня в ветке {group}")
                roots[group] = row
    if base.keys() != id_map.keys() or marks.keys() != set(id_map.values()):
        raise ValueError("Различается состав исходной базы или разметки")
    return columns, rows, id_map, roots, marks


def build():
    columns, base, id_map, roots, marks = load_inputs()
    calendar = load_calendar()
    groups = defaultdict(list)
    enriched = []
    for row in base:
        group = thread_key(row)
        root = roots.get(group)
        root_id = id_map[(root["source"], root["record_id"])] if root is not None else None
        own_id = id_map[(row["source"], row["record_id"])]
        if root_id is not None and marks[own_id]["package"] != root_id:
            raise ValueError(f"Разметка и исходный снимок расходятся в связях {own_id}")
        day = date.fromisoformat(row["date_local"])
        phase, days_to_deadline, _ = calendar_context(day, calendar)
        lag = None
        if row["source"] == "tabiturient" and row["row_type"] == "answer":
            if root is None:
                raise ValueError(f"Ответ без сохранённого вопроса: {own_id}")
            lag = (day - date.fromisoformat(root["date_local"])).days
            if lag < 0:
                raise ValueError(f"Ответ датирован раньше вопроса: {own_id}")
        enriched_row = dict(row, annotation_id=own_id, thread_root_id=root_id,
                            admissions_phase=phase, days_to_admissions_deadline=days_to_deadline,
                            answer_lag_days=lag)
        groups[group].append(enriched_row)
        enriched.append(enriched_row)

    threads = []
    for group, members in groups.items():
        for member in members:
            member["thread_saved_size"] = len(members) if group in roots else None
        if group[0] == "tabiturient":
            threads.append(summarize_thread(members, marks, calendar))
    return columns, enriched, threads


def summarize_thread(members, marks, calendar):
    question, = (row for row in members if row["row_type"] == "question")
    answers = [row for row in members if row["row_type"] == "answer"]
    day = date.fromisoformat(question["date_local"])
    seen_until = min(CORPUS_END, date.fromisoformat(question["collected_at"][:10]))
    followup = (seen_until - day).days
    if followup < 0 or any(row["answer_lag_days"] > followup for row in answers):
        raise ValueError(f"Нарушена хронология ветки {question['annotation_id']}")
    full_window = followup >= FOLLOWUP_DAYS
    fast = [row for row in answers if row["answer_lag_days"] <= FOLLOWUP_DAYS]
    codes = [marks[row["annotation_id"]] for row in fast]
    coded = [mark for mark in codes if mark["screening_only"] == "False" and mark["is_exact_duplicate"] == "False"]
    phase, to_deadline, near = calendar_context(day, calendar)
    qid = question["annotation_id"]
    return {
        "question_annotation_id": qid,
        "question_date": day,
        "selection_method": question["selection_method"],
        "question_admission": int(marks[qid]["t_admission"]),
        "admissions_phase": phase,
        "days_to_admissions_deadline": to_deadline,
        "near_window": near,
        "answered_saved": int(bool(answers)),
        "saved_answer_count": len(answers),
        "first_saved_answer_lag_days": min((row["answer_lag_days"] for row in answers), default=None),
        "followup_days": followup,
        "answered_saved_7d": int(bool(fast)) if full_window else None,
        "coded_answers_7d": len(coded) if full_window else None,
        "info_7d": max(int(mark["m_info"]) for mark in coded) if full_window and coded else None,
        "route_7d": max(int(mark["m_route"]) for mark in coded) if full_window and coded else None,
    }


def write_csv(path, columns, rows, delimiter=","):
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns, delimiter=delimiter)
        writer.writeheader()
        writer.writerows(rows)


def export(columns, enriched, threads):
    if set(columns) & BASE_FIELDS.keys():
        raise ValueError("Новое поле совпало с существующим столбцом базы")
    write_csv(OUT / "База.csv", columns + list(BASE_FIELDS), enriched)
    write_csv(OUT / "Ветки_Табитуриента.csv", list(THREAD_FIELDS), threads)

    codebook_columns, old_codes = read_csv(BASE / "Кодбук.csv", delimiter=";")
    new_codes = []
    for scope, fields in (("База.csv", BASE_FIELDS), ("Ветки_Табитуриента.csv", THREAD_FIELDS)):
        for name, (label, scale, storage, values, missing, derivation, stats, sources) in fields.items():
            new_codes.append(dict(name=name, label=label, scale=scale,
                                  justification=f"{scope}. Единица и значения: {values}.",
                                  storage=storage, values=values, missing_rule=missing,
                                  derivation=derivation, stats_method=stats,
                                  source_sheets=sources, kind=f"Новая ({scope})"))
    write_csv(OUT / "Кодбук.csv", codebook_columns, old_codes + new_codes, delimiter=";")


def describe(threads):
    stats = {}
    for field in ("saved_answer_count", "first_saved_answer_lag_days"):
        values = [row[field] for row in threads if row[field] is not None]
        quartiles = quantiles(values, n=4, method="inclusive") if len(values) >= 2 else values * 3
        stats[field] = {
            "n": len(values), "zeros": values.count(0),
            "min": min(values, default=None), "q1": quartiles[0] if values else None,
            "median": median(values) if values else None, "q3": quartiles[2] if values else None,
            "max": max(values, default=None),
        }
    return {
        "threads": len(threads), "with_saved_answer": sum(row["answered_saved"] for row in threads),
        "without_calendar": sum(row["admissions_phase"] is None for row in threads),
        "without_full_followup": sum(row["answered_saved_7d"] is None for row in threads),
        "phases": dict(Counter(row["admissions_phase"] or "unavailable" for row in threads)),
        "distributions": stats,
    }


def compare(threads, outcome):
    """Доли и средняя разность внутри годов со знаменателем в обеих группах."""
    groups = defaultdict(Counter)
    for row in threads:
        if row["admissions_phase"] is not None and row[outcome] is not None:
            during = row["admissions_phase"] == "during"
            groups[row["question_date"].year][during, row[outcome]] += 1
    by_year = {}
    for year, counts in sorted(groups.items()):
        by_year[year] = {
            period: {"yes": counts[during, 1], "n": counts[during, 0] + counts[during, 1]}
            for period, during in (("during", True), ("outside", False))
        }
    pooled = {period: {field: sum(year[period][field] for year in by_year.values()) for field in ("yes", "n")}
              for period in ("during", "outside")}
    comparable = {year: rates for year, rates in by_year.items() if rates["during"]["n"] and rates["outside"]["n"]}
    weight, difference = 0, 0.0
    for rates in comparable.values():
        inside, outside = rates["during"], rates["outside"]
        n = inside["n"] + outside["n"]
        weight += n
        difference += n * (inside["yes"] / inside["n"] - outside["yes"] / outside["n"])
    return {"pooled": pooled, "by_year": by_year, "comparable_years": list(comparable),
            "adjusted_n": weight, "adjusted_difference_pp": 100 * difference / weight if weight else None}


def analyze(threads):
    outcome = "answered_saved_7d"
    return {
        "coverage": describe(threads),
        "speed": compare(threads, outcome),
        "content": {field: compare(threads, field) for field in ("info_7d", "route_7d")},
        "sensitivity": {
            "near_window": compare([row for row in threads if row["near_window"]], outcome),
            "random_id": compare([row for row in threads if row["selection_method"] == "random_id_seed42"], outcome),
            "admission_topic": compare([row for row in threads if row["question_admission"]], outcome),
        },
    }


def main():
    columns, enriched, threads = build()
    results = analyze(threads)
    export(columns, enriched, threads)
    (OUT / "Результаты.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"База: {len(enriched)} сообщений; анализ: {len(threads)} веток Табитуриента.")


if __name__ == "__main__":
    main()
