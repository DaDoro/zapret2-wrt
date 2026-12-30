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
2. Установите пакеты по имени из подписанного репозитория. Сверьте отпечаток ключа по независимому каналу и при необходимости укажите `--key-sha256 HASH`. Без терминала требуется `--yes`.
   ```sh
   uclient-fetch -qO /tmp/install.sh https://raw.githubusercontent.com/DaDoro/zapret2-wrt/main/scripts/install.sh && sh /tmp/install.sh --add-feed
   ```
3. В LuCI откройте **Службы → Zapret2** и проверьте состояние очереди и службы. Режим `current` проверяет текущую стратегию без перезапуска. При сравнении стратегий обработка трафика временно отключается для всех устройств.

На OpenWrt 23.05 / 24.10 (`opkg`) пакеты можно поставить прямо из браузера (*Система → ПО*), а на OpenWrt 25.12+ (`apk`) подписанные пакеты и feed также работают в LuCI после однократного добавления публичного ключа — см. [Установка](install.md) (там же прозрачное описание работы с ключом, ручная установка и все 11 архитектур).

## Ключевые возможности

- **Движок и пресеты из коробки:** `nfqws2` v1.0.9 + Lua-библиотеки и пресеты Flowseal 2.0+ (`general_ALT13` и др.), проверенные через `nfqws2 --dry-run` на этапе сборки.
- **Проверка запуска.** После `nfqws2 --dry-run` и проверки Lua контроллер проверяет процесс, очередь и правила nft. При сбое он пытается вернуть рабочую конфигурацию и сообщает результат.
- **Тестер стратегий.** Сравнивает число завершённых запросов HTTP с исходной стратегией и результатом без обработки трафика. Рекомендация появляется только при подтверждённом улучшении.
- **Память.** Запросы LuCI и хуки расходуют RAM во время выполнения. Перед обновлением проверьте свободную память и место для снимков на overlay.
- **Открытая автоматизация:** 37 методов `ubus` (15 для чтения, 20 для записи и 2 для администраторов), CLI `zapret2-ctl`, JSON-снимок `/var/run/zapret2/status.json` (`schema: 1`), события `ubus send zapret2.event`, хуки `/etc/zapret2-wrt/hooks.d/*.sh` и опциональный cron Watchdog.
- **Сохранение данных:** `/etc/config/zapret2` и `/etc/zapret2-wrt/` автоматически добавляются в `/etc/sysupgrade.conf` (`90-zapret2-wrt`) и переживают обновление пакета и `sysupgrade`.

## Реальные замеры производительности

Данные предыдущей сборки на **Xiaomi Mi Router 4A Gigabit v1** (`ramips/mt7621`, `mipsel_24kc`, 16 МиБ flash / 128 МиБ RAM, OpenWrt 25.12.5, канал 1 Гбит/с IPoE):

| Метрика | Значение | Бюджет / примечание |
| --- | --- | --- |
| Размер `zapret2-wrt` (`mipsel_24kc`) | **471.7 KiB** `.apk` / **470.5 KiB** `.ipk` | Лимит размера пакета ≤ 700 KiB |
| Размер `luci-app-zapret2-wrt` (`noarch` / `all`) | **64.0 KiB** `.apk` / **64.5 KiB** `.ipk` | Лимит размера пакета ≤ 70 KiB |
| RSS процесса `nfqws2` | 1,4–1,9 МиБ в первом замере | В отдельном наблюдении спустя несколько суток на OpenWrt 25.12.5 зафиксировано 4,73–4,74 МиБ с пиком 6,13 МиБ. Расход зависит от нагрузки. |
| LuCI | Без отдельного демона | Запросы используют память веб-сервера и временных процессов |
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
| [API и хуки](INTEGRATION.md) | 37 методов `ubus`, JSON `schema: 1`, хуки `hooks.d/` (Telegram, Home Assistant, logger) и Watchdog |
| [CLI и UCI](cli.md) | Справочник `zapret2-ctl`, схема `/etc/config/zapret2`, карта файлов и `sysupgrade` |
| [FAQ](FAQ.md) | `fw4_offload_conflict`, YouTube `tls_reset`, Windows TCP Timestamps, 16 МиБ flash, откат и обновления |
