# Decision map
repo: для_сдачи | built from: code only | date: 2026-12-09
root problem: Видно, что ВО становится более элитарным, поступить в университет сложнее, а поступление в колледжи, наоборот, становится популярнее (и в какой-то момент тоже сложным) — это политика государства, которому нужны специалисты прямо сейчас, за пять лет, а не через 2+4+2 года. Стало интересно, как государство объясняет приоритизацию СПО, а не ВО. (В словах автора, 09.12.2026.) Технически: этот публичный разговор разбросан по официальным каналам, форумам и сайтам помощи абитуриентам, у которых разные типы сообщений и нет пригодного архива, поэтому сказанное нельзя ни посчитать, ни проверить — проект делает разговор исчислимым, сохраняя привязку каждого числа к сообщению, из которого оно получено.

## D1. Nothing in the sources says how much material exists, yet the study has to fix a slice in advance
- Problem: a defensible, repeatable slice of three archives that publish page by page and never disclose their size, chosen before reading anything
- Given: two public Telegram channels, Pikabu tags, a question-and-answer site, a research period 2018-01-01..2026-10-06, and five tasks that compare genres and years
- Constraints, in order:
  1. No source exposes a complete index or a stable count of its history (the Telegram web feed pages backwards by message ID, Pikabu tag pages rotate new posts in, the Q&A site lists only current questions) -> breaks: "read until the site returns nothing, then call that the population"
  2. Every compared window needs a comparable number of records, because genres and years are compared against each other -> breaks: "take the N most recent records" (one 2026 window would carry every genre)
  3. The topic filter is a lexicon that gets revised while reading (the word for "university" was matched first as a whole word, later as a stem) -> breaks: "re-crawl under the new rule and present the old snapshot as if it had been selected that way"
  4. Each source's readable history starts at a different date (March 2020 vs April 2022 for the two channels) -> breaks: "assume every year is equally observable"
- Decision: bounded quota sampling frame — fixed calendar cut-offs plus a per-window target count and an explicit relevance lexicon; each record carries the window, the selection method and the matched terms that put it in the sample
- Options:
  - Exhaustive backward crawl until the site runs out: easiest to describe, but unbounded in time, silently truncated by the site, and leaves no denominator you can state (rejected)
  - Fixed cut-off, read backwards from it until N thematic hits: repeatable and comparable across years, but it is a seasonal sample, so per-year frequencies are not population shares (chosen for Telegram)
  - Systematic fixed-step page grid per tag with per-period quotas and top-up pages around a dated anchor: covers the whole history cheaply, but the step can jump over a thin period (chosen for Pikabu)
  - Uniform random draw of record IDs over the whole ID range: unbiased inside the range, but most drawn pages are deleted or off-topic (chosen for the Q&A site, seed 42)
- Evidence: code only
- Where:
  - Парсеры/collect.py::main — one entry point, mode sample or archive, shared period bounds
  - Парсеры/telegram_parser.py::collect_telegram_sample — 30 posts per channel-year read back from the 31 July cut-off, ID bisection to find the boundary
  - Парсеры/pikabu_parser.py::collect_pikabu_sample — step-10 tag page grid, three period quotas, top-up pages around a dated anchor
  - Парсеры/tabiturient_parser.py::collect_tabiturient — seeded random ID draw plus pilot IDs, written to a saved manifest
  - Парсеры/common.py::keyword_hits — the versioned lexicon that decides relevance; hits kept on the row
  - Анализ.ipynb::cutoff_posts — the analysis re-selects the seasonal window from the provenance string stored at collection

## D2. Four kinds of unit with different nesting have to become one comparable corpus
- Problem: posts, comments, questions and answers must be countable side by side as genres while every reply stays attached to the thing it replies to
- Given: three site parsers, each with its own column set, and a requirement that genres be compared within one table
- Constraints, in order:
  1. Units nest (a comment belongs to a post, an answer to a question) but the analysis needs one row per message -> breaks: "separate parent and child tables joined at analysis time"
  2. Comparisons run across genres, so a genre column and identical shared fields are needed -> breaks: "one sheet per site with site-specific columns"
  3. The same record is reachable from several entry points (one post through two tags, one Telegram post through two windows) -> breaks: "append whatever each pass returned"
  4. Dates arrive in incompatible shapes (ISO with offset, plain day strings, site-local times) -> breaks: "compare raw date strings"
- Decision: single normalized fact table — one row per message with source, unit type, stable content id, local date, text, url and a self-referencing parent key; source-specific fields survive as optional extras
- Options:
  - Per-source tables joined in the notebook: keeps native fields pristine, but every metric rebuilds a union view and the genre comparison is re-invented each time (rejected)
  - One wide table with all source columns and blanks: trivial to append, but a blank cannot distinguish "not applicable here" from "missing" (rejected as such; non-applicability is written into the field dictionary instead)
  - One normalized row per message plus genre and parent key (chosen)
  - Keep the raw DOM or JSON per page: full fidelity, but nothing can be joined without writing a loader first (rejected)
- Evidence: code only
- Where:
  - Парсеры/prepare_data.py::prepare_frame — adds record_id, unit type, local date, year, period on top of each source's columns
  - Парсеры/prepare_data.py::validate_relations — asserts every comment and answer has its root present in the same table
  - Парсеры/tabiturient_parser.py::parse_tabiturient — one row per question and per top-level answer, sharing the question id
  - Парсеры/pikabu_parser.py::parse_pikabu_post — post row plus its visible comments with a parent comment id
  - Парсеры/telegram_parser.py::read_telegram_message — collapses a media album to its lowest message id so the album is one row
  - Подготовка_данных.py::build — projects all three sources onto the shared field list and attaches the thread root

## D3. An hours-long browser crawl will be interrupted, and a second run must continue it
- Problem: interruption at an arbitrary point (dead session, access check, machine asleep) must not throw away hours of work or duplicate it, and a resumed run must not mix two different selection rules
- Given: candidate lists per source, per-page DOM, a laptop with no database and no server
- Constraints, in order:
  1. Interruption can land mid-write -> breaks: "accumulate in memory and write the table once at the end"
  2. Resuming after changing the period, the lexicon or the channel list would silently blend two samples -> breaks: "just append to whatever file is on disk"
  3. The same unit is revisited across passes (a post found by a second tag, a question already processed) -> breaks: "process every candidate again every run"
  4. State has to be readable by a person who never runs the crawler -> breaks: "binary or pickle state"
- Decision: resumable crawl state — one JSON checkpoint per source holding the settings signature, the completed work list, the rows so far and the coverage counters, replaced atomically after every page or unit
- Options:
  - Restart from zero each run: nothing to corrupt, but hours of duplicate traffic and a higher chance of being blocked (rejected)
  - Append-only task log replayed on start: robust and auditable, but replay logic grows with every task kind (kept only in the shape of done-lists plus rows)
  - JSON snapshot guarded by a settings signature, swapped in atomically per unit (chosen)
  - A transactional database: correct, but adds an install step to a course deliverable (rejected)
- Evidence: code only
- Where:
  - Парсеры/telegram_parser.py::collect_telegram — settings signature check, per-channel cursor and seen ids in the checkpoint
  - Парсеры/telegram_parser.py::collect_telegram_sample — one task per channel and cut-off, each with its own before-cursor and status
  - Парсеры/pikabu_parser.py::_pk_save_json — temp file plus atomic replace, retried on a transient write lock
  - Парсеры/tabiturient_parser.py::collect_tabiturient — done list of question ids and accumulated rows rewritten after each thread
  - Парсеры/pikabu_parser.py::discover_pikabu — per-tag page cache so a resumed grid reads found links from disk
  - Парсеры/collect.py::main — one output folder per run holds both results and state

## D4. A blocked page, a deleted question and "nothing matched" all look like an empty result
- Problem: the run has to keep the difference between "we looked and there was nothing" and "we could not look", and must never end quietly on a half-read source
- Given: three sites that rate-limit, a browser that can die, per-unit parse code that can throw, and a later analysis that reads absence as a zero
- Constraints, in order:
  1. Access checks and CAPTCHAs are ordinary, not exceptional -> breaks: "retry in a loop until something comes back" (it either never returns or gets the address banned)
  2. A partially read channel biases every frequency computed on that channel -> breaks: "finish the run with whatever we have and report it"
  3. One unreadable advertisement card must not end a crawl of thousands of pages -> breaks: "abort the whole run on the first failure"
  4. Deleted content cannot be detected or recovered at all -> breaks: "present the snapshot as the complete archive"
- Decision: error classification with fail-closed coverage — typed failures (access denied, lost session, parse error), a per-task status, an append-only error journal, and a run that ends with a non-zero error when a source is unfinished
- Options:
  - Best effort, log and continue: resilient, but silently incomplete (chosen only for single unreadable units)
  - Abort on the first error: maximal caution, one bad card ends an hours-long crawl (rejected)
  - Classify and treat differently: abort on access denial, log and skip a single unit, fail at the end if any channel or tag is unfinished (chosen)
  - Rotate proxies and user agents to keep going: defeats the site's own access control and is refused in code (rejected)
- Evidence: code only
- Where:
  - Парсеры/common.py::load_page — three attempts for transient faults, explicit stop on access checks and certificate pages, no workaround
  - Парсеры/common.py::note_error — appends source, url and reason to a per-source journal
  - Парсеры/telegram_parser.py::collect_telegram — per-task status access_blocked, error, complete, then a raised error naming the unfinished channels
  - Парсеры/pikabu_parser.py::discover_pikabu — a stop reason per tag (page limit, three empty pages, two pages older than the period, three pages without new ids)
  - Парсеры/pikabu_parser.py::collect_pikabu — sentinel stop file and a candidate limit that logs "collection incomplete" instead of silently stopping
  - Данные_сбора/protocol/telegram_coverage.csv::status, stop_reason — the audit table the write-up quotes

## D5. Labels were attached in file order, and the analysis has to re-derive those identities later
- Problem: the semantic labels are keyed to zero-padded sequence numbers produced by sorting a file, so a re-derived table must reproduce those keys exactly or attach a label to the wrong message
- Given: three raw CSVs with content ids, a label table keyed by source prefix plus sequence number, and three lexical indicator columns keyed by source plus content id
- Constraints, in order:
  1. The key came from sorting by date and content id and numbering per source -> breaks: "key labels by row position or by a fresh auto-increment"
  2. Any edit to a raw CSV (re-export, re-sort, one extra row) shifts every number after it -> breaks: "trust the file that happens to be on disk"
  3. Three inputs (snapshot, indicators, labels) must describe the same set of records -> breaks: "left-join and let a missing label become a blank"
  4. The submitted base must stay byte-identical while derivation is repeated -> breaks: "write recalculated tables back over the inputs"
- Decision: content-addressed snapshot pinning — a manifest records a hash per raw file with row and package counts; derivation recomputes the positional ids and then refuses to continue unless hash, id, genre, date, batch link and the set of keys all agree
- Options:
  - Re-join labels by content id only: cleanest, but the delivered label table is keyed positionally and cannot be re-keyed without editing the submitted artifact (rejected)
  - Recompute positional ids and verify against hash plus a full three-way key comparison (chosen)
  - Freeze a copy of every input into the output folder: safe against drift, duplicates the corpus in the deliverable (rejected)
  - Version the corpus and let labels lag behind: right at scale, overkill for one snapshot (rejected)
- Evidence: code only
- Where:
  - Подготовка_данных.py::load_inputs — hash check, sorted numbering to source-prefixed ids, per-row agreement of genre and date, set equality of all three inputs
  - Данные_анализа/input_manifest.json — per-source hash, rows, packages, batches, text volume
  - Подготовка_данных.py::unique_index — duplicate keys refused before any lookup table is built
  - Анализ.ipynb::corpus — merges messages with labels one-to-one and aborts if either side loses a row
  - Подготовка_данных.py::main — output directory must not exist, so a rerun cannot overwrite the submitted tables

## D6. A written reading protocol has to become columns that support per-code counts
- Problem: 1094 messages read against one protocol must turn into a table where each code can be counted on its own known set, and where nobody can mistake inference for observation
- Given: a coder protocol with about twenty fields per message, several of them multi-valued; a model produced the labels in batches; the authors accepted the result
- Constraints, in order:
  1. Several codes co-occur in one message (three kinds of justification, several topics) -> breaks: "one categorical column naming the message's category"
  2. Many codes are only meaningful for a subset of units (answer mechanisms only for answers, question type only for questions) -> breaks: "one uniform column set for every genre"
  3. No independent human re-coding was done, and a supervisor will ask who assigned each label -> breaks: "describe the labels as expert or human codes and report human-model agreement"
  4. Screening decisions must stay in the table, not vanish from the denominator -> breaks: "delete the rows judged irrelevant"
- Decision: flat binary code matrix — the multi-valued protocol is flattened into one wide row per message with a 0/1 column per code, a genre column, a batch key and two process flags (screening only, exact duplicate), while a separate file states what was and was not human-verified
- Options:
  - Keep the nested per-unit output and parse it at analysis time: faithful, but every table needs its own parser and no field passport can be written (rejected)
  - Wide 0/1 columns plus process flags plus a field passport (chosen)
  - Long format, one row per unit and code: ideal for counting, awkward for the column-by-column review the course requires (rejected)
  - Model labels used directly with no review: cheapest, but nobody can answer who coded it (rejected; the authors reviewed and accepted the decisions, and the record says exactly that)
- Evidence: code only
- Where:
  - Данные_сбора/Кодификатор_ВИ1-ВИ5.txt — the reading protocol: units, allowed values, exclusion rules, output contract
  - Данные_анализа/Разметка.csv — one wide row per id, a column per code plus batch, screening-only and exact-duplicate flags
  - Данные_анализа/author_review_confirmation.json — declares the scope: model coding, author acceptance, no independent human labels, no agreement statistic
  - Подготовка_данных.py::summarize_thread — removes screening-only and duplicate rows from the content denominator only
  - Данные_анализа/Кодбук.csv — the field passport: scale, storage, missing rule, derivation, statistic per column

## D7. A zero in the wrong place would read as evidence
- Problem: most interesting rates are defined on a subset (branches old enough to have been answered, answers usable for coding), so each measure needs its own known population and missing must not become zero
- Given: a snapshot cut on 06.10.2026, questions published right up to that date, and three branch measures defined on three different subsets
- Constraints, in order:
  1. A question posted three days before the snapshot cannot demonstrate "no answer within seven days" -> breaks: "fill the missing outcome with 0"
  2. "Answered quickly" is computed from every visible answer, while "what the quick answer said" is computed only from usable codes -> breaks: "one denominator for the whole notebook"
  3. Some derived fields are legitimately undefined (lag with no answer, phase for a year absent from the calendar) -> breaks: "a sentinel such as -1 or 999"
  4. Whoever reads a share immediately asks "out of how many?" -> breaks: "print a percentage with no numerator"
- Decision: typed denominators — every measure carries its own known set, undefined is a real null rather than a zero, and each table prints numerator, known and missing together
- Options:
  - One global N for every table: simple, but every rate would be computed against the whole corpus and misread (rejected)
  - Drop any row with a missing value: clean arithmetic, deletes exactly the recent branches the season comparison needs (rejected)
  - Impute zeros: keeps N stable and invents evidence (rejected)
  - Per-measure known set with a window-completeness guard, printed next to the numerator (chosen)
- Evidence: code only
- Where:
  - Подготовка_данных.py::summarize_thread — observation window, completeness guard, null instead of zero for incomplete windows
  - Подготовка_данных.py::THREAD_FIELDS — each branch field declares its own missing rule and source genre
  - Анализ.ipynb::frequency — prints has-feature, known, missing and share for every code
  - Анализ.ipynb::lexical — a separate eligibility rule for the lexical analysis, independent of the relevance filter
  - Анализ.ipynb::proportions — every share printed as numerator over denominator with an explicit no-observations fallback

## D8. The claim is about timing, but the corpus has no control group and uneven years
- Problem: the expectation is that answers come faster while applications are open, yet there is no untreated comparison group, deadlines move between years, and the volume of messages is not comparable across years
- Given: question dates 2020-2026, a hand-built calendar of application openings and deadlines per year, and branches with an answer-within-seven-days outcome
- Constraints, in order:
  1. Deadlines shift yearly and the calendar covers 2021-2026 only -> breaks: "one global before/after split over the pooled corpus"
  2. The year mix alone can produce a pooled difference -> breaks: "compare the two phases on the whole corpus and report a single number"
  3. July is seasonal for reasons unrelated to admissions -> breaks: "attribute the whole difference to the application window"
  4. Some year and phase cells are nearly empty -> breaks: "one significance test over the whole contingency table"
- Decision: within-year stratified comparison — each question is joined to its own year's window, labelled before, during or after, the difference is computed only in years that contain both phases and weighted by branch counts, then re-estimated on narrowing slices (neighbouring weeks, random-id subsample, admissions-topic questions)
- Options:
  - Pooled before/after difference: one explainable number, confounded by year composition (rejected)
  - Per-year difference with equal weights: removes the mix, gives a year with two branches the same voice as a large one (rejected)
  - A fully interacted model with year effects and clustered errors: statistically right, outside the course's methods and unreadable for the supervisor (rejected)
  - Year-matched difference, weighted by branch counts, plus sensitivity slices (chosen)
- Evidence: code only
- Where:
  - Данные_анализа/Календарь.csv — one row per year with opening, deadline, source url and declared scope
  - Подготовка_данных.py::calendar_context — before, during or after plus a 28-day proximity flag, both boundaries inclusive
  - Подготовка_данных.py::load_calendar — rejects a year whose boundaries fall outside that year or invert
  - Анализ.ipynb::compare_windows — contingency table by year and phase, paired years only, weighted by branch counts
  - Анализ.ipynb::speed_slices — near-window, random-id and admissions-topic re-estimates of the same contrast

## D9. Someone else opens the deliverable once, offline, and must get the same numbers
- Problem: the reviewer runs the analysis on another machine with no browser and no network, must reproduce every reported number from one file, and must not be able to disturb the submitted corpus
- Given: crawler code, a raw snapshot with collection logs, a pair of derived message and branch tables, and a notebook whose eleven code cells answer five tasks
- Constraints, in order:
  1. The run must succeed offline from a fresh kernel -> breaks: "one notebook that crawls and then analyses"
  2. Any write into a submitted input destroys the next reproduction -> breaks: "update the base workbook in place"
  3. The field passport has to match the actual columns or it will drift from them -> breaks: "a codebook written by hand after the fact"
  4. Numbers quoted in prose must equal numbers in the tables -> breaks: "type the conclusions into the summary sheet by hand"
- Decision: staged offline pipeline with a frozen input contract — collection over the network, derivation from raw snapshots into a fresh folder, analysis from one workbook to one workbook, each stage re-runnable and none reading across the boundary
- Options:
  - One notebook doing everything: single artifact, useless offline and mixes two trust levels (rejected)
  - Scripts that emit tables, then a notebook that reads the workbook (chosen)
  - A database between the stages: better queries, but the reviewer would have to install and seed it (rejected)
  - Notebook reading derived CSV files directly: one less file, but the submitted workbook is what the reviewer opens and what the numbers must match (rejected)
- Evidence: code only
- Where:
  - Парсеры/collect.py::main — the network stage, one collector per source into its own folder
  - Подготовка_данных.py::build — the derivation stage: raw snapshots and labels in, message and branch tables out
  - Подготовка_данных.py::export — writes the branch table and appends generated passport rows to the codebook
  - Анализ.ipynb::messages — the analysis stage opens only the input workbook and its three sheets
  - Анализ.ipynb::result_path — builds the output workbook in a temporary directory, replaces the target only on success
  - README.txt — the run order and which stage is allowed to write where
