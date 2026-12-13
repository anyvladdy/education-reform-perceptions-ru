"""Табитуриент: список вопросов → полные ветки → одна таблица связанных сообщений."""
import json
import random
import re
import time
from copy import copy
from datetime import datetime
from pathlib import Path

import pandas as pd
from selenium.common.exceptions import InvalidSessionIdException

from .common import MOSCOW, keyword_hits, load_page, note_error, parse_count, within_period

TABIT_URL = 'https://tabiturient.ru/question/'
PILOT_IDS = {1, 4538, 4892, 4898, 4901, 4908, 4910, 4915}
TABIT_TERMS = [
    'СПО', 'колледж', 'техникум', 'ПТУ', 'высшее образован', 'диплом',
    '10 класс', 'десятый класс', '9 класс', 'престиж', 'не прой', 'не прош',
    'не поступ', 'не взяли', 'не приняли', 'передум', 'попроще', 'отказ',
    'не туда', 'низкие баллы', 'мало баллов', 'платн', 'дорого', 'перевест',
    'перевод', 'целево', 'бюджет', 'профессия', 'профессию', 'нужен ли',
    'нужно ли', 'стоит ли', 'работать', 'трудоустрой', 'не потян',
]
MONTHS = dict(zip('января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split(), range(1,13)))


def tabit_text(node):
    if node is None:
        return ''
    node = copy(node)
    for label in node.select('[class*="slivmore-pre-"]'):
        label.decompose()  # Убираем «Показать полностью», продолжение уже есть в DOM.
    return node.get_text(' ', strip=True)


def tabit_date(node):
    date = node.select_one('[itemprop="dateCreated"][datetime]')
    if date:
        return date['datetime'][:10]  # Сайт показывает день; псевдоточное время не используем.
    match = re.search(r'(\d{1,2})\s+(' + '|'.join(MONTHS) + r')\s+(20\d{2})', node.get_text(' ', strip=True))
    return f'{match[3]}-{MONTHS[match[2]]:02d}-{int(match[1]):02d}' if match else None


def listed_reply_counts(soup):
    """Связать ID видимых вопросов со счётчиками в публичном списке."""
    reply_counts = {}
    for link in soup.select('#resultsliv a[href*="/question/n/?"]'):
        match = re.search(r'/question/n/\?(\d+)$', link.get('href', ''))
        card = link.find_parent('div', class_='p20')
        if not match or card is None:
            continue
        answer_link = next((a for a in card.select('a') if 'Ответов' in a.get_text()), None)
        counter = answer_link.find('b') if answer_link else None
        reply_counts[match[1]] = parse_count(counter.get_text()) if counter else None
    return reply_counts


def parse_tabiturient(soup, card, config):
    """Вернуть вопрос и ответы верхнего уровня в общей схеме записей."""
    qid = card['question_id']
    question = soup.select_one(f'#voprosdivin{qid}')
    if question is None:
        raise ValueError('Не найдена карточка вопроса: изменилась разметка или вопрос удалён')
    qtext = tabit_text(question.select_one('[itemprop="text"]'))
    tags = '; '.join(x.get_text(' ',strip=True) for x in question.select('.button5 b'))
    hits = keyword_hits(qtext + ' ' + tags, config.get('tabit_terms', TABIT_TERMS))
    qdate = tabit_date(question)
    if not qdate:
        raise ValueError('missing_date: у вопроса не найдена дата публикации')
    if not hits or not within_period(qdate,config['start'],config['end']):
        return []
    answers = soup.select('#resultdivcomment > .answ1[id^="commentpad"]')
    rows = []
    for kind, node in [('question',question)] + [('answer',a) for a in answers]:
        ident = qid if kind == 'question' else re.search(r'(\d+)$',node['id'])[1]
        date = tabit_date(node)
        if not date:
            note_error('tabiturient',card['url'],f'{kind} {ident}: дата отсутствует')
            continue
        if not within_period(date,config['start'],config['end']):
            continue
        author = node.select_one('[itemprop="author"]')
        author_text = author.get_text(' ',strip=True) if author else ''
        university = bool(re.search(r'при[её]мн\w* комисси',author_text,re.I))
        comments_link = node.select_one('a[onclick^="showdopcomment"] b')
        vote = node.select_one('[itemprop="upvoteCount"]')
        rows.append(dict(record_id=f'{kind}_{ident}', row_type=kind, question_id=qid,
                         answer_id=ident if kind=='answer' else None,
                         url=card['url'] + (f'#commentpad{ident}' if kind=='answer' else ''),
                         date=date, text=tabit_text(node.select_one('[itemprop="text"]')),
                         tags=tags, author_type='university_label' if university else ('question_author' if kind=='question' else 'user'),
                         organization=author_text if university else None, likes=parse_count(vote.text) if vote else None,
                         replies_reported=card.get('replies_reported'), answers_in_dom=len(answers),
                         nested_comments_reported=parse_count(comments_link.text) if comments_link else None,
                         matched_terms='; '.join(hits),
                         collected_at=datetime.now(MOSCOW).isoformat(timespec='seconds'),
                         comments_scope='answers in initial DOM; nested comments not loaded'))
    return rows


def collect_tabiturient(driver, config):
    """Обойти выбранные или все ID вопросов и собрать видимые ответы."""
    folder = Path(config['output_dir'])
    folder.mkdir(parents=True, exist_ok=True)
    mode = config.get('tabit_mode', 'archive_ids')
    if mode not in {'sample_ids', 'archive_ids'}:
        raise ValueError(f'Неизвестный режим сбора Табитуриента: {mode}')
    manifest_path = folder / 'tabiturient_sample_ids.json'
    if mode == 'sample_ids' and manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        ids = manifest['ids']
        # У старых планов счётчиков нет. При продолжении не подставляем
        # сегодняшнее значение вместо счётчика на момент отбора.
        reply_counts = manifest.get('replies_reported', {})
    else:
        soup = load_page(driver, TABIT_URL, '#resultsliv a[href*="/question/n/?"]')
        reply_counts = listed_reply_counts(soup)
        if not reply_counts:
            raise ValueError('В списке Табитуриента не найдено ни одного ID вопроса')
        maximum = max(map(int, reply_counts))
        if mode == 'sample_ids':
            # Фиксированный seed повторяет отбор из того же диапазона ID.
            sample_size = min(config.get('tabit_sample_size', 400), maximum)
            random_ids = random.Random(42).sample(range(1, maximum + 1), sample_size)
            ids = sorted(set(random_ids) | PILOT_IDS)
            manifest = {
                'maximum': maximum, 'seed': 42, 'ids': ids,
                'replies_reported': {str(qid): reply_counts[str(qid)] for qid in ids if str(qid) in reply_counts},
            }
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
        else:
            ids = range(1, maximum + 1)
    candidates = [
        {'question_id': str(qid), 'url': f'{TABIT_URL}n/?{qid}', 'replies_reported': reply_counts.get(str(qid))}
        for qid in ids
    ]
    discovered = len(candidates)
    if config.get('demo'):
        candidates = candidates[-config.get('limit', 20):]
    path = folder / 'tabiturient_checkpoint.json'
    signature = [config['start'],config['end'],config.get('tabit_terms',TABIT_TERMS),bool(config.get('demo')),mode,config.get('tabit_sample_size',400)]
    state = json.loads(path.read_text(encoding='utf-8')) if path.exists() else dict(signature=signature,done=[],rows=[],audit=[])
    if state['signature'] != signature:
        raise ValueError('Изменены настройки: выберите новую output_dir')
    for i,card in enumerate(candidates,1):
        if card['question_id'] in state['done']:
            continue
        try:
            soup = load_page(driver,card['url'],'body')
            question = soup.select_one(f'#voprosdivin{card["question_id"]}')
            if question is None and 'Этот вопрос не существует или был удален' not in soup.get_text(' ',strip=True):
                raise ValueError('Неожиданная страница без вопроса и без явной отметки об удалении; ID оставлен для повтора')
            rows = parse_tabiturient(soup,card,config) if question else []
            selection_method = 'archive_ids'
            if mode == 'sample_ids':
                selection_method = 'purposive_seed' if int(card['question_id']) in PILOT_IDS else 'random_id_seed42'
            for row in rows:
                row['selection_method'] = selection_method
            state['rows'].extend(rows)
            state['done'].append(card['question_id'])
            state['audit'].append(dict(question_id=card['question_id'],url=card['url'],date=tabit_date(question) if question else None,
                                       status='selected' if rows else ('not_matched_or_out_of_period' if question else 'not_found_confirmed'),rows=len(rows)))
        except (PermissionError, InvalidSessionIdException):
            raise
        except Exception as error:
            note_error('tabiturient',card['url'],str(error))
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(state,ensure_ascii=False),encoding='utf-8'); temporary.replace(path)
        pd.DataFrame(state['rows']).to_csv(folder/'tabiturient.csv',index=False,encoding='utf-8-sig')
        pd.DataFrame(state['audit']).to_csv(folder/'tabiturient_audit.csv',index=False,encoding='utf-8-sig')
        print(f'Tabiturient: {i}/{len(candidates)} threads, {len(state["rows"])} rows',flush=True)
        time.sleep(config.get('pause',1.5))
    frame = pd.DataFrame(state['rows'])
    if not frame.empty:
        frame = frame.drop_duplicates('record_id').sort_values(['date','question_id','row_type']).reset_index(drop=True)
        for col in ['likes','replies_reported','answers_in_dom','nested_comments_reported']:
            frame[col] = pd.to_numeric(frame[col],errors='coerce').astype('Int64')
    frame.to_csv(folder/'tabiturient.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame([dict(source='tabiturient',discovered=discovered,candidates=len(candidates),
                       completed=len(state['done']),rows=len(frame),start=config['start'],end=config['end'])]).to_csv(folder/'tabiturient_coverage.csv',index=False,encoding='utf-8-sig')
    return frame
