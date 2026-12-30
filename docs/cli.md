---
title: "Справочник CLI (zapret2-ctl) и конфигурации UCI"
description: "Полная таблица команд zapret2-ctl, секции и значения по умолчанию /etc/config/zapret2, структура каталогов на роутере OpenWrt и сохранение настроек при sysupgrade."
---

# Справочник CLI (`zapret2-ctl`) и UCI

`zapret2-ctl` — единый POSIX `sh` контроллер жизненного цикла `zapret2-wrt` на OpenWrt. Не требует `python`, `jq` или `bash`.

## Команды `zapret2-ctl`

| Команда | Описание |
| --- | --- |
| `zapret2-ctl render` | Подготовить runtime-списки и сгенерировать `args.conf` и `ports.env` |
| `zapret2-ctl validate [args] [ports]` | Проверить конфиг через `nfqws2 --dry-run` и `--interpreter` |
| `zapret2-ctl apply [--reason <text>]` | Проверить и применить конфигурацию. При сбое запуска попытаться восстановить подтверждённый снимок |
| `zapret2-ctl rollback` | Восстановить предыдущий проверенный снимок и проверить службу после запуска |
| `zapret2-ctl start\|stop\|restart\|reload` | Управление службой через init-скрипт |
| `zapret2-ctl nft-start\|nft-stop\|nft-reload` | Управление таблицей `inet zapret2_wrt` в `nftables` |
| `zapret2-ctl status [--json]` | Текущий статус (текст или JSON `schema: 1`) |
| `zapret2-ctl list <clean\|add\|remove\|show\|stats>` | Управление пользовательскими и системными списками |
| `zapret2-ctl check-domain <host_or_url> [--json]` | Проверить, какие списки и профили срабатывают для домена или URL |
| `zapret2-ctl fakes <list\|set>` | Показать `.bin`-фейки или выбрать активный fake для `discord`/`game` |
| `zapret2-ctl presets [--json]` | Список доступных пресетов |
| `zapret2-ctl set-toggle <key> <value>` | Проверить и записать параметр UCI (с отложенным применением) |
| `zapret2-ctl import-bat <file\|->` | Конвертировать (и при необходимости сохранить) `.bat`-стратегию Flowseal |
| `zapret2-ctl devices <list\|exclude\|include>` | Показать устройства LAN и управлять исключениями IP/CIDR/MAC |
| `zapret2-ctl hooks [list]` | Список скриптов в `/etc/zapret2-wrt/hooks.d/` и состояние хуков |
| `zapret2-ctl hook-test [--json] [reason]` | Отправить тестовое событие `test` в хуки и `ubus` |
| `zapret2-ctl watchdog [run\|sync\|enable\|disable\|status]` | Управление опциональным cron Watchdog и разовая проверка |
| `zapret2-ctl test <start\|status\|stop\|report\|apply>` | Управление тестером стратегий и применение победителя |
| `zapret2-ctl update <check\|presets\|sync-cron>` | Проверка обновлений, установка пресетов с проверкой SHA-256 и cron |
| `zapret2-ctl version` | Показать версии `zapret2-wrt`, `nfqws2` и пресетов |

### Типовые сценарии

```sh
# Проверка статуса и здоровья службы
zapret2-ctl status
zapret2-ctl status --json

# Подбор стратегии для YouTube и применение победителя
zapret2-ctl test start --mode youtube
zapret2-ctl test status
zapret2-ctl test apply <id_победителя>

# Исключение игрового ПК или ТВ без перезапуска nfqws2
zapret2-ctl devices list
zapret2-ctl devices exclude 192.168.1.50
zapret2-ctl devices exclude AA:BB:CC:DD:EE:FF

# Очистка пользовательского списка от URL, путей и дубликатов
zapret2-ctl list clean /etc/zapret2-wrt/lists/list-general-user.txt
zapret2-ctl apply --reason lists_cleanup

# Ручной откат на предыдущий проверенный снимок
zapret2-ctl rollback
```

## Применение и восстановление

Команда `validate` работает во временном каталоге. При применении контроллер проверяет аргументы и Lua, затем перезапускает службу и проверяет процесс, регистрацию очереди и правила nft. Для ручного отката используется `previous/`, а при единственном подтверждённом снимке — `last-good/`. Снимок включает UCI, пользовательские файлы и скачанные пресеты. Файлы, добавленные позже, при возврате снимка удаляются. Сохраните отдельный архив перед изменениями и ограничьте к нему доступ, поскольку в нём могут быть секреты из хуков.

| Код `apply` или `rollback` | Результат |
| --- | --- |
| 0 | Операция успешна |
| 1 | Изменение отклонено до запуска |
| 2 | Запуск не удался, возврат подтверждён |
| 3 | Возврат не подтверждён. Проверьте `zapret2-ctl status` и `logread` |

Сравнение стратегий временно отключает обработку трафика для всех устройств. Команда `zapret2-ctl test start --mode current` проверяет запущенную стратегию без перезапуска. Изменения исключений устройств при работающей службе действуют для новых соединений. У уже открытых соединений могут сохраниться прежние метки.

Для автоматических обновлений cron вызывает `zapret2-ctl update due` раз в час. С момента последней успешной проверки в текущей загрузке должно пройти не меньше `auto_update_interval` часов. Версия и содержимое скачанного набора сверяются перед установкой. Lua поставляется с ядром. Если требуемые скрипты отличаются, сначала обновите пакет ядра.

## Поддерживаемые BAT-файлы

Оба конвертера разбирают аргументы запуска `winws2.exe`. Они поддерживают продолжения строк через `^`, блоки `--template`, `--name` и разделители `--new`. Нужен хотя бы один профиль. Из каталога `%LISTS%` поддерживаются пары системных и пользовательских файлов `list-general`, `list-google`, `list-exclude`, `ipset-exclude` и файл `ipset-all.txt`. Незнакомые списки и неподставленные переменные приводят к ошибке. Проверка нового импорта выполняется до замены локального пресета или `custom.profile`.

## Схема `/etc/config/zapret2`

Основные секции и значения по умолчанию из пакета `zapret2-wrt`:

```text
config main 'main'
	option enabled '1'
	option mode 'preset'                     # preset | expert
	option preset 'general_ALT13'
	option autohostlist '0'
	option debug_log '0'

config flowseal 'flowseal'
	option game_filter 'disabled'
	option game_ports_tcp '1024-65535'
	option game_ports_udp '1024-65535'
	option ipset_mode 'none'
	option youtube_ws 'disabled'
	option active_fake_discord 'ACTIVE_DISCORD_UDP'
	option active_fake_game 'ACTIVE_GAME_UDP'

config network 'network'
	option flowoffload 'hardware'            # hardware | software | none
	option extra_ports_tcp ''
	option extra_ports_udp ''
	option pkt_out_tcp '20'
	option pkt_in_tcp '10'
	option pkt_out_udp '5'
	option pkt_in_udp '3'
	option disable_ipv6 '0'
	option filter_ttl_expired_icmp '1'
	list lan_ifaces 'lan'
	list wan_ifaces ''

config devices 'devices'
	list excluded_ips ''
	list excluded_macs ''

config hooks 'hooks'
	option enabled '1'
	option ubus_events '1'
	option watchdog '0'
	option watchdog_interval '5'

config updates 'updates'
	option presets_repo 'DaDoro/zapret2-wrt'
	option auto_update_lists '0'
	option auto_update_interval '24'
```

## Расположение файлов на роутере

```text
/usr/bin/nfqws2               # Статический бинарник bol-van/zapret2
/usr/bin/zapret2-ctl          # Единый CLI-контроллер жизненного цикла
/usr/share/zapret2-wrt/       # Неизменяемые ресурсы пакета:
  lua/                        #   Lua-библиотеки + blobs-loader.lua
  fakes/                      #   Встроенные fake-пейлоады (.bin)
  presets/                    #   Сконвертированные пресеты Flowseal 2.0+
  lists/                      #   Системные списки
  lib/                        #   POSIX sh-модули контроллера
  targets.txt                 #   Цели HTTP/TLS по умолчанию для тестера стратегий
/etc/config/zapret2           # UCI-конфигурация (сохраняется при upgrade и sysupgrade)
/etc/zapret2-wrt/             # Пользовательские данные (в /etc/sysupgrade.conf):
  lists/                      #   list-general-user.txt, list-google-user.txt, list-exclude-user.txt,
                              #   ipset-all-user.txt, ipset-exclude-user.txt, autohostlist.txt
  fakes/                      #   Пользовательские .bin-фейки (загрузка через UI ≤ 16 KiB)
  lua/                        #   Пользовательские Lua-скрипты
  presets/                    #   Скачанные пресеты, списки и фейки
  imports/                    #   Локальные .preset с приоритетом по имени
  custom.profile              #   Профиль режима эксперта
  hooks.d/                    #   Исполняемые скрипты уведомлений (*.sh)
  last-good/                  #   Последний подтверждённый снимок
  previous/                   #   Предыдущий подтверждённый снимок
/var/run/zapret2/             # Runtime-каталог (tmpfs в RAM):
  args.conf                   #   Отрендеренные аргументы nfqws2
  ports.env                   #   Активные порты и метаданные стратегии
  status.json                 #   Снимок статуса (schema: 1)
  jobs/                       #   Состояние и отчёты задач тестера стратегий
```

## Сохранение при `sysupgrade`

При установке скрипт `90-zapret2-wrt` автоматически добавляет в `/etc/sysupgrade.conf` две записи:

- `/etc/config/zapret2`
- `/etc/zapret2-wrt/`

Благодаря этому пользовательские списки, фейки, Lua-скрипты, обновлённые пресеты, `custom.profile`, хуки `hooks.d/` и снимок `last-good/` сохраняются и при обновлении пакета (`apk`/`opkg`), и при перепрошивке OpenWrt (`sysupgrade`).

!!! tip "Автоматизация через `ubus`"
    Все операции `zapret2-ctl` доступны также через `ubus`-объект `zapret2` (37 методов) и события `zapret2.event`. Подробнее — в разделе [API и хуки](INTEGRATION.md).
