---
title: "API, ubus, хуки hooks.d и Watchdog в zapret2-wrt"
description: "Открытый Pull/Push API zapret2-wrt: JSON-статус schema 1, все 34 метода ubus, 10 событий и 7 переменных hooks.d/, примеры для Telegram, Home Assistant, logger и cron Watchdog."
---

# Интеграция, API, хуки и Watchdog / Integration, API, Hooks & Watchdog

[Русский](#ru) · [English](#english) · [Главная](index.md) · [README EN](https://github.com/DaDoro/zapret2-wrt/blob/main/README.en.md)

`zapret2-wrt` предоставляет открытые Pull- и Push-интерфейсы с нулевым расходом RAM в простое (нет отдельного демона мониторинга).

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

Возможные значения `health`: `"ok"`, `"degraded"`, `"down"`, `"stopped"`.  
Возможные значения `issues`: `"fw4_offload_conflict"`, `"debug_log_enabled"`, `"queue_dropped"`.

### 2. Все 34 метода `ubus` (`zapret2`)

#### Методы чтения (16)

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
| `backup_export` | — | Экспорт конфигурации/пользовательских файлов (`.tar.gz` base64) |
| `test_status` | — | Статус и прогресс задачи тестера стратегий |
| `test_report` | — | Последний текстовый отчёт тестера стратегий |
| `update_check` | `url` (опц.) | Проверка обновлений пакета и пресетов |

#### Методы записи (18)

| Метод | Параметры | Назначение |
| --- | --- | --- |
| `service_action` | `action` (`start`/`stop`/`restart`/`reload`) | Управление службой |
| `validate` | — | Проверка текущего конфига (`--dry-run` + `--interpreter`) |
| `apply` | `reason` | Атомарное применение со снимком `last-good/` и авто-откатом |
| `rollback` | — | Откат к последнему рабочему снимку |
| `set_toggle` | `key`, `value` | Запись настройки UCI (deferred apply) |
| `list_update` | `name`, `action` (`add`/`remove`/`replace`), `entries` | Обновление пользовательских списков |
| `device_action` | `action` (`exclude`/`include`), `target` (IP/CIDR/MAC) | Живое обновление исключений LAN в `nftables` |
| `import_bat` | `content`, `mode`, `id`, `name` | Конвертация и сохранение Flowseal `.bat` |
| `hook_test` | `reason` | Отправка тестового события `test` |
| `watchdog_set` | `enabled` (0/1), `interval` (1–60) | Включение/выключение и интервал cron Watchdog |
| `fix_fw4_offload` | — | Автоматическое устранение конфликта `fw4_offload_conflict` |
| `custom_profile_set` | `content`, `validate_only` (0/1) | Проверка/сохранение `custom.profile` |
| `fake_upload` | `name`, `data_b64` | Загрузка пользовательского `.bin`-фейка (≤ 16 KiB) |
| `debug_temp` | `enabled` (0/1), `minutes` | Временное включение debug-лога (по умолчанию 5 мин) |
| `backup_restore` | `data_b64` | Восстановление резервной копии `.tar.gz` |
| `test_start` | `mode`, `targets`, `timeout` | Запуск тестера стратегий |
| `test_stop` | — | Остановка тестера (с возвратом исходной стратегии) |
| `update_presets` | `url` (опц.) | Загрузка и атомарная установка пресетов (SHA-256) |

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

#### Telegram-уведомления / `devwatch`

```sh
#!/bin/sh
# /etc/zapret2-wrt/hooks.d/10-telegram.sh
BOT_TOKEN="YOUR_BOT_TOKEN"
CHAT_ID="YOUR_CHAT_ID"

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
WEBHOOK_URL="http://homeassistant.local:8123/api/webhook/zapret2_event"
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

`zapret2-wrt` exposes open Pull and Push integration interfaces with zero idle RAM overhead (no extra monitoring daemon).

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

Possible `health` values: `"ok"`, `"degraded"`, `"down"`, `"stopped"`.  
Possible `issues` entries: `"fw4_offload_conflict"`, `"debug_log_enabled"`, `"queue_dropped"`.

### 2. All 34 `ubus` Methods (`zapret2`)

#### Read Methods (16)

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
| `backup_export` | — | Export config & user files (base64 `.tar.gz`) |
| `test_status` | — | Strategy Tester job progress and results |
| `test_report` | — | Latest Strategy Tester plain-text report |
| `update_check` | `url` (opt.) | Check package and presets updates |

#### Write Methods (18)

| Method | Parameters | Description |
| --- | --- | --- |
| `service_action` | `action` (`start`/`stop`/`restart`/`reload`) | Control service lifecycle |
| `validate` | — | Validate current config (`--dry-run` + `--interpreter`) |
| `apply` | `reason` | Atomic apply with `last-good/` snapshot and auto-rollback |
| `rollback` | — | Roll back to `last-good/` snapshot |
| `set_toggle` | `key`, `value` | Commit a UCI option (deferred apply) |
| `list_update` | `name`, `action` (`add`/`remove`/`replace`), `entries` | Update user lists |
| `device_action` | `action` (`exclude`/`include`), `target` (IP/CIDR/MAC) | Live LAN exclusion update in `nftables` |
| `import_bat` | `content`, `mode`, `id`, `name` | Convert and save a Flowseal `.bat` strategy |
| `hook_test` | `reason` | Emit synthetic `test` event |
| `watchdog_set` | `enabled` (0/1), `interval` (1–60) | Enable/disable cron Watchdog and interval |
| `fix_fw4_offload` | — | Automatically resolve `fw4_offload_conflict` |
| `custom_profile_set` | `content`, `validate_only` (0/1) | Validate/save `custom.profile` |
| `fake_upload` | `name`, `data_b64` | Upload a custom `.bin` fake (≤ 16 KiB) |
| `debug_temp` | `enabled` (0/1), `minutes` | Enable temporary debug logging (default 5 min) |
| `backup_restore` | `data_b64` | Restore a `.tar.gz` backup |
| `test_start` | `mode`, `targets`, `timeout` | Start a Strategy Tester run |
| `test_stop` | — | Stop Strategy Tester (restoring previous strategy) |
| `update_presets` | `url` (opt.) | Download and atomically install presets (SHA-256) |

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

Place scripts inside `/etc/zapret2-wrt/hooks.d/` and run `chmod +x`.

#### Telegram Bot / `devwatch`

```sh
#!/bin/sh
# /etc/zapret2-wrt/hooks.d/10-telegram.sh
BOT_TOKEN="YOUR_BOT_TOKEN"
CHAT_ID="YOUR_CHAT_ID"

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
WEBHOOK_URL="http://homeassistant.local:8123/api/webhook/zapret2_event"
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
