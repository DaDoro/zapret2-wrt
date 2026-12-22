# Changelog

Все заметные изменения в проекте `zapret2-wrt` документируются в этом файле.
Формат основан на [Keep a Changelog](https://keepachangelog.com/ru/1.1.0/), нумерация версий следует [Semantic Versioning](https://semver.org/lang/ru/).

## [1.0.9-r2] - 2026-12-22

### Исправлено

- **Тестер стратегий (YouTube / GGC):** добавлено динамическое определение реального локального кэш-сервера GGC (`rr*---sn-*.googlevideo.com`) через `https://redirector.googlevideo.com/report_mapping?di=no` с кодированием кластера, DNS-проверкой `rr1..rr4` и fallback на публичные Google edge GGC-ноды (без дублирования, если `rr*---sn-*.googlevideo.com` уже задан в `targets.txt`, и без добавления в `custom`-режиме); в режим `youtube` добавлен пресет `general_ALT9`; при равенстве баллов на YouTube-целях приоритет отдаётся пресетам с отдельным профилем `[profile:Googlevideo]` (на non-YouTube `custom`-целях приоритет остаётся по `avg_ms`).
- **Autohostlist (`Permission denied` на JFFS2 / OpenWrt):** в `args.conf` добавлена явная передача `--uid=1:1` (`daemon:daemon`, если не переопределено `--uid=`/`--user=` в `custom.profile`), чтобы `nfqws2` не сбрасывал права на `UID=2147483647` (усекаемый 16-битным JFFS2 до `65535`); сохранение владельца `1:1` и прав `0644` на `/etc/zapret2-wrt/lists/autohostlist.txt` обеспечивается в `lists.sh` и LuCI RPCD; в `zapret2-ctl validate` поддержана non-root валидация, а при экспорте пресета в `custom_profile_get` флаги `--uid=`/`--user=` отфильтровываются.

## [1.0.0] - 2026-12-20

Первый публичный релиз пакета `zapret2-wrt` (`1.0.0-r1`) и веб-интерфейса `luci-app-zapret2-wrt` для OpenWrt 23.05 / 24.10 (`.ipk` / `opkg`) и OpenWrt 25.12+ (`.apk` / `apk`) с `fw4` (`nftables`).

### Добавлено

- **Движок и пресеты:** интеграция статического бинарника `bol-van/zapret2` (`nfqws2` v1.0.9 + Lua-библиотеки) и конвертера/валидатора стратегий `Flowseal/zapret-discord-youtube` v2.0+ с проверкой каждого пресета через `nfqws2 --dry-run` на этапе сборки.
- **Zero-Brick жизненный цикл:** управление через `procd` с `respawn`, обязательный `nfqws2 --dry-run` и `--interpreter` перед применением, атомарный `zapret2-ctl apply` со снимком `last-good/`, автоматический `rollback` при сбое, детекция конфликта `fw4_offload_conflict` и исправление в 1 клик.
- **Веб-интерфейс LuCI (RU + EN):** 5 вкладок (`Overview`, `Strategies`, `Strategy Tester`, `Lists & Devices`, `Settings & Diagnostics`), липкая панель отложенного применения (deferred apply), загрузка пользовательских `.bin`-фейков (≤ 16 KiB), импорт Flowseal `.bat`, режим эксперта `custom.profile`, автоочистка URL/дубликатов в списках (защита > 128 KiB в UI) и живые исключения устройств LAN (IP/CIDR/MAC) в `nftables`.
- **Встроенный тестер стратегий:** режимы `current`, `quick`, `all`, `youtube` и `custom` (до 30 URL) с Step-0 baseline, автоматическим возвратом исходной стратегии, живым прогрессом, применением победителя в 1 клик и экспортом `.txt`-отчёта.
- **Обновление пресетов:** атомарный апдейтер `presets-latest` с обязательной проверкой SHA-256, лимитом размера 2 МиБ и строгой проверкой путей внутри архива.
- **Интеграция и автоматизация:** 34 метода `ubus` (16 чтения + 18 записи), CLI `zapret2-ctl`, JSON-снимок `/var/run/zapret2/status.json` (`schema: 1`), события `ubus send zapret2.event`, исполняемые хуки `/etc/zapret2-wrt/hooks.d/*.sh` (10 типов событий, 7 `Z2_*` переменных) и опциональный cron Watchdog (по умолчанию выключен).
- **Упаковка и CI/CD:** сборка `.apk` и `.ipk` для 11 архитектур OpenWrt (`mipsel_24kc`, `mips_24kc`, `aarch64_cortex-a53`, `aarch64_cortex-a72`, `aarch64_cortex-a76`, `aarch64_generic`, `arm_cortex-a7`, `arm_cortex-a9`, `arm_cortex-a15_neon-vfpv4`, `x86_64`, `riscv64_generic`) + `luci-app-zapret2-wrt` (`noarch` / `all`), установщик `scripts/install.sh`, регулярные пайплайны `upstream-sync.yml` и `presets-sync.yml`, публикация GitHub Pages feed.
- **Сохранение данных:** автоматическое добавление `/etc/config/zapret2` и `/etc/zapret2-wrt/` в `/etc/sysupgrade.conf` (`90-zapret2-wrt`).

### Проверенные показатели (Xiaomi Mi Router 4A Gigabit v1, `ramips/mt7621`, `mipsel_24kc`, OpenWrt 25.12.5, 1 Гбит/с IPoE)

- Размер `zapret2-wrt` (`mipsel_24kc`): **471.7 KiB** `.apk` / **470.5 KiB** `.ipk` (бюджет ≤ 700 KiB).
- Размер `luci-app-zapret2-wrt` (`noarch` / `all`): **64.0 KiB** `.apk` / **64.5 KiB** `.ipk` (бюджет ≤ 70 KiB).
- Память RSS процесса `nfqws2`: **~1.4–1.9 MiB**; RAM в простое для UI / API / хуков: **0 B**.
- Speedtest с `flowoffload=hardware`: **~900 Mbps** на канале 1 Gbps IPoE.
- Подбор стратегии YouTube на МТС: `general_ALT13` + `youtube_ws=disabled` показал **5/5** (против **3/5** с `tls_reset` на `googlevideo.com` при включённом `youtube_ws`).
