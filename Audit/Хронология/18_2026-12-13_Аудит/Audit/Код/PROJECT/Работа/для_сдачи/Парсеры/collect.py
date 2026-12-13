"""Длительный сбор с сохранением состояния. Запуск из папки комплекта."""

import argparse
from pathlib import Path

from . import common
from .pikabu_parser import collect_pikabu, collect_pikabu_sample
from .tabiturient_parser import collect_tabiturient
from .telegram_parser import collect_telegram, collect_telegram_sample

SOURCES = ("telegram", "pikabu", "tabiturient")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("all", *SOURCES), default="all")
    parser.add_argument("--mode", choices=("sample", "archive"), default="sample")
    parser.add_argument("--output", type=Path, help="Отдельный каталог для результатов и состояния.")
    args = parser.parse_args()
    folder = args.output or Path("Новый_сбор") / args.mode
    folder.mkdir(parents=True, exist_ok=True)
    common.ERROR_DIR = folder

    config = {
        "start": "2018-01-01", "end": "2026-10-06", "terms": common.TERMS,
        "output_dir": folder, "demo": False, "limit": None, "pause": 3,
    }
    # Режим sample следует правилам из «Протокол_сбора.txt». Режим archive проходит
    # доступное представление сайта и может занять несколько часов.
    if args.mode == "sample":
        config.update(tabit_mode="sample_ids", tabit_sample_size=400, matcher_version="matcher_v1")
        collectors = (collect_telegram_sample, collect_pikabu_sample, collect_tabiturient)
    else:
        config.update(telegram_mode="feed", pikabu_max_pages=None)
        collectors = (collect_telegram, collect_pikabu, collect_tabiturient)

    for source, collect in zip(SOURCES, collectors):
        if args.source in ("all", source):
            print(f"{source}: начинаем сбор", flush=True)
            driver = common.create_driver()
            try:
                frame = collect(driver, config)
            finally:
                # После ошибки браузер закрывается, файлы состояния остаются.
                driver.quit()
            print(f"{source}: {len(frame)} строк в {folder}", flush=True)


if __name__ == "__main__":
    main()
