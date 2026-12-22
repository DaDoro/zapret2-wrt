---
title: "zapret2-wrt — zapret2 (nfqws2 + Lua) и пресеты Flowseal 2.0+ для OpenWrt"
description: "Нативный пакет OpenWrt для zapret2 (nfqws2 v1.0.9 + Lua) с пресетами Flowseal 2.0+, веб-интерфейсом LuCI (RU/EN), fw4/nftables, тестером стратегий для YouTube и Discord — пакеты APK и IPK."
---

![zapret2-wrt](assets/social-preview.png)

# zapret2-wrt

Нативный пакет **OpenWrt** для [`bol-van/zapret2`](https://github.com/bol-van/zapret2) (`nfqws2` v1.0.9 + Lua) с конвертером и валидатором стратегий [`Flowseal/zapret-discord-youtube`](https://github.com/Flowseal/zapret-discord-youtube) v2.0+, веб-интерфейсом **LuCI** (RU/EN) и встроенным тестером стратегий для **YouTube** и **Discord**.

- **Целевые ОС:** OpenWrt 23.05 / 24.10 (`.ipk` / `opkg`) и OpenWrt 25.12+ (`.apk` / `apk`) с `fw4` (`nftables`).
- **Версия релиза:** `v1.0.9-r2` (`1.0.9-r2`).
- **Единственная обязательная зависимость ядра:** `kmod-nft-queue` (без `python`, `jq`, `bash` и обязательного `curl`).
- **Лицензия:** [MIT](https://github.com/DaDoro/zapret2-wrt/blob/main/LICENSE) · **Репозиторий:** [DaDoro/zapret2-wrt](https://github.com/DaDoro/zapret2-wrt) · **Релизы:** [GitHub Releases](https://github.com/DaDoro/zapret2-wrt/releases) · [Changelog](https://github.com/DaDoro/zapret2-wrt/blob/main/CHANGELOG.md).

## Установка за 3 шага

1. Откройте терминал на компьютере *(Windows: `Win + X` → Терминал / PowerShell)* и подключитесь к роутеру по SSH *(пароль — как от LuCI, при вводе символы не видны)*:
   ```sh
   ssh root@192.168.1.1
   ```
2. Вставьте **одну команду** *(рекомендуется с `--add-feed`)* — установщик сам определит `apk`/`opkg` и архитектуру, проверит свободное место и `SHA256SUMS`, а на OpenWrt 25.12+ после подтверждения явно установит публичный ключ `/etc/apk/keys/zapret2-wrt.rsa.pub` для проверки подписи:
   ```sh
   uclient-fetch -qO /tmp/install.sh https://raw.githubusercontent.com/DaDoro/zapret2-wrt/main/scripts/install.sh && sh /tmp/install.sh --add-feed
   ```
3. Откройте `http://192.168.1.1` → **Службы → Zapret2** → **Тест стратегий** → **«Применить победителя»**.

На OpenWrt 23.05 / 24.10 (`opkg`) пакеты можно поставить прямо из браузера (*Система → ПО*), а на OpenWrt 25.12+ (`apk`) подписанные пакеты и feed также работают в LuCI после однократного добавления публичного ключа — см. [Установка](install.md) (там же прозрачное описание работы с ключом, ручная установка и все 11 архитектур).

## Ключевые возможности

- **Движок и пресеты из коробки:** `nfqws2` v1.0.9 + Lua-библиотеки и пресеты Flowseal 2.0+ (`general_ALT13` и др.), проверенные через `nfqws2 --dry-run` на этапе сборки.
- **Zero-Brick надёжность:** `procd` с `respawn`, обязательная проверка через `nfqws2 --dry-run` перед применением, атомарный `apply` со снимком `last-good/`, автоматический `rollback` при сбое и детекция `fw4_offload_conflict` с исправлением в 1 клик.
- **Встроенный тестер стратегий:** безопасное сравнение пресетов (`current`, `quick`, `all`, `youtube`, `custom` до 30 URL) со Step-0 baseline, автоматическим возвратом исходной стратегии, применением победителя в 1 клик и экспортом `.txt`-отчёта.
- **Сверхлёгкий след:** `0 B` RAM в простое для UI, API и хуков (без отдельного демона и второго `uhttpd`) — подходит даже для роутеров с **16 МиБ flash / 128 МиБ RAM**.
- **Открытая автоматизация:** 34 метода `ubus` (16 чтения + 18 записи), CLI `zapret2-ctl`, JSON-снимок `/var/run/zapret2/status.json` (`schema: 1`), события `ubus send zapret2.event`, хуки `/etc/zapret2-wrt/hooks.d/*.sh` и опциональный cron Watchdog.
- **Сохранение данных:** `/etc/config/zapret2` и `/etc/zapret2-wrt/` автоматически добавляются в `/etc/sysupgrade.conf` (`90-zapret2-wrt`) и переживают обновление пакета и `sysupgrade`.

## Реальные замеры производительности

Измерено на **Xiaomi Mi Router 4A Gigabit v1** (`ramips/mt7621`, `mipsel_24kc`, 16 МиБ flash / 128 МиБ RAM, OpenWrt 25.12.5, канал 1 Гбит/с IPoE):

| Метрика | Значение | Бюджет / примечание |
| --- | --- | --- |
| Размер `zapret2-wrt` (`mipsel_24kc`) | **471.7 KiB** `.apk` / **470.5 KiB** `.ipk` | Бюджет flash: ≤ 700 KiB |
| Размер `luci-app-zapret2-wrt` (`noarch` / `all`) | **64.0 KiB** `.apk` / **64.5 KiB** `.ipk` | Бюджет flash: ≤ 70 KiB |
| Память RSS процесса `nfqws2` | **~1.4–1.9 MiB** | Рабочий процесс |
| RAM в простое для UI / API / хуков | **0 B** | Нет отдельного демона и второго `uhttpd` |
| Speedtest (`flowoffload=hardware`) | **~900 Mbps** | На канале 1 Gbps IPoE |
| Обязательная зависимость | **`kmod-nft-queue`** | Без `python`, `jq`, `bash`, `curl` |

!!! tip "Реальный кейс: подбор стратегии YouTube на МТС"
    Встроенный тестер стратегий (`zapret2-ctl test start --mode youtube`) автоматически выявил на провайдере МТС:

    - `general_ALT13` с `youtube_ws=ws-disorder2` / `ws-disorder` / `ws-fake`: **`3/5`** (`tls_reset` на `redirector.googlevideo.com` и `manifest.googlevideo.com`);
    - `general_ALT13` с `youtube_ws=disabled`: **`5/5`**.

## Навигация по документации

| Раздел | Что внутри |
| --- | --- |
| [Установка](install.md) | `scripts/install.sh`, флаги, feed-репозитории APK/IPK, ручная установка и 11 архитектур |
| [LuCI и тестер](luci.md) | Все 5 вкладок интерфейса (RU/EN), отложенное применение, режимы тестера и исключения LAN |
| [Миграция](MIGRATION.md) | Пошаговый переход с `remittor/zapret-openwrt` с бэкапом, переносом списков и откатом |
| [API и хуки](INTEGRATION.md) | 34 метода `ubus`, JSON `schema: 1`, хуки `hooks.d/` (Telegram, Home Assistant, logger) и Watchdog |
| [CLI и UCI](cli.md) | Справочник `zapret2-ctl`, схема `/etc/config/zapret2`, карта файлов и `sysupgrade` |
| [FAQ](FAQ.md) | `fw4_offload_conflict`, YouTube `tls_reset`, Windows TCP Timestamps, 16 МиБ flash, откат и обновления |
