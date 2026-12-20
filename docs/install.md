---
title: "Установка zapret2-wrt на OpenWrt (APK, IPK, LuCI, feed)"
description: "Простая пошаговая установка zapret2-wrt и luci-app-zapret2-wrt на OpenWrt 23.05, 24.10 и 25.12+: 3 шага по SSH, установка через браузер LuCI (opkg), ручная установка, feed-репозитории и 11 архитектур."
---

# Установка `zapret2-wrt` на OpenWrt

`zapret2-wrt` работает на роутерах с OpenWrt и файрволом `fw4` (`nftables`):

- **OpenWrt 25.12+** — пакеты `.apk` (`apk`)
- **OpenWrt 23.05 / 24.10** — пакеты `.ipk` (`opkg`)

Единственная обязательная зависимость — **`kmod-nft-queue`** (никакого `python`, `jq`, `bash` или обязательного `curl`).

!!! warning "Если раньше уже стоял другой `zapret`"
    Если на роутере установлен `remittor/zapret-openwrt` (`zapret` / `luci-app-zapret`) или другой пакет `zapret2`, сначала удалите его по инструкции [Миграция](MIGRATION.md) — два перехватчика `nfqueue` не могут работать одновременно.

---

## Способ 1. За 3 шага (рекомендуемый)

Подходит для **всех** версий OpenWrt (`23.05`, `24.10`, `25.12+`). Установщик сам определит версию системы, архитектуру роутера, проверит свободное место и контрольные суммы `SHA256SUMS`.

### Шаг 1. Подключитесь к роутеру по SSH

Откройте терминал на **компьютере** *(не в браузере)*:

- **Windows:** нажмите `Win + X` → **Терминал** (или PowerShell);
- **macOS / Linux:** откройте **Terminal**.

Введите команду (если IP роутера отличается от `192.168.1.1`, подставьте свой):

```sh
ssh root@192.168.1.1
```

- При первом подключении напишите `yes` и нажмите `Enter`.
- Введите пароль администратора (тот же, что для входа в веб-интерфейс LuCI). *При вводе пароля символы на экране не появляются — это нормально, просто введите и нажмите `Enter`.*

### Шаг 2. Запустите установщик (одна команда)

Скопируйте и вставьте **одну строку** в окно SSH на роутере, затем нажмите `Enter`:

```sh
uclient-fetch -qO /tmp/install.sh https://raw.githubusercontent.com/DaDoro/zapret2-wrt/main/scripts/install.sh && sh /tmp/install.sh --add-feed
```

*(Если вдруг напишет `uclient-fetch: not found`, замените начало на `curl -fsSL ... -o /tmp/install.sh`.)*

Скрипт покажет архитектуру, свободное место на `/overlay` (нужно **≥ 750 KiB** с LuCI или **≥ 650 KiB** без него), спросит подтверждение (`y`), скачает оба пакета с проверкой `SHA256SUMS`, пропишет feed для будущих обновлений и запустит службу.

!!! tip "Почему рекомендуется ставить с `--add-feed` и ключом"
    Пакеты и индексы `packages.adb` для OpenWrt 25.12+ криптографически подписаны. При запуске с `--add-feed` скрипт **явно предупредит в сводке до вопроса `Proceed? [y/N]`** и после вашего согласия установит публичный ключ репозитория в `/etc/apk/keys/zapret2-wrt.rsa.pub`. После этого `apk` проверяет подписи пакетов **без `--allow-untrusted`**, а установка и обновления работают и через CLI, и через веб-интерфейс LuCI.

    Если вы не хотите добавлять сторонний ключ в `/etc/apk/keys/`, запустите скрипт **без** `--add-feed` — каталог ключей останется нетронутым (целостность пакетов всё равно проверится по `SHA256SUMS`). Удалить ключ можно в любой момент одной командой: `rm -f /etc/apk/keys/zapret2-wrt.rsa.pub`.

### Шаг 3. Откройте веб-интерфейс и выберите лучшую стратегию

1. Откройте в браузере `http://192.168.1.1` → **Службы → Zapret2** (`Services → Zapret2`).
2. Если появится предупреждение **`fw4_offload_conflict`** — нажмите кнопку **«Исправить автоматически»** (это сохранит полную скорость гигабитного канала).
3. Перейдите на вкладку **Тест стратегий**, выберите режим **Быстрый** (или **YouTube / googlevideo**), дождитесь окончания и нажмите **«Применить победителя»**.

Готово!

---

## Способ 2. Прямо через браузер (LuCI, без SSH)

### OpenWrt 23.05 / 24.10 (`opkg`)

На этих версиях OpenWrt пакеты можно поставить полностью через веб-интерфейс:

1. Откройте `http://192.168.1.1` → **Система → ПО** (`System → Software`).
2. Нажмите **Обновить списки...** (`Update lists...`).
3. Найдите в фильтре пакет **`kmod-nft-queue`** и нажмите **Установить** (`Install`).
4. Откройте [страницу релизов GitHub](https://github.com/DaDoro/zapret2-wrt/releases/latest) и скопируйте прямую ссылку (правый клик → «Копировать адрес ссылки») или скачайте два `.ipk`-файла:
   - `zapret2-wrt_<ver>_<arch>.ipk` *(под архитектуру вашего роутера, см. таблицу ниже)*;
   - `luci-app-zapret2-wrt_<ver>_all.ipk` *(веб-интерфейс)*.
5. В **Система → ПО** вставьте ссылку в поле **Download and install package** (или нажмите **Upload Package...** и выберите скачанный файл): **сначала** `zapret2-wrt_*.ipk`, **потом** `luci-app-zapret2-wrt_*.ipk`.
6. Обновите страницу в браузере — появится меню **Службы → Zapret2**.

### OpenWrt 25.12+ (`apk`)

В OpenWrt 25.12+ страница **Система → ПО** вызывает `apk add` **без** флага `--allow-untrusted` (проверка подписи обязательна). Так как пакеты и feed `zapret2-wrt` криптографически подписаны, достаточно **один раз** добавить публичный ключ репозитория:

```sh
uclient-fetch -qO /etc/apk/keys/zapret2-wrt.rsa.pub https://dadoro.github.io/zapret2-wrt/apk/zapret2-wrt.rsa.pub
```

После этого в **Система → ПО** работают без ошибки `UNTRUSTED signature`:

- установка по прямой ссылке (**Download and install package**);
- загрузка скачанных файлов (**Upload Package...**);
- обновление списков (**Update lists...**), установка и обновление из подключённого feed (`/etc/apk/repositories.d/zapret2-wrt.list`).

*(Проще всего поставить и ключ, и feed, и оба пакета сразу через **Способ 1** с флагом `--add-feed`.)*

---

## Способ 3. Ручная установка по SSH из файлов

1. Узнайте архитектуру своего роутера (команда в SSH):

    ```sh
    # OpenWrt 25.12+ (apk)
    apk --print-arch

    # OpenWrt 23.05 / 24.10 (opkg)
    opkg print-architecture
    ```

2. Скачайте файлы нужной архитектуры и `SHA256SUMS` из [GitHub Releases](https://github.com/DaDoro/zapret2-wrt/releases/latest) на роутер в `/tmp` (через `uclient-fetch` или `scp -O`).

3. Проверьте контрольные суммы и установите пакеты:

=== "OpenWrt 25.12+ (`apk`)"

    ```sh
    cd /tmp
    sha256sum -c SHA256SUMS --ignore-missing
    uclient-fetch -qO /etc/apk/keys/zapret2-wrt.rsa.pub https://dadoro.github.io/zapret2-wrt/apk/zapret2-wrt.rsa.pub
    apk add kmod-nft-queue
    apk add ./zapret2-wrt-<ver>-<arch>.apk ./luci-app-zapret2-wrt-<ver>.apk
    zapret2-ctl status
    ```

    *(Рекомендуется устанавливать с публичным ключом, чтобы `apk` проверял криптографическую подпись. Если не хотите добавлять ключ в `/etc/apk/keys/`, пропустите строку с `uclient-fetch` и добавьте флаг `--allow-untrusted` в команду `apk add` — целостность при этом уже проверена по `SHA256SUMS`.)*

=== "OpenWrt 23.05 / 24.10 (`opkg`)"

    ```sh
    cd /tmp
    sha256sum -c SHA256SUMS --ignore-missing
    opkg update
    opkg install kmod-nft-queue
    opkg install ./zapret2-wrt_<ver>_<arch>.ipk ./luci-app-zapret2-wrt_<ver>_all.ipk
    zapret2-ctl status
    ```

---

## Флаги `scripts/install.sh`

| Флаг | Назначение |
| --- | --- |
| `--repo <owner/repo>` | GitHub-репозиторий с релизами (по умолчанию `DaDoro/zapret2-wrt`, или `Z2_REPO`) |
| `--version <ver\|latest>` | Тег или версия релиза (по умолчанию `latest`) |
| `--no-luci` | Не устанавливать веб-интерфейс `luci-app-zapret2-wrt` (экономит место на flash) |
| `--add-feed` | Добавить GitHub Pages feed в `/etc/apk/repositories.d/zapret2-wrt.list` (и на `apk` явно установить публичный ключ `/etc/apk/keys/zapret2-wrt.rsa.pub`) или `/etc/opkg/customfeeds.conf` |
| `--dry-run` | Показать планируемые действия без скачивания и изменений в системе |
| `--yes` | Выполнить установку без вопроса `Proceed? [y/N]` |
| `-h`, `--help` | Показать справку и выйти |

Примеры:

```sh
# Посмотреть, что сделает скрипт, ничего не меняя
sh /tmp/install.sh --add-feed --dry-run

# Поставить только CLI-движок без веб-интерфейса (нужно ≥ 650 KiB на /overlay)
sh /tmp/install.sh --no-luci --yes
```

---

## Feed-репозитории (GitHub Pages)

При установке с `--add-feed` скрипт прописывает постоянные репозитории пакетов на `https://dadoro.github.io/zapret2-wrt/`:

=== "OpenWrt 25.12+ (`apk`)"

    Файл `/etc/apk/repositories.d/zapret2-wrt.list`:

    ```text
    https://dadoro.github.io/zapret2-wrt/apk/<arch>
    https://dadoro.github.io/zapret2-wrt/apk/noarch
    ```

    Если указан `--no-luci`, строка `noarch` не добавляется.

    Публичный ключ для проверки подписей APK: `https://dadoro.github.io/zapret2-wrt/apk/zapret2-wrt.rsa.pub` → сохраняется в `/etc/apk/keys/zapret2-wrt.rsa.pub` (при установке с `--add-feed` — автоматически после подтверждения).

    ```sh
    # Проверить подпись скачанного пакета или индекса вручную
    apk verify /tmp/zapret2-wrt-<ver>-<arch>.apk

    # Удалить доверенный ключ репозитория с роутера
    rm -f /etc/apk/keys/zapret2-wrt.rsa.pub
    ```

=== "OpenWrt 23.05 / 24.10 (`opkg`)"

    Файл `/etc/opkg/customfeeds.conf`:

    ```text
    src/gz zapret2_wrt https://dadoro.github.io/zapret2-wrt/ipk/<arch>
    src/gz zapret2_wrt_luci https://dadoro.github.io/zapret2-wrt/ipk/all
    ```

    Если указан `--no-luci`, строка `zapret2_wrt_luci` не добавляется.

---

## Поддерживаемые архитектуры (11)

Пакеты собираются для **11 целей OpenWrt** на базе **6 статических бинарников** `nfqws2`:

| Семейство | Архитектура пакета | Бинарник `nfqws2` | Примеры устройств |
| --- | --- | --- | --- |
| MIPS LE | `mipsel_24kc` | `linux-mipsel` | Xiaomi Mi Router 4A Gigabit / 3G (MT7621), Keenetic |
| MIPS BE | `mips_24kc` | `linux-mips` | Старые роутеры Atheros / ath79 |
| ARM64 | `aarch64_cortex-a53` | `linux-arm64` | Xiaomi AX3000T / AX3600, GL.iNet Flint 2 (MT7981/MT7986) |
| ARM64 | `aarch64_cortex-a72` | `linux-arm64` | Raspberry Pi 4, NanoPi R4S |
| ARM64 | `aarch64_cortex-a76` | `linux-arm64` | Raspberry Pi 5, NanoPi R6S |
| ARM64 | `aarch64_generic` | `linux-arm64` | Прочие ARM64-платы |
| ARMv7 | `arm_cortex-a7` | `linux-arm` | Роутеры IPQ40xx / Mediatek ARMv7 |
| ARMv7 | `arm_cortex-a9` | `linux-arm` | Linksys WRT1900AC / Netgear R7000 |
| ARMv7 | `arm_cortex-a15_neon-vfpv4` | `linux-arm` | Роутеры IPQ806x |
| x86-64 | `x86_64` | `linux-x86_64` | Мини-ПК, виртуальные машины, x86-роутеры |
| RISC-V | `riscv64_generic` | `linux-riscv64` | RISC-V платы |
| LuCI UI | `noarch` (`.apk`) / `all` (`.ipk`) | — | Универсальный пакет веб-интерфейса |

Размеры на `ramips/mt7621` (`mipsel_24kc`):

- `zapret2-wrt`: **471.7 KiB** `.apk` / **470.5 KiB** `.ipk` (бюджет ≤ 700 KiB);
- `luci-app-zapret2-wrt`: **64.0 KiB** `.apk` / **64.5 KiB** `.ipk` (бюджет ≤ 70 KiB).

---

## Что дальше

- Посмотрите описание всех 5 вкладок в разделе [LuCI и тестер стратегий](luci.md).
- Загляните в [FAQ](FAQ.md#fw4_offload_conflict), если нужно разобраться с `fw4_offload_conflict`, YouTube или `TCP Timestamps` в Windows.
