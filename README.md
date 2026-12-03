# Восприятие реформ образования в современной России

Комплект для сдачи кодовой и аналитической части проекта. Для запуска используется Python 3.12.

## Сбор данных

Для сдачи первого этапа возьмите два файла из одной папки.

- [Ноутбук с тремя парсерами](stage1/submission/Этап_1_три_парсера.ipynb)
- [Excel с рабочей выборкой](stage1/submission/База_трёх_источников.xlsx)

[Код сборщиков](stage1/src/) и [словарь переменных](stage1/column_dictionary.json) находятся в `stage1/`. В [проверке запуска](stage1/submission/Проверка_запуска.json) записан исходный запуск всех ячеек от 07.10.2026.

Для повторения сбора установите зависимости командой `python -m pip install -r stage1/requirements-dev.txt` из корня репозитория. Откройте ноутбук в Jupyter с рабочей папкой `stage1/submission/`. Нужны Chrome и доступ к Telegram, Пикабу и Табитуриенту. В режиме `FULL_RUN = False` демонстрация сохраняется в отдельный Excel. Для длительного сбора предусмотрен `python collect.py --help` из папки `stage1/`.

## Итоговый анализ ВИ1–ВИ5

- [Результаты и интерпретация](DATA_ANALYSIS.md) и [методология 2.2](METHODOLOGY.md).
- [Ноутбук](analysis_preprint_2026-10-15/analysis.ipynb), [кодификатор](analysis_preprint_2026-10-15/CODEBOOK.txt), [выходные таблицы](analysis_preprint_2026-10-15/tables/) и [рисунки](analysis_preprint_2026-10-15/figures/).
- [HTML-отчёт](analysis_preprint_2026-10-15/report/preprint_analysis.html) для открытия в браузере после скачивания комплекта.

В активированном окружении Python 3.12 выполните из корня репозитория.

```bash
python -m pip install -r analysis_preprint_2026-10-15/requirements.txt
python analysis_preprint_2026-10-15/scripts/analyze.py
python analysis_preprint_2026-10-15/scripts/author_report.py
python analysis_preprint_2026-10-15/scripts/build_report.py
```

Скрипты пересчитывают результаты для 773 из 1094 записей по сохранённой разметке и метаданным. Пересчёт выполняется без доступа к исходным площадкам и языковым моделям. Источники и границы воспроизводимости описаны в [методологии](METHODOLOGY.md) и [README анализа](analysis_preprint_2026-10-15/README.txt).

## Учебный анализ количественных связей

[Материалы задания](analysis_quantitative_2026-11-05/README.md) включают ноутбук, Python-скрипт, график, базу и кодбук. В расчётах по дополненной базе использованы 979 из 1094 записей.

## Архив материалов

Черновики статьи, литературный обзор, пилоты, сборщики второго этапа и предыдущие экспорты доступны в [снимке репозитория до уборки](https://github.com/anyvladdy/education-reform-perceptions-ru/tree/18fb14b2c2405158f0b5408205e0693a2bbfa7c7). Теоретические ссылки в анализе опираются на [литературный обзор](https://github.com/anyvladdy/education-reform-perceptions-ru/blob/18fb14b2c2405158f0b5408205e0693a2bbfa7c7/LITERATURE_REVIEW.md) и [методологию](METHODOLOGY.md).
