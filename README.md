![zapret2-wrt](https://raw.githubusercontent.com/DaDoro/zapret2-wrt/main/docs/assets/social-preview.png)

# zapret2-wrt

Русский | [English](https://github.com/DaDoro/zapret2-wrt/blob/main/README.en.md)

[![Release](https://img.shields.io/github/v/release/DaDoro/zapret2-wrt?label=release)](https://github.com/DaDoro/zapret2-wrt/releases)
[![Docs](https://img.shields.io/badge/docs-GitHub%20Pages-4f46e5)](https://dadoro.github.io/zapret2-wrt/)
[![OpenWrt](https://img.shields.io/badge/OpenWrt-23.05%20%7C%2024.10%20%7C%2025.12%2B-00b5e2)](https://dadoro.github.io/zapret2-wrt/install/)
[![CI](https://github.com/DaDoro/zapret2-wrt/actions/workflows/ci-test.yml/badge.svg)](https://github.com/DaDoro/zapret2-wrt/actions/workflows/ci-test.yml)
[![License](https://img.shields.io/github/license/DaDoro/zapret2-wrt)](https://github.com/DaDoro/zapret2-wrt/blob/main/LICENSE)
[![Core APK](https://img.shields.io/badge/core%20apk-472%20KiB-22c55e)](https://github.com/DaDoro/zapret2-wrt/releases)

Нативный пакет **OpenWrt** для [`bol-van/zapret2`](https://github.com/bol-van/zapret2) (`nfqws2` v1.0.9 + Lua) с конвертером и валидатором стратегий [`Flowseal/zapret-discord-youtube`](https://github.com/Flowseal/zapret-discord-youtube) v2.0+, веб-интерфейсом **LuCI** (RU/EN) и встроенным тестером стратегий для **YouTube** и **Discord**. Работает на `fw4` (`nftables`) с готовыми пакетами **APK** (OpenWrt 25.12+) и **IPK** (OpenWrt 23.05 / 24.10) для 11 архитектур.

**Целевые ОС:** OpenWrt 23.05 / 24.10 (`.ipk` / `opkg`) и OpenWrt 25.12+ (`.apk` / `apk`) с `fw4` (`nftables`).  
**Лицензия:** [MIT](https://github.com/DaDoro/zapret2-wrt/blob/main/LICENSE). **История изменений:** [CHANGELOG.md](https://github.com/DaDoro/zapret2-wrt/blob/main/CHANGELOG.md).  
**Единственная обязательная зависимость ядра:** `kmod-nft-queue` (без `python`, `jq`, `bash` и обязательного `curl`).

> **Обновляетесь с IPK 1.0.9-r2?** Используйте новый `install.sh --add-feed`. При прямом `opkg upgrade` старый скрипт удаления отключает автозапуск. [Подробности перехода](docs/releases/1.0.9-r3.md).

---

## Установка за 3 шага

1. **Подключитесь к роутеру по SSH** из терминала на компьютере *(Windows: `Win + X` → Терминал / PowerShell; macOS / Linux: Terminal; пароль — как от LuCI, при вводе он не виден)*:
   ```sh
   ssh root@192.168.1.1
   ```
2. Установите пакеты по имени из подписанного репозитория. Сверьте отпечаток ключа по независимому каналу и при необходимости укажите `--key-sha256 HASH`. Без терминала требуется `--yes`.
   ```sh
   uclient-fetch -qO /tmp/install.sh https://raw.githubusercontent.com/DaDoro/zapret2-wrt/main/scripts/install.sh && sh /tmp/install.sh --add-feed
   ```
   *(Если не хотите добавлять ключ в `/etc/apk/keys/`, запустите без `--add-feed` — тогда пакеты проверятся по `SHA256SUMS` и системное хранилище ключей останется нетронутым.)*
3. В LuCI откройте **Службы → Zapret2** и проверьте состояние очереди и службы. Режим `current` проверяет текущую стратегию без перезапуска. При сравнении стратегий обработка трафика временно отключается для всех устройств.

> **Можно ли поставить прямо через браузер в LuCI (без SSH)?**  
> Да, на **OpenWrt 23.05 / 24.10 (`opkg`)** — через *Система → ПО → Download and install package / Upload Package* (сначала `kmod-nft-queue`, потом `.ipk` ядра и LuCI).  
> На **OpenWrt 25.12+** ставьте пакеты по имени из подписанного репозитория. Установка локального APK может закрепить хеш в `/etc/apk/world`. Для перехода на обновления по имени повторите установку с `--add-feed`.
> Подробная инструкция (ручная установка, feed-репозитории, удаление ключа, 11 архитектур): [Установка](https://dadoro.github.io/zapret2-wrt/install/). Если раньше стоял `remittor/zapret-openwrt`, сначала см. [миграцию](https://dadoro.github.io/zapret2-wrt/MIGRATION/).

---

## Почему `zapret2-wrt`

- **Движок `nfqws2` + Lua и пресеты Flowseal 2.0+ из коробки** — вместо ручного переноса Windows `.bat`-скриптов стратегии (`general_ALT13` и др.) конвертируются и проходят `nfqws2 --dry-run` на этапе сборки и перед каждым применением.
- **LuCI** работает через уже запущенные `uhttpd` и `rpcd`.
- **Диагностика разгрузки.** LuCI обнаруживает конфликт с `fw4` и запрашивает подтверждение перед изменениями.
- **Восстановление** использует два проверенных снимка. Тестер отдельно проверяет возврат исходной службы.
- **Родные пакеты `.apk` и `.ipk` + открытый API** — 11 архитектур OpenWrt, подписываемый/проверяемый SHA-256 GitHub Pages feed, 37 методов `ubus`, хуки `hooks.d/`, опциональный Watchdog и сохранение всех настроек при `sysupgrade`.

---

## Возможности

- **Актуальный движок и пресеты:** `nfqws2` v1.0.9 с Lua-библиотеками и пресетами Flowseal 2.0+ (`general_ALT13` и др.), проверенными через `nfqws2 --dry-run` на этапе сборки.
- **Проверка и восстановление**
  - `procd` с автоматическим `respawn`;
  - обязательная проверка через `nfqws2 --dry-run` перед применением;
  - `apply` проверяет процесс, очередь и правила nft и сообщает, удалось ли восстановление
  - обнаружение конфликта `fw4_offload_conflict` и подтверждение перед изменениями fw4 на всём роутере.
- **Тестер стратегий.** Сравнивает число завершённых запросов HTTP с исходной стратегией и результатом без обработки трафика. Рекомендация появляется только при подтверждённом улучшении.
- **Память.** Запросы LuCI и хуки расходуют RAM во время выполнения. Перед обновлением проверьте свободную память и место для снимков на overlay.
- **Открытая автоматизация:** единый `ubus` API (37 методов: 15 для чтения, 20 для записи и 2 для администраторов), CLI `zapret2-ctl`, JSON-снимок `/var/run/zapret2/status.json` (`schema: 1`), события `ubus send zapret2.event`, хуки `/etc/zapret2-wrt/hooks.d/*.sh` и опциональный cron Watchdog.
- **Сохранение пользовательских данных:** `/etc/config/zapret2` и `/etc/zapret2-wrt/` автоматически добавляются в `/etc/sysupgrade.conf` при установке (`90-zapret2-wrt`) и переживают обновление пакета и `sysupgrade`.

---

## Поддерживаемые архитектуры

Собираются пакеты для **11 целей OpenWrt** на базе **6 статических бинарников** `nfqws2` (`linux-mipsel`, `linux-mips`, `linux-arm64`, `linux-arm`, `linux-x86_64`, `linux-riscv64`):

- `mipsel_24kc`, `mips_24kc`
- `aarch64_cortex-a53`, `aarch64_cortex-a72`, `aarch64_cortex-a76`, `aarch64_generic`
- `arm_cortex-a7`, `arm_cortex-a9`, `arm_cortex-a15_neon-vfpv4`
- `x86_64`
- `riscv64_generic`
- `luci-app-zapret2-wrt` (`noarch` для `.apk` / `all` для `.ipk`)

---

## Реальные замеры производительности

Данные предыдущей сборки на **Xiaomi Mi Router 4A Gigabit v1** (`ramips/mt7621`, `mipsel_24kc`, 16 МиБ flash / 128 МиБ RAM, OpenWrt 25.12.5, канал 1 Гбит/с IPoE):

| Метрика | Значение | Бюджет / примечание |
| --- | --- | --- |
| Размер `zapret2-wrt` (`mipsel_24kc`) | **471.7 KiB** `.apk` / **470.5 KiB** `.ipk` | Лимит размера пакета ≤ 700 KiB |
| Размер `luci-app-zapret2-wrt` (`noarch`/`all`) | **64.0 KiB** `.apk` / **64.5 KiB** `.ipk` | Лимит размера пакета ≤ 70 KiB |
| RSS процесса `nfqws2` | 1,4–1,9 МиБ в первом замере | В отдельном наблюдении спустя несколько суток на OpenWrt 25.12.5 зафиксировано 4,73–4,74 МиБ с пиком 6,13 МиБ. Расход зависит от нагрузки. |
| LuCI | Без отдельного демона | Запросы используют память веб-сервера и временных процессов |
| Speedtest (`flowoffload=hardware`) | **~900 Mbps** | На канале 1 Gbps IPoE |
| Обязательная зависимость | **`kmod-nft-queue`** | Без `python`, `jq`, `bash`, `curl` |

### Реальный кейс: подбор стратегии YouTube на МТС

Встроенный тестер стратегий (`zapret2-ctl test start --mode youtube`) автоматически выявил на провайдере МТС:

- `general_ALT13` с `youtube_ws=ws-disorder2` / `ws-disorder` / `ws-fake`: **`3/5`** (`tls_reset` на `redirector.googlevideo.com` и `manifest.googlevideo.com`);
- `general_ALT13` с `youtube_ws=disabled`: **`5/5`**.

---

## Веб-интерфейс LuCI

После установки откройте **Службы → Zapret2** (`Services → Zapret2`). Интерфейс доступен на русском и английском языках и включает 5 вкладок:

1. **Обзор (`Overview`)** — состояние службы, здоровье (`ok` / `degraded` / `down` / `unknown` / `stopped`), активная стратегия, счётчики пакетов `nfqueue` и сбросов, аптайм, RSS-память, версии, предупреждение о `fw4_offload_conflict` и быстрые действия.
2. **Стратегии (`Strategies`)** — сетка пресетов, переключатели Flowseal 2.0+ (`game_filter`, `ipset_mode`, `youtube_ws`, `autohostlist`, активные fake-пейлоады), загрузка `.bin` (≤ 16 KiB), импорт `.bat`, режим эксперта (`custom.profile` с `--dry-run`) и липкая панель отложенного применения.
3. **Тест стратегий (`Strategy Tester`)** — режимы `current`, `quick`, `all`, `youtube` и `custom` (до 30 URL), живой прогресс, применение победителя в 1 клик и экспорт отчёта `.txt`.
4. **Списки и устройства (`Lists & Devices`)** — `check-domain`, управление 6 списками (автоочистка URL/дубликатов, защита от > 128 KiB в UI) и живые исключения устройств LAN (IP/CIDR/MAC из DHCP/ARP) в `nftables`.
5. **Настройки и диагностика (`Settings & Diagnostics`)** — сеть и offload, интеграция (API / `hooks.d/` / Watchdog), диагностика (временный 5-минутный debug-лог, `logread`, `nft_dump`, `rollback`, резервное копирование `.tar.gz`) и обновления пресетов.

Подробнее — в разделе [LuCI и тестер стратегий](https://dadoro.github.io/zapret2-wrt/luci/).

---

## Справочник CLI (`zapret2-ctl`) и UCI

Основные команды: `zapret2-ctl status [--json]`, `zapret2-ctl apply [--reason <text>]`, `zapret2-ctl rollback`, `zapret2-ctl test start --mode youtube`, `zapret2-ctl devices <list|exclude|include>`, `zapret2-ctl list <clean|add|remove|show|stats>`, `zapret2-ctl check-domain <host>`, `zapret2-ctl update <check|presets|sync-cron>`.

Полная таблица команд, схема `/etc/config/zapret2` и карта каталогов — в разделе [CLI и UCI](https://dadoro.github.io/zapret2-wrt/cli/).

---

## Автоматическая синхронизация (CI/CD)

В `.github/workflows/` настроены два регулярных пайплайна GitHub Actions:

- **Upstream Sync** (`upstream-sync.yml`, ежедневно в `03:00 UTC`) — отслеживает последний релиз `bol-van/zapret2`, проверяет SHA-256 всех 6 статических бинарников, конвертирует и валидирует пресеты Flowseal через `nfqws2 --dry-run`, собирает `.apk` и `.ipk` для всех 11 архитектур + LuCI, контролирует flash-бюджеты (700 KiB / 70 KiB), публикует GitHub Release с `SHA256SUMS` и обновляет GitHub Pages feed.
- **Presets Sync** (`presets-sync.yml`, ежедневно в `04:00 UTC`) — проверяет коммит `Flowseal/zapret-discord-youtube` относительно опубликованного `presets-latest/manifest.json`, прогоняет конвертацию и `--dry-run`-валидацию и публикует свежий бандл `presets-latest`.

---

## Частые вопросы (FAQ)

- **Почему появляется `fw4_offload_conflict`?** Программная разгрузка fw4 может направить трафик в обход очереди. Исправление в LuCI отключит её на всём роутере, перезагрузит межсетевой экран и включит аппаратную разгрузку в Zapret2. Возможны прерывания соединений и изменение скорости.
- **Не грузятся видео на YouTube (`tls_reset`)?** — Попробуйте отключить `youtube_ws` (`zapret2-ctl set-toggle youtube_ws disabled && zapret2-ctl apply --reason youtube`) или запустите `zapret2-ctl test start --mode youtube`.
- **Подойдёт ли для роутера с 16 МиБ flash?** — Да: пакет `zapret2-wrt` занимает 471.7 KiB `.apk` / 470.5 KiB `.ipk`, LuCI — 64.0 KiB / 64.5 KiB. Можно установить и без веб-интерфейса (`--no-luci`).
- **Как исключить ТВ, консоль или рабочий ПК?** — В LuCI (**Списки и устройства**) или через `zapret2-ctl devices exclude <IP|CIDR|MAC>` — изменения применяются на лету без перезапуска `nfqws2`.
- **Сохраняются ли настройки при `sysupgrade`?** — Да, `90-zapret2-wrt` автоматически добавляет `/etc/config/zapret2` и `/etc/zapret2-wrt/` в `/etc/sysupgrade.conf`.

Все ответы — в разделе [FAQ](https://dadoro.github.io/zapret2-wrt/FAQ/).

---

## Документация

- [Сайт документации (GitHub Pages)](https://dadoro.github.io/zapret2-wrt/)
- [Установка (`apk` / `opkg` / feed / 11 архитектур)](https://dadoro.github.io/zapret2-wrt/install/)
- [Веб-интерфейс LuCI и тестер стратегий](https://dadoro.github.io/zapret2-wrt/luci/)
- [Миграция с `remittor/zapret-openwrt`](https://dadoro.github.io/zapret2-wrt/MIGRATION/)
- [API, `hooks.d/`, Telegram / Home Assistant и Watchdog](https://dadoro.github.io/zapret2-wrt/INTEGRATION/)
- [Справочник CLI (`zapret2-ctl`) и UCI](https://dadoro.github.io/zapret2-wrt/cli/)
- [Частые вопросы (FAQ)](https://dadoro.github.io/zapret2-wrt/FAQ/)

---

## Лицензия и благодарности

- Лицензия проекта: [MIT](https://github.com/DaDoro/zapret2-wrt/blob/main/LICENSE).
- Движок DPI-обхода: [`bol-van/zapret2`](https://github.com/bol-van/zapret2) (`nfqws2` и Lua-библиотеки).
- Пресеты стратегий: [`Flowseal/zapret-discord-youtube`](https://github.com/Flowseal/zapret-discord-youtube).
