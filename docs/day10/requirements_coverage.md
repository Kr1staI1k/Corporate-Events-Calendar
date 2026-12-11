# Покрытие требований тестами

Матрица: критерий приёмки из user stories → где он проверяется. Автотесты запускаются командой `python -m pytest`, ручные сценарии — по `01_manual_checklist.md`.

| US | Критерий приёмки | Где проверяется | Статус |
|---|---|---|---|
| US-1 | событие отображается в календаре на нужном дне и месяце | `test_web.py::test_create_event_shows_on_right_day`, `test_event_spanning_midnight_shown_on_both_days`; чек-лист №2 | Покрыто автотестами |
| US-2 | событие сохраняется после перезапуска; пустые обязательные поля блокируют сохранение | `test_events.py::test_create_event_saved_and_listed`, `test_required_fields_block_saving`; `test_web.py::test_form_errors_keep_input_and_show_messages`; чек-лист №3, №4, №23 | Покрыто автотестами |
| US-3 | отмена помечает событие отменённым и убирает из списка предстоящих; изменения видны подписчикам | `test_events.py::test_cancel_marks_status_and_is_idempotent`; `test_web.py::test_edit_and_cancel_flow`; чек-лист №7, №8 | Покрыто автотестами |
| US-4 | окончание раньше начала даёт понятную ошибку; пересечение по месту и времени блокируется с сообщением | `test_events.py::test_end_before_start_gives_clear_error`, `test_overlap_variants`, `test_touching_intervals_are_not_conflicts`; `test_web.py::test_overlap_message_names_conflicting_event`; чек-лист №4–6 | Покрыто автотестами |
| US-5 | повторная подписка не создаёт дубликат | `test_subscriptions_reminders.py::test_repeat_subscribe_makes_no_duplicates`; `test_web.py::test_subscribe_flow_and_duplicate`; чек-лист №10–12 | Покрыто автотестами |
| US-6 | напоминание уходит на тестовый SMTP за заданное время; повторный запуск не шлёт письмо дважды | `test_subscriptions_reminders.py::test_reminder_sent_once_even_on_rerun`, `test_smtp_failure_is_retried_then_marked_failed`; `test_smtp.py::test_full_chain_subscribe_to_real_email`; чек-лист №21, №22 | Покрыто автотестами и проверено на реальном SMTP |
| US-7 | CSV открывается в Excel; iCal импортируется в почтовый клиент; даты совпадают с календарём | `test_export.py` (формат, экранирование, время); `test_web.py::test_exports_download`; чек-лист №19, №20 | Покрыто автотестами |
| US-8 | сотрудник без права редактирования получает отказ; ответственный не может изменить чужое событие | `test_events.py::test_employee_cannot_create`, `test_organizer_cannot_edit_foreign_event`; `test_web.py::test_foreign_organizer_cannot_edit_or_cancel`, `test_admin_assigns_role`; чек-лист №9, №18 | Покрыто автотестами |
| US-9 | фильтр по категории и датам работает, результат обновляется при изменении фильтра | `test_web.py::test_filters_category_and_dates`, `test_bad_filters_do_not_crash`; чек-лист №14, №15 | Покрыто автотестами |
| US-10 | список подписчиков видит только ответственный за событие | `test_subscriptions_reminders.py::test_subscribers_visible_only_to_responsible`; `test_web.py::test_subscribers_list_only_for_responsible`; чек-лист №13 | Покрыто автотестами |