"""Воспроизвести таблицы, из которых собрана аналитическая книга.

Запуск: python Подготовка_данных.py
Читаем исходные снимки и компактные признаки. Результат пишем в новый каталог.
"""

import argparse
import csv
import hashlib
from collections import defaultdict
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parent
RAW = ROOT / "Данные_сбора"
BASE = ROOT / "Данные_анализа"
ANNOTATIONS = BASE / "Разметка.csv"
# Префикс ID разметки и SHA-256 исходного CSV для каждого источника.
SNAPSHOTS = {
    "telegram": ("TG", "742ab8a459aa613ee404c16275e6cd848aaf8c18304ca26b48e5ee48ce1bff42"),
    "pikabu": ("PK", "e90ab37c28fd74a6c37c17c456d566ec7321037db85da78e52cab6c66ca114a8"),
    "tabiturient": ("TB", "abdcc76296d5b2f4423c350475f1880b85c7968cde769c1f8e801da910bb3fad"),
}
CORPUS_END = date(2026, 10, 6)
FOLLOWUP_DAYS = 7

SOURCE_FIELDS = (
    "source", "record_id", "date_local", "channel", "text", "url",
    "collected_at", "sample_windows", "author_type",
)
LEXICAL_FIELDS = ("author_word_count", "study_negative_count", "uncertain_marker_count")

BASE_FIELDS = {
    "annotation_id": ("ID записи в разметке ВИ1–ВИ5", "Номинальная", "Строка", "TG…, PK…, TB…",
                      "Нет при согласованных входах", "Нумерация по источнику, дате и record_id. ID сверен с сохранённой разметкой.", "Контроль уникальности", "Все"),
    "thread_root_id": ("ID корневого вопроса, поста или самого поста Telegram", "Номинальная", "Строка", "ID из annotation_id",
                       "У пустого корня неизвестен", "question_id / post_id с каналом для Telegram", "Группировка по ветке", "Все"),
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
    "admissions_phase": ("Положение даты вопроса относительно окна подачи документов в вузы", "Порядковая", "Строка", "before / during / after",
                         "Год отсутствует в календаре", "Сравнение question_date с датами в Календарь.csv; обе границы включены", "Частоты по годам", "Табитуриент"),
    "near_window": ("В окне подачи или в 28 календарных днях по любую сторону окна", "Номинальная", "0/1", "1 — в диапазоне",
                    "Год отсутствует в календаре", "Сравнение question_date с границами окна ± 28 дней", "Проверка устойчивости", "Табитуриент"),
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
    _, rows = read_csv(BASE / "Календарь.csv")
    calendar = {}
    for year, row in unique_index(rows, lambda r: int(r["year"])).items():
        opening, deadline = date.fromisoformat(row["open_date"]), date.fromisoformat(row["deadline_date"])
        if not (opening.year == year == deadline.year and opening <= deadline):
            raise ValueError(f"Несогласованные границы календаря за {year}")
        calendar[year] = opening, deadline
    return calendar


def calendar_context(day, calendar):
    if day.year not in calendar:
        return None, None
    opening, deadline = calendar[day.year]
    since_open = (day - opening).days
    to_deadline = (deadline - day).days
    phase = "before" if since_open < 0 else "after" if to_deadline < 0 else "during"
    return phase, int(since_open >= -28 and to_deadline >= -28)


def thread_key(row):
    source = row["source"]
    if source == "telegram":
        return source, row["channel"], row["post_id"]
    return source, row["question_id"] if source == "tabiturient" else row["post_id"]


def load_inputs():
    """Проверить исходные CSV и присоединить к ним лексические показатели."""
    _, lexical = read_csv(BASE / "База.csv")
    measures = unique_index(lexical, lambda row: (row["source"], row["record_id"]))
    _, annotations = read_csv(ANNOTATIONS)
    marks = unique_index(annotations, lambda row: row["id"])
    rows, roots = [], {}
    seen_keys, seen_ids = set(), set()
    for source, (prefix, expected_sha256) in SNAPSHOTS.items():
        path = RAW / f"{source}.csv"
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected_sha256:
            raise ValueError(f"Снимок {source} изменился, сопоставление ID требует проверки")
        _, snapshot = read_csv(path)
        # Сохранённые ID нумеровались по дате и ключу внутри каждого источника.
        snapshot.sort(key=lambda row: (row["date_local"], row["record_id"]))
        for number, raw in enumerate(snapshot, 1):
            identity = (source, raw["record_id"])
            annotation_id = f"{prefix}{number:04d}"
            mark = marks.get(annotation_id)
            if (
                identity in seen_keys
                or identity not in measures
                or mark is None
                or mark["group"] != f"{source}_{raw['row_type']}"
                or mark["date"] != raw["date_local"]
            ):
                raise ValueError(f"Несогласованная запись {annotation_id}")
            row = dict(raw, source=source, annotation_id=annotation_id)
            row.update({field: measures[identity][field] for field in LEXICAL_FIELDS})
            rows.append(row)
            seen_keys.add(identity)
            seen_ids.add(annotation_id)
            if row["row_type"] in ("question", "post"):
                key = thread_key(row)
                if key in roots:
                    raise ValueError(f"Два корня в ветке {key}")
                roots[key] = row
    if measures.keys() != seen_keys or marks.keys() != seen_ids:
        raise ValueError("Различается состав снимка, лексических показателей или разметки")
    return rows, roots, marks


def build():
    """Сформировать строки сообщений и отдельно итоговые признаки вопросов."""
    rows, roots, marks = load_inputs()
    calendar = load_calendar()
    tabiturient = defaultdict(list)
    messages = []
    for row in rows:
        key = thread_key(row)
        root = roots.get(key)
        own_id = row["annotation_id"]
        if root is None or marks[own_id]["package"] != root["annotation_id"]:
            raise ValueError(f"Разметка и исходный снимок расходятся в связях {own_id}")

        lag = None
        if row["source"] == "tabiturient" and row["row_type"] == "answer":
            day = date.fromisoformat(row["date_local"])
            lag = (day - date.fromisoformat(root["date_local"])).days
            if lag < 0:
                raise ValueError(f"Ответ датирован раньше вопроса: {own_id}")

        message = {field: row.get(field, "") for field in (*SOURCE_FIELDS, *LEXICAL_FIELDS)}
        message.update(annotation_id=own_id, thread_root_id=root["annotation_id"], answer_lag_days=lag)
        messages.append(message)
        if row["source"] == "tabiturient":
            # Тип строки и способ отбора нужны здесь для сводки по вопросу.
            tabiturient[key].append(dict(message, row_type=row["row_type"], selection_method=row["selection_method"]))

    threads = [summarize_thread(members, marks, calendar) for members in tabiturient.values()]
    return messages, threads


def summarize_thread(members, marks, calendar):
    """Отделить наблюдаемость ответа от возможности описать его содержание."""
    question, = (row for row in members if row["row_type"] == "question")
    answers = [row for row in members if row["row_type"] == "answer"]
    day = date.fromisoformat(question["date_local"])
    seen_until = min(CORPUS_END, date.fromisoformat(question["collected_at"][:10]))
    followup = (seen_until - day).days
    if followup < 0 or any(row["answer_lag_days"] > followup for row in answers):
        raise ValueError(f"Нарушена хронология ветки {question['annotation_id']}")
    # Если снимок обрывает окно, по нему нельзя считать отсутствие ответа нулём.
    full_window = followup >= FOLLOWUP_DAYS
    fast = [row for row in answers if row["answer_lag_days"] <= FOLLOWUP_DAYS]
    # Быстроту считаем по доступным ответам, содержание — по пригодной разметке.
    codes = [marks[row["annotation_id"]] for row in fast]
    coded = [mark for mark in codes if mark["screening_only"] == "False" and mark["is_exact_duplicate"] == "False"]
    phase, near = calendar_context(day, calendar)
    qid = question["annotation_id"]
    return {
        "question_annotation_id": qid,
        "question_date": day,
        "selection_method": question["selection_method"],
        "question_admission": int(marks[qid]["t_admission"]),
        "admissions_phase": phase,
        "near_window": near,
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


def export(output, messages, threads):
    columns = [*SOURCE_FIELDS, *LEXICAL_FIELDS, *BASE_FIELDS]
    write_csv(output / "База.csv", columns, messages)
    write_csv(output / "Ветки_Табитуриента.csv", list(THREAD_FIELDS), threads)

    codebook_columns, old_codes = read_csv(BASE / "Кодбук.csv", delimiter=";")
    new_codes = []
    for scope, fields in (("База.csv", BASE_FIELDS), ("Ветки_Табитуриента.csv", THREAD_FIELDS)):
        for name, (label, scale, storage, values, missing, derivation, stats, sources) in fields.items():
            new_codes.append(dict(name=name, label=label, scale=scale,
                                  justification=f"{scope}. Единица и значения: {values}.",
                                  storage=storage, values=values, missing_rule=missing,
                                  derivation=derivation, stats_method=stats,
                                  source_sheets=sources, kind=f"Новая ({scope})"))
    write_csv(output / "Кодбук.csv", codebook_columns, old_codes + new_codes, delimiter=";")



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "Пересчёт_базы")
    output = parser.parse_args().output.resolve()
    # Запись только в новый каталог защищает обе исходные базы от перезаписи.
    messages, threads = build()
    output.mkdir(parents=True, exist_ok=False)
    export(output, messages, threads)
    print(f"Сообщений: {len(messages)}. Веток Табитуриента: {len(threads)}.")


if __name__ == "__main__":
    main()
