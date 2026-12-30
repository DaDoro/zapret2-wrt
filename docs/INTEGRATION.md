---
title: "API, ubus, хуки hooks.d и Watchdog в zapret2-wrt"
description: "Открытый Pull/Push API zapret2-wrt: JSON-статус schema 1, все 37 методов ubus, 10 событий и 7 переменных hooks.d/, примеры для Telegram, Home Assistant, logger и cron Watchdog."
---

# Интеграция, API, хуки и Watchdog / Integration, API, Hooks & Watchdog

[Русский](#ru) · [English](#english) · [Главная](index.md) · [README EN](https://github.com/DaDoro/zapret2-wrt/blob/main/README.en.md)

`zapret2-wrt` предоставляет открытые Pull- и Push-интерфейсы без отдельного демона мониторинга. Обработка запросов и выполнение хуков используют оперативную память.

---

<a id="ru"></a>
## Русский

### 1. Pull API (`schema: 1`)

Получить актуальный снимок состояния можно тремя эквивалентными способами:

```sh
ubus call zapret2 status
zapret2-ctl status --json
cat /var/run/zapret2/status.json
```

Пример JSON-ответа (`schema: 1`, формируется в `lib/status.sh`):

```json
{
  "schema": 1,
  "timestamp": 1760000000,
  "health": "ok",
  "issues": [],
  "service": {
    "enabled": true,
    "running": true,
    "pid": 4321,
    "uptime_sec": 3600,
    "rss_kb": 1720,
    "respawn_count": 0
  },
  "versions": {
    "package": "1.0.0",
    "nfqws2": "1.0.9",
    "presets": "builtin"
  },
  "strategy": {
    "mode": "preset",
    "name": "general_ALT13",
    "id": "general_ALT13",
    "tcp_ts_required": false,
    "toggles": {
      "game_filter": "disabled",
      "ipset_mode": "none",
      "youtube_ws": "disabled",
      "autohostlist": false
    }
  },
  "network": {
    "ports_tcp": "80,443",
    "ports_udp": "443,19294-19344,50000-50100",
    "flowoffload": "hardware",
    "fw4_offload_conflict": false,
    "excluded_devices": 0
  },
  "nfqueue": {
    "qnum": 200,
    "packets_tcp": 12450,
    "packets_udp": 3120,
    "queue_dropped": 0,
    "user_dropped": 0
  },
  "last_event": {
    "type": "started",
    "timestamp": 1759996400,
    "reason": "boot"
  }
}
```

Возможные значения `health`: `"ok"`, `"degraded"`, `"down"`, `"unknown"`, `"stopped"`.
Примеры значений `issues` включают `nfqueue_missing`, `nfqueue_unavailable`, `"fw4_offload_conflict"`, `"debug_log_enabled"`, `"queue_dropped"`.

### 2. Все 37 методов `ubus` (`zapret2`)

#### Методы чтения (15)

| Метод | Параметры | Назначение |
| --- | --- | --- |
| `status` | — | Полный JSON-статус (`schema: 1`) |
| `presets` | — | Список доступных пресетов |
| `fakes` | — | Список `.bin`-фейков и активные `discord`/`game` |
| `list_stats` | — | Размеры и число строк всех списков |
| `list_show` | `name`, `scope` (`user`/`system`/`runtime`) | Содержимое списка (до 128 KiB в ответе) |
| `check_domain` | `domain` | Проверка попадания домена/URL в списки и профили |
| `devices` | — | Обнаруженные LAN-устройства (DHCP/ARP) и исключения |
| `hooks_list` | — | Состояние хуков и список файлов в `hooks.d/` |
| `watchdog_status` | — | Статус, интервал, cron и последнее состояние Watchdog |
| `nft_dump` | — | Вывод `nft list table inet zapret2_wrt` |
| `logs` | `lines` (1–500) | Последние строки `logread` (`zapret2-wrt`/`nfqws2`) |
| `custom_profile_get` | `from_preset` | Получить `custom.profile` (или шаблон из пресета) |
| `test_status` | — | Статус и прогресс задачи тестера стратегий |
| `test_report` | — | Последний текстовый отчёт тестера стратегий |
| `update_check` | `url` (опц.) | Проверка обновлений пакета и пресетов |

#### Методы записи (20)

| Метод | Параметры | Назначение |
| --- | --- | --- |
| `service_action` | `action` (`start`/`stop`/`restart`/`reload`) | Управление службой |
| `validate` | — | Проверка текущего конфига (`--dry-run` + `--interpreter`) |
| `apply` | `reason` | Проверить и применить конфигурацию. При сбое запуска проверить результат отката |
| `rollback` | — | Возврат к предыдущему подтверждённому снимку, при его отсутствии к последнему |
| `set_toggle` | `key`, `value` | Запись настройки UCI (deferred apply) |
| `list_update` | `name`, `action` (`add`/`remove`/`replace`), `entries` | Для `replace` обязательна `revision` из пользовательского `list_show`, с `apply=1` выполняется применение |
| `upload` | `upload`, `offset`, `data_b64` | Загрузка части файла во временное хранилище |
| `strategy_apply` | Изменённые параметры стратегии, `content` для Expert | Проверка и применение стратегии под общей блокировкой |
| `network_apply` | Параметры секции `network`, кроме исключений | Проверка и применение сетевых настроек |
| `device_action` | `action` (`exclude`/`include`), `target` (IP/CIDR/MAC) | Живое обновление исключений LAN в `nftables` |
| `import_bat` | `content`, `mode`, `id`, `name` | Конвертация и сохранение Flowseal `.bat` |
| `hook_test` | `reason` | Отправка тестового события `test` |
| `watchdog_set` | `enabled` (0/1), `interval` (1–60) | Включение/выключение и интервал cron Watchdog |
| `fix_fw4_offload` | — | Автоматическое устранение конфликта `fw4_offload_conflict` |
| `custom_profile_set` | `content`, `validate_only` (0/1) | Проверка/сохранение `custom.profile` |
| `fake_upload` | `name`, `data_b64` | Загрузка пользовательского `.bin`-фейка (≤ 16 KiB) |
| `debug_temp` | `enabled` (0/1), `minutes` | Временное включение debug-лога (по умолчанию 5 мин) |
| `test_start` | `mode`, `targets`, `timeout` | Запуск тестера стратегий |
| `test_stop` | — | Остановка тестера (с возвратом исходной стратегии) |
| `update_presets` | `url` (опц.) | Загрузка и атомарная установка пресетов (SHA-256) |

#### Администрирование резервных копий (2)

Только администраторам назначайте право записи `luci-app-zapret2-wrt-backup`. Метод `backup_export` возвращает конфиденциальный архив в поле `data_b64`. Метод `backup_restore` принимает этот архив и заменяет `/etc/config/zapret2` и `/etc/zapret2-wrt`, включая хуки и удаление файлов вне архива. Каталоги снимков `last-good` и `previous` исключены. Ограничения составляют 256 КиБ для gzip и 8 МиБ для tar.

#### Передача длинных запросов

Максимальный размер сериализованного запроса составляет 32 КиБ. Для больших входных данных `list_update`, `strategy_apply`, `custom_profile_set`, `import_bat` и `backup_restore` используйте `upload`. Закодируйте файл целиком в Base64 без пробелов и переносов. Отправляйте фрагменты по 16 384 символа в `data_b64`. В первом запросе задайте `upload=""`, `offset=0`. Для следующих запросов используйте `upload` и `offset` из ответа. Проверьте `ok` и смещение после каждой части.

В завершающем вызове целевого метода вместо содержимого укажите полученный `upload`, число байтов исходного файла в `size` и десятичную строку Adler-32 от всей строки Base64 в `checksum`. Загрузка без завершения не изменяет целевой файл. Временная копия теряет силу после пяти минут бездействия.

### 3. Push API (`hooks.d/` и `ubus send zapret2.event`)

При каждом значимом событии `zapret2-wrt`:

1. Обновляет `/var/run/zapret2/status.json`.
2. Публикует JSON-событие в шину `ubus` (`ubus send zapret2.event '<json>'`, если `hooks.ubus_events='1'`).
3. Асинхронно запускает все **исполняемые** скрипты `/etc/zapret2-wrt/hooks.d/*.sh` (в лексикографическом порядке, с таймаутом `Z2_HOOK_TIMEOUT`, по умолчанию **15 секунд**), передавая полный JSON-пакет в `stdin`.

#### Все 10 событий

`started`, `stopped`, `reloaded`, `strategy_changed`, `rollback`, `crashed`, `recovered`, `health_degraded`, `test_finished`, `test`.

#### Переменные окружения (7)

| Переменная | Содержимое |
| --- | --- |
| `Z2_EVENT` | Тип события (например, `strategy_changed`) |
| `Z2_HEALTH` | Текущее состояние (`ok`, `degraded`, `down`, `stopped`) |
| `Z2_STRATEGY` | Текущая стратегия / ID пресета |
| `Z2_PREV_STRATEGY` | Предыдущая стратегия (для `strategy_changed` и т. п.) |
| `Z2_REASON` | Причина события (например, `luci`, `manual_test`) |
| `Z2_TIMESTAMP` | Unix-timestamp события |
| `Z2_ISSUES` | CSV-список активных проблем (например, `fw4_offload_conflict`) |

### 4. Примеры хуков (copy-paste)

Скрипты нужно положить в `/etc/zapret2-wrt/hooks.d/` и сделать исполняемыми (`chmod +x`).

Храните секреты отдельно от экспортируемых файлов. В примерах используются файлы с одной строкой в `/etc/zapret2-secrets/`. Создайте этот каталог с правами `0700` и файлы с правами `0600`, владельцем должен быть root. Сохраните их отдельно от архива.

#### Telegram-уведомления / `devwatch`

```sh
#!/bin/sh
# /etc/zapret2-wrt/hooks.d/10-telegram.sh
BOT_TOKEN="$(cat /etc/zapret2-secrets/bot-token)" || exit 1
CHAT_ID="$(cat /etc/zapret2-secrets/chat-id)" || exit 1

MSG="[zapret2-wrt] event=${Z2_EVENT} health=${Z2_HEALTH} strategy=${Z2_STRATEGY}"
[ -n "$Z2_PREV_STRATEGY" ] && MSG="${MSG} (prev=${Z2_PREV_STRATEGY})"
[ -n "$Z2_REASON" ] && MSG="${MSG} reason=${Z2_REASON}"
[ -n "$Z2_ISSUES" ] && MSG="${MSG} issues=${Z2_ISSUES}"

# Подходит и для devwatch / любого HTTP API бота
if command -v curl >/dev/null 2>&1; then
    curl -fsS --max-time 8 -X POST \
        "https://api.telegram.org/bot${BOT_TOKEN}/sendMessage" \
        -d "chat_id=${CHAT_ID}" \
        --data-urlencode "text=${MSG}" >/dev/null 2>&1
elif command -v uclient-fetch >/dev/null 2>&1; then
    ENC="$(printf '%s' "$MSG" | sed 's/ /%20/g')"
    uclient-fetch -q --timeout=8 -O /dev/null \
        "https://api.telegram.org/bot${BOT_TOKEN}/sendMessage?chat_id=${CHAT_ID}&text=${ENC}" >/dev/null 2>&1
fi
```

#### Home Assistant webhook

```sh
#!/bin/sh
# /etc/zapret2-wrt/hooks.d/20-homeassistant.sh
WEBHOOK_URL="$(cat /etc/zapret2-secrets/webhook-url)" || exit 1
PAYLOAD="$(cat)"

if command -v curl >/dev/null 2>&1; then
    curl -fsS --max-time 8 -X POST \
        -H "Content-Type: application/json" \
        -d "$PAYLOAD" \
        "$WEBHOOK_URL" >/dev/null 2>&1
fi
```

#### Системный журнал (`logger`)

```sh
#!/bin/sh
# /etc/zapret2-wrt/hooks.d/05-logger.sh
logger -t zapret2-hook \
    "event=${Z2_EVENT} health=${Z2_HEALTH} strategy=${Z2_STRATEGY} prev=${Z2_PREV_STRATEGY} reason=${Z2_REASON} issues=${Z2_ISSUES}"
```

Права и проверка:

```sh
chmod +x /etc/zapret2-wrt/hooks.d/*.sh
zapret2-ctl hooks list
zapret2-ctl hook-test --json "smoke_test"
```

### 5. Подписка на события `ubus`

```sh
ubus listen zapret2.event
```

### 6. Опциональный cron Watchdog

По умолчанию Watchdog **выключен** (`hooks.watchdog='0'`). При включении он добавляет строку с маркером `# zapret2-wrt-watchdog` в `/etc/crontabs/root`, пропускает первые 90 секунд после загрузки роутера, перезапускает упавший `nfqws2` / отсутствующую таблицу `nftables` и отправляет события `crashed`, `recovered`, `health_degraded`.

```sh
zapret2-ctl watchdog enable 5     # каждые 5 минут (допустимо 1–60)
zapret2-ctl watchdog status
zapret2-ctl watchdog run          # ручной однократный запуск
zapret2-ctl watchdog disable
```

---

## English

`zapret2-wrt` exposes open Pull and Push integration interfaces without a dedicated monitoring daemon. Requests and hooks use memory while running.

### 1. Pull API (`schema: 1`)

Three equivalent ways to retrieve the current status snapshot:

```sh
ubus call zapret2 status
zapret2-ctl status --json
cat /var/run/zapret2/status.json
```

Example JSON payload (`schema: 1`, emitted by `lib/status.sh`):

```json
{
  "schema": 1,
  "timestamp": 1760000000,
  "health": "ok",
  "issues": [],
  "service": {
    "enabled": true,
    "running": true,
    "pid": 4321,
    "uptime_sec": 3600,
    "rss_kb": 1720,
    "respawn_count": 0
  },
  "versions": {
    "package": "1.0.0",
    "nfqws2": "1.0.9",
    "presets": "builtin"
  },
  "strategy": {
    "mode": "preset",
    "name": "general_ALT13",
    "id": "general_ALT13",
    "tcp_ts_required": false,
    "toggles": {
      "game_filter": "disabled",
      "ipset_mode": "none",
      "youtube_ws": "disabled",
      "autohostlist": false
    }
  },
  "network": {
    "ports_tcp": "80,443",
    "ports_udp": "443,19294-19344,50000-50100",
    "flowoffload": "hardware",
    "fw4_offload_conflict": false,
    "excluded_devices": 0
  },
  "nfqueue": {
    "qnum": 200,
    "packets_tcp": 12450,
    "packets_udp": 3120,
    "queue_dropped": 0,
    "user_dropped": 0
  },
  "last_event": {
    "type": "started",
    "timestamp": 1759996400,
    "reason": "boot"
  }
}
```

Possible `health` values: `"ok"`, `"degraded"`, `"down"`, `"unknown"`, `"stopped"`.
Examples of `issues` include `nfqueue_missing`, `nfqueue_unavailable`, `"fw4_offload_conflict"`, `"debug_log_enabled"`, `"queue_dropped"`.

### 2. All 37 `ubus` Methods (`zapret2`)

#### Read Methods (15)

| Method | Parameters | Description |
| --- | --- | --- |
| `status` | — | Full JSON status (`schema: 1`) |
| `presets` | — | Available strategy presets |
| `fakes` | — | Available `.bin` fakes and active `discord`/`game` |
| `list_stats` | — | Line/byte counts for all lists |
| `list_show` | `name`, `scope` (`user`/`system`/`runtime`) | Read list contents (capped at 128 KiB) |
| `check_domain` | `domain` | Check which lists and profiles match a domain/URL |
| `devices` | — | Discovered LAN devices (DHCP/ARP) and exclusions |
| `hooks_list` | — | Hooks status and scripts in `hooks.d/` |
| `watchdog_status` | — | Watchdog enabled state, interval, cron flag, last state |
| `nft_dump` | — | Output of `nft list table inet zapret2_wrt` |
| `logs` | `lines` (1–500) | Recent `logread` entries (`zapret2-wrt`/`nfqws2`) |
| `custom_profile_get` | `from_preset` | Read `custom.profile` (or load a preset as template) |
| `test_status` | — | Strategy Tester job progress and results |
| `test_report` | — | Latest Strategy Tester plain-text report |
| `update_check` | `url` (opt.) | Check package and presets updates |

#### Write Methods (20)

| Method | Parameters | Description |
| --- | --- | --- |
| `service_action` | `action` (`start`/`stop`/`restart`/`reload`) | Control service lifecycle |
| `validate` | — | Validate current config (`--dry-run` + `--interpreter`) |
| `apply` | `reason` | Validate and apply. Check `rolled_back` if the new service fails to start |
| `rollback` | — | Restore the previous verified snapshot, or the latest one if there is only one |
| `set_toggle` | `key`, `value` | Commit a UCI option (deferred apply) |
| `list_update` | `name`, `action` (`add`/`remove`/`replace`), `entries` | Replacing a list requires the `revision` from `list_show` with user scope. Set `apply=1` to apply the change |
| `upload` | `upload`, `offset`, `data_b64` | Append one chunk to a temporary file |
| `strategy_apply` | Changed strategy parameters, Expert `content` | Validate and apply strategy settings together |
| `network_apply` | Network section settings | Validate and apply network settings |
| `device_action` | `action` (`exclude`/`include`), `target` (IP/CIDR/MAC) | Live LAN exclusion update in `nftables` |
| `import_bat` | `content`, `mode`, `id`, `name` | Convert and save a Flowseal `.bat` strategy |
| `hook_test` | `reason` | Emit synthetic `test` event |
| `watchdog_set` | `enabled` (0/1), `interval` (1–60) | Enable/disable cron Watchdog and interval |
| `fix_fw4_offload` | — | Automatically resolve `fw4_offload_conflict` |
| `custom_profile_set` | `content`, `validate_only` (0/1) | Validate/save `custom.profile` |
| `fake_upload` | `name`, `data_b64` | Upload a custom `.bin` fake (≤ 16 KiB) |
| `debug_temp` | `enabled` (0/1), `minutes` | Enable temporary debug logging (default 5 min) |
| `test_start` | `mode`, `targets`, `timeout` | Start a Strategy Tester run |
| `test_stop` | — | Stop Strategy Tester (restoring previous strategy) |
| `update_presets` | `url` (opt.) | Download and atomically install presets (SHA-256) |

#### Backup administration (2)

Grant write access to `luci-app-zapret2-wrt-backup` only to trusted administrators. `backup_export` returns the confidential archive as `data_b64`. `backup_restore` replaces `/etc/config/zapret2` and the contents of `/etc/zapret2-wrt`, including executable hooks. It removes files absent from the archive and preserves the internal `last-good` and `previous` snapshots. Limits are 256 KiB compressed and 8 MiB uncompressed.

#### Large requests

Each JSON request must fit in 32 KiB. For larger inputs to `list_update`, `strategy_apply`, `custom_profile_set`, `import_bat` or `backup_restore`, encode the complete file as Base64 without line breaks. Send up to 16,384 characters per `upload` request in `data_b64`. Start with `upload=""`, `offset=0`. Verify `ok` and the acknowledged offset, then use the returned `upload` and `offset` for the next chunk. In the final method call send `upload`, the original byte count as `size`, and the decimal Adler-32 of the entire Base64 string as `checksum`. Unfinished uploads expire after five minutes of inactivity and leave the destination unchanged.

### 3. Push API (`hooks.d/` & `ubus send zapret2.event`)

On every lifecycle event, `zapret2-wrt`:

1. Refreshes `/var/run/zapret2/status.json`.
2. Emits `ubus send zapret2.event '<json>'` (when `hooks.ubus_events='1'`).
3. Asynchronously runs all **executable** `/etc/zapret2-wrt/hooks.d/*.sh` scripts (in `LC_ALL=C` order, guarded by `Z2_HOOK_TIMEOUT`, default **15 s**), passing the full JSON payload on `stdin`.

#### All 10 Events

`started`, `stopped`, `reloaded`, `strategy_changed`, `rollback`, `crashed`, `recovered`, `health_degraded`, `test_finished`, `test`.

#### Environment Variables (7)

| Variable | Description |
| --- | --- |
| `Z2_EVENT` | Event type (e.g., `strategy_changed`) |
| `Z2_HEALTH` | Current health (`ok`, `degraded`, `down`, `stopped`) |
| `Z2_STRATEGY` | Active strategy / preset ID |
| `Z2_PREV_STRATEGY` | Previous strategy (e.g., on `strategy_changed`) |
| `Z2_REASON` | Event reason (e.g., `luci`, `manual_test`) |
| `Z2_TIMESTAMP` | Unix timestamp |
| `Z2_ISSUES` | Comma-separated active issues (e.g., `fw4_offload_conflict`) |

### 4. Copy-Paste Hook Examples

Place scripts inside `/etc/zapret2-wrt/hooks.d/` and run `chmod +x`. Keep credentials outside the backup. Create `/etc/zapret2-secrets/` as root with mode `0700` and store each value in its own root-owned file with mode `0600`. Back these files up separately.

#### Telegram Bot / `devwatch`

```sh
#!/bin/sh
# /etc/zapret2-wrt/hooks.d/10-telegram.sh
BOT_TOKEN="$(cat /etc/zapret2-secrets/bot-token)" || exit 1
CHAT_ID="$(cat /etc/zapret2-secrets/chat-id)" || exit 1

MSG="[zapret2-wrt] event=${Z2_EVENT} health=${Z2_HEALTH} strategy=${Z2_STRATEGY}"
[ -n "$Z2_PREV_STRATEGY" ] && MSG="${MSG} (prev=${Z2_PREV_STRATEGY})"
[ -n "$Z2_REASON" ] && MSG="${MSG} reason=${Z2_REASON}"
[ -n "$Z2_ISSUES" ] && MSG="${MSG} issues=${Z2_ISSUES}"

if command -v curl >/dev/null 2>&1; then
    curl -fsS --max-time 8 -X POST \
        "https://api.telegram.org/bot${BOT_TOKEN}/sendMessage" \
        -d "chat_id=${CHAT_ID}" \
        --data-urlencode "text=${MSG}" >/dev/null 2>&1
elif command -v uclient-fetch >/dev/null 2>&1; then
    ENC="$(printf '%s' "$MSG" | sed 's/ /%20/g')"
    uclient-fetch -q --timeout=8 -O /dev/null \
        "https://api.telegram.org/bot${BOT_TOKEN}/sendMessage?chat_id=${CHAT_ID}&text=${ENC}" >/dev/null 2>&1
fi
```

#### Home Assistant Webhook

```sh
#!/bin/sh
# /etc/zapret2-wrt/hooks.d/20-homeassistant.sh
WEBHOOK_URL="$(cat /etc/zapret2-secrets/webhook-url)" || exit 1
PAYLOAD="$(cat)"

if command -v curl >/dev/null 2>&1; then
    curl -fsS --max-time 8 -X POST \
        -H "Content-Type: application/json" \
        -d "$PAYLOAD" \
        "$WEBHOOK_URL" >/dev/null 2>&1
fi
```

#### System Log (`logger`)

```sh
#!/bin/sh
# /etc/zapret2-wrt/hooks.d/05-logger.sh
logger -t zapret2-hook \
    "event=${Z2_EVENT} health=${Z2_HEALTH} strategy=${Z2_STRATEGY} prev=${Z2_PREV_STRATEGY} reason=${Z2_REASON} issues=${Z2_ISSUES}"
```

Enable and test:

```sh
chmod +x /etc/zapret2-wrt/hooks.d/*.sh
zapret2-ctl hooks list
zapret2-ctl hook-test --json "smoke_test"
```

### 5. Subscribing to `ubus` Events

```sh
ubus listen zapret2.event
```

### 6. Optional Cron Watchdog

Watchdog is **disabled by default** (`hooks.watchdog='0'`). When enabled, it manages a `# zapret2-wrt-watchdog` entry in `/etc/crontabs/root`, waits 90 seconds after boot before checking, restarts `nfqws2` if it stops or the `nftables` table disappears, and emits `crashed`, `recovered`, and `health_degraded` events.

```sh
zapret2-ctl watchdog enable 5     # every 5 minutes (valid range: 1–60)
zapret2-ctl watchdog status
zapret2-ctl watchdog run          # single manual check
zapret2-ctl watchdog disable
```
