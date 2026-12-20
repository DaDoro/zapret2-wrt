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

---

## Установка за 3 шага

1. **Подключитесь к роутеру по SSH** из терминала на компьютере *(Windows: `Win + X` → Терминал / PowerShell; macOS / Linux: Terminal; пароль — как от LuCI, при вводе он не виден)*:
   ```sh
   ssh root@192.168.1.1
   ```
2. **Вставьте одну команду** *(рекомендуется с `--add-feed`)* и нажмите `Enter` *(скрипт сам определит `apk`/`opkg` и архитектуру, проверит место и `SHA256SUMS`; на OpenWrt 25.12+ после подтверждения `Proceed? [y/N]` явно установит публичный ключ `/etc/apk/keys/zapret2-wrt.rsa.pub` и подключит подписанный feed, чтобы `apk` проверял подписи без `--allow-untrusted`)*:
   ```sh
   uclient-fetch -qO /tmp/install.sh https://raw.githubusercontent.com/DaDoro/zapret2-wrt/main/scripts/install.sh && sh /tmp/install.sh --add-feed
   ```
   *(Если не хотите добавлять ключ в `/etc/apk/keys/`, запустите без `--add-feed` — тогда пакеты проверятся по `SHA256SUMS` и системное хранилище ключей останется нетронутым.)*
3. **Откройте `http://192.168.1.1`** → **Службы → Zapret2** → при предупреждении `fw4_offload_conflict` нажмите **«Исправить автоматически»**, затем во вкладке **Тест стратегий** запустите тест и нажмите **«Применить победителя»**.

> **Можно ли поставить прямо через браузер в LuCI (без SSH)?**  
> Да, на **OpenWrt 23.05 / 24.10 (`opkg`)** — через *Система → ПО → Download and install package / Upload Package* (сначала `kmod-nft-queue`, потом `.ipk` ядра и LuCI).  
> На **OpenWrt 25.12+ (`apk`)** пакеты и feed криптографически подписаны. Если один раз добавить публичный ключ репозитория (автоматически через `install.sh --add-feed` или командой `uclient-fetch -qO /etc/apk/keys/zapret2-wrt.rsa.pub https://dadoro.github.io/zapret2-wrt/apk/zapret2-wrt.rsa.pub`), то в LuCI *Система → ПО* (`Update lists`, `Install`, `Upgrade`, установка по URL и `Upload Package`) всё также работает без ошибки `UNTRUSTED signature`.  
> Подробная инструкция (ручная установка, feed-репозитории, удаление ключа, 11 архитектур): [Установка](https://dadoro.github.io/zapret2-wrt/install/). Если раньше стоял `remittor/zapret-openwrt`, сначала см. [миграцию](https://dadoro.github.io/zapret2-wrt/MIGRATION/).

---

## Почему `zapret2-wrt`

- **Движок `nfqws2` + Lua и пресеты Flowseal 2.0+ из коробки** — вместо ручного переноса Windows `.bat`-скриптов стратегии (`general_ALT13` и др.) конвертируются и проходят `nfqws2 --dry-run` на этапе сборки и перед каждым применением.
- **Сверхлёгкий след без отдельного демона** — `471.7 KiB` `.apk` / `470.5 KiB` `.ipk` (ядро), `64.0 KiB` `.apk` / `64.5 KiB` `.ipk` (LuCI), `~1.4–1.9 MiB` RSS и **`0 B` RAM** в простое для UI, API и хуков (подходит для 16 МиБ flash / 128 МиБ RAM).
- **Безопасный `fw4` / `nftables` + `flowoffload=hardware`** — автоматическая детекция и исправление `fw4_offload_conflict` в 1 клик, сохраняя **`~900 Mbps`** на канале 1 Gbps IPoE (MT7621).
- **Zero-Brick надёжность и встроенный тестер** — `procd` с `respawn`, атомарный `apply` со снимком `last-good/` и автоматическим `rollback`, безопасный подбор стратегий (`current`, `quick`, `all`, `youtube`, `custom`) с возвратом исходного конфига.
- **Родные пакеты `.apk` и `.ipk` + открытый API** — 11 архитектур OpenWrt, подписываемый/проверяемый SHA-256 GitHub Pages feed, 34 метода `ubus`, хуки `hooks.d/`, опциональный Watchdog и сохранение всех настроек при `sysupgrade`.

---

## Возможности

- **Актуальный движок и пресеты:** `nfqws2` v1.0.9 с Lua-библиотеками и пресетами Flowseal 2.0+ (`general_ALT13` и др.), проверенными через `nfqws2 --dry-run` на этапе сборки.
- **Zero-Brick надёжность:**
  - `procd` с автоматическим `respawn`;
  - обязательная проверка через `nfqws2 --dry-run` перед применением;
  - атомарный `apply` со снимком `last-good/` и автоматическим откатом (`rollback`) при сбое;
  - обнаружение конфликта `fw4_offload_conflict` и исправление в 1 клик.
- **Встроенный тестер стратегий:** безопасное сравнение пресетов (`current`, `quick`, `all`, `youtube`, `custom` до 30 URL) со Step-0 baseline, автоматическим возвратом исходной стратегии, живым прогрессом, применением победителя в 1 клик и экспортом `.txt`-отчёта.
- **Сверхлёгкий след:** нулевой фоновый расход RAM для UI, API и хуков (нет дополнительного демона и второго `uhttpd`) — подходит даже для роутеров с **16 МиБ flash / 128 МиБ RAM**.
- **Открытая автоматизация:** единый `ubus` API (34 метода: 16 чтения + 18 записи), CLI `zapret2-ctl`, JSON-снимок `/var/run/zapret2/status.json` (`schema: 1`), события `ubus send zapret2.event`, хуки `/etc/zapret2-wrt/hooks.d/*.sh` и опциональный cron Watchdog.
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

Измерено на **Xiaomi Mi Router 4A Gigabit v1** (`ramips/mt7621`, `mipsel_24kc`, 16 МиБ flash / 128 МиБ RAM, OpenWrt 25.12.5, канал 1 Гбит/с IPoE):

| Метрика | Значение | Бюджет / примечание |
| --- | --- | --- |
| Размер `zapret2-wrt` (`mipsel_24kc`) | **471.7 KiB** `.apk` / **470.5 KiB** `.ipk` | Бюджет flash: ≤ 700 KiB |
| Размер `luci-app-zapret2-wrt` (`noarch`/`all`) | **64.0 KiB** `.apk` / **64.5 KiB** `.ipk` | Бюджет flash: ≤ 70 KiB |
| Память RSS процесса `nfqws2` | **~1.4–1.9 MiB** | Рабочий процесс |
| RAM в простое для UI / API / хуков | **0 B** | Нет отдельного демона и второго `uhttpd` |
| Speedtest (`flowoffload=hardware`) | **~900 Mbps** | На канале 1 Gbps IPoE |
| Обязательная зависимость | **`kmod-nft-queue`** | Без `python`, `jq`, `bash`, `curl` |

### Реальный кейс: подбор стратегии YouTube на МТС

Встроенный тестер стратегий (`zapret2-ctl test start --mode youtube`) автоматически выявил на провайдере МТС:

- `general_ALT13` с `youtube_ws=ws-disorder2` / `ws-disorder` / `ws-fake`: **`3/5`** (`tls_reset` на `redirector.googlevideo.com` и `manifest.googlevideo.com`);
- `general_ALT13` с `youtube_ws=disabled`: **`5/5`**.

---

## Веб-интерфейс LuCI

После установки откройте **Службы → Zapret2** (`Services → Zapret2`). Интерфейс доступен на русском и английском языках и включает 5 вкладок:

1. **Обзор (`Overview`)** — состояние службы, здоровье (`ok` / `degraded` / `down` / `stopped`), активная стратегия, счётчики пакетов `nfqueue` и сбросов, аптайм, RSS-память, версии, предупреждение о `fw4_offload_conflict` и быстрые действия.
2. **Стратегии (`Strategies`)** — сетка пресетов, переключатели Flowseal 2.0+ (`game_filter`, `ipset_mode`, `youtube_ws`, `autohostlist`, активные fake-пейлоады), загрузка `.bin` (≤ 16 KiB), импорт `.bat`, режим эксперта (`custom.profile` с `--dry-run`) и липкая панель отложенного применения.
3. **Тест стратегий (`Strategy Tester`)** — режимы `current`, `quick`, `all`, `youtube` и `custom` (до 30 URL), Step-0 Baseline, живой прогресс, применение победителя в 1 клик и экспорт отчёта `.txt`.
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

- **Почему появляется `fw4_offload_conflict`?** — Глобальный `firewall.@defaults[0].flow_offloading='1'` обходит `nftables` hook. Исправьте в 1 клик в LuCI или командой `ubus call zapret2 fix_fw4_offload` — встроенный `flowoffload=hardware` сохранит ~900 Mbps.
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
