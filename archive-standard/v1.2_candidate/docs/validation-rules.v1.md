# Validation Rules v1.1

## 1. Нумерация и неизменяемость
* Значения `seq` в ветке идут строго непрерывно: `1, 2, ..., N` без пропусков и дублей.
* Старые события не редактируются и не удаляются; новые дописываются с `seq = N + 1, ...`.
* Каждое обновление состояния пакета (добавление событий или пересчёт производных файлов) повышает `archive_version` и фиксирует новое состояние (отдельным снапшотом или версией пакета в хранилище с возможностью отката к предыдущей версии).

## 2. Уникальность идентификаторов и принадлежность ветке
* Все `thread_id` в событиях равны `manifest.thread_id`.
* Уникальны в пределах пакета: `event_id`, `actor_id` (в `manifest.actors`), `gap_id` (в `completeness.gaps`), `attachment_id` (в событиях), `correlation_id` (в событиях `tool_call`).
* Каждый `actor_id` события объявлен в `manifest.actors`.

## 3. Ссылки и цепочки событий
* `reply_to_seq`, `correction_meta.target_seq`, `tool_call_meta.parent_seq` указывают на существующее событие с меньшим `seq`.
* Для `correction` поле `correction_meta.target_event_id` совпадает с `event_id` события по `target_seq`.
* Для `tool_result`: `tool_call.seq < tool_result.seq`, `correlation_id` совпадает с `tool_call_meta.correlation_id`, `tool_call_event_id` совпадает с `tool_call.event_id`, `tool_name` совпадает с `tool_call_meta.tool_name`.

## 4. Область захвата, полнота и вложения
* `capture_scope` задаёт границы захваченных событий (`messages_only`, `messages_and_tools`, `all_platform_events`). Если при `capture_scope: "messages_and_tools"` или `"all_platform_events"` отсутствуют доступные инструменты/события — это должно отражаться в `completeness.gaps` (`gaps_detected: true`) либо в `capture_level: "partial_reconstruction"`.
* `gaps_detected: true` требует `len(gaps) >= 1`; `gaps_detected: false` требует `gaps == []`.
* Если `ts` равен `null`, `ts_precision` обязан быть `"unknown"`.
* Сверка вложений:
  * Каждое вложение со статусом `"saved"` в событии должно существовать в пакете и быть указано в `integrity.files`.
  * Каждый файл из `integrity.files`, лежащий в каталоге вложений пакета, должен быть связан с событием в `transcript.jsonl` (никаких «осиротевших» или потерянных вложений без отражения).
  * `attachments_status == "none"` допустим только при полном отсутствии вложений в событиях (`0` записей в `attachments` во всех событиях) и отсутствии файлов в каталоге вложений.
  * Если есть вложения со статусом `"unavailable_in_source"`, `attachments_status` не может быть `"all_saved"` (используется `"partial_missing"`).

## 5. Целостность файлов и пути
* `manifest.json` не входит в `integrity.files`.
* Пути в `integrity.files[*].path` относительные внутри каталога пакета, не начинаются с `/` или буквы диска (`C:\...`) и не содержат сегментов `..`.
* Для каждого файла из `integrity.files` совпадают существование, размер в байтах (`bytes`) и SHA-256 (`sha256`, не равный хэшу пустого файла для непустых файлов).
