"""Повторно прочитать сохранённые адреса обычным браузером Selenium."""

import time

import pandas as pd

from .common import keyword_hits, load_page, note_error, within_period
from .pikabu_parser import parse_pikabu_post
from .tabiturient_parser import parse_tabiturient
from .telegram_parser import read_telegram_message


def repeat_telegram(driver, saved, config, limit):
    """Отобрать целевой пост по паре из имени канала и номера сообщения."""
    rows = []
    seeds = saved[["channel", "post_id"]].drop_duplicates().head(limit)
    for channel, post_id in seeds.itertuples(index=False, name=None):
        url = f"https://t.me/s/{channel}/{post_id}"
        soup = load_page(driver, url, ".tgme_channel_history")
        failure = "Целевой пост не найден или больше не проходит отбор"
        for message in soup.select(".tgme_widget_message[data-post]"):
            # В выдаче бывают соседние карточки. Ошибка в одной из них
            # не должна прерывать поиск публикации с нужным номером.
            try:
                post = read_telegram_message(message)
            except (ValueError, KeyError, TypeError) as error:
                if message.get("data-post") == f"{channel}/{post_id}":
                    failure = str(error)
                continue
            if (post["channel"], post["post_id"]) != (channel, post_id):
                continue
            hits = keyword_hits(post["text"], config["terms"])
            if hits and within_period(post["published_at"], config["start"], config["end"]):
                post.update(matched_terms="; ".join(hits), query_matches="",
                            selection_method="saved_sample_reread")
                rows.append(post)
                break
        else:
            note_error("telegram", url, failure)
        time.sleep(config["pause"])
    return pd.DataFrame(rows)


def repeat_pikabu(driver, saved, config, limit):
    """Перечитать исходные посты и видимые комментарии к каждому посту."""
    rows = []
    urls = saved.loc[saved["row_type"].eq("post"), "url"].drop_duplicates().head(limit)
    for url in urls:
        soup = load_page(driver, url, "article.story")
        rows.extend(parse_pikabu_post(soup, url, config, {"method": "saved_sample_reread", "tags": []}))
        time.sleep(config["pause"])
    return pd.DataFrame(rows).drop_duplicates("record_id") if rows else pd.DataFrame()


def repeat_tabiturient(driver, saved, config, limit):
    """Использовать ID вопросов, чтобы не открывать один адрес для каждого ответа."""
    rows = []
    questions = saved.loc[saved["row_type"].eq("question"), ["question_id", "url"]]
    for question_id, url in questions.drop_duplicates("question_id").head(limit).itertuples(index=False, name=None):
        soup = load_page(driver, url, "body")
        if not soup.select_one(f"#voprosdivin{question_id}"):
            note_error("tabiturient", url, "Вопрос отсутствует в доступной странице")
            continue
        items = parse_tabiturient(soup, {"question_id": str(question_id), "url": url}, config)
        for row in items:
            row["selection_method"] = "saved_sample_reread"
        rows.extend(items)
        time.sleep(config["pause"])
    return pd.DataFrame(rows).drop_duplicates("record_id") if rows else pd.DataFrame()
