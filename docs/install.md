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

Подходит для **всех** версий OpenWrt (`23.05`, `24.10`, `25.12+`). Установщик сам определит версию системы, архитектуру роутера, проверит свободное место и подписи индексов.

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

Установщик проверяет свободное место на `/overlay` и просит подтверждение. Минимальный порог — 750 КиБ с LuCI или 650 КиБ без неё. Для распаковки, дополнительных зависимостей и отката может потребоваться больше места. При первой установке пакет включает автозапуск и запускает службу на работающем роутере. При обновлении через этот установщик сохраняется состояние автозапуска.

!!! warning "Переход с IPK 1.0.9-r2 на 1.0.9-r3"
    На OpenWrt 23.05 и 24.10 используйте актуальный `install.sh --add-feed` из шага 2. При прямом `opkg upgrade` или обновлении через LuCI скрипт удаления из r2 останавливает службу и отключает её автозапуск до выполнения скриптов r3. Установщик запоминает прежнее состояние до запуска opkg и восстанавливает его после установки. Сохраните резервную копию и запланируйте перерыв в работе службы.

!!! warning "Доверие к репозиторию"
    `--add-feed` добавляет системный ключ стороннего репозитория и устанавливает пакеты по имени. Установщик проверяет каждый индекс с загруженным ключом. При недоступном ключе или неверной подписи установка прекращается. Сверьте SHA-256 файла ключа у владельца проекта по независимому каналу и передайте его через `--key-sha256`. Без этого параметра первое получение ключа опирается на HTTPS. При смене ключа параметр обязателен.

    Без `--add-feed` скрипт скачивает файлы релиза и проверяет `SHA256SUMS`. Для APK подпись проверяется с временной копией ключа. Для IPK сумма из того же релиза проверяет целостность, но сама по себе не подтверждает источник.

### Шаг 3. Откройте веб-интерфейс и выберите лучшую стратегию

1. Откройте в браузере `http://192.168.1.1` → **Службы → Zapret2** (`Services → Zapret2`).
2. Если появится предупреждение **`fw4_offload_conflict`** — проверьте настройки разгрузки. Изменения глобальных параметров firewall затрагивают все устройства и могут снизить скорость.
3. Перейдите на вкладку **Тест стратегий**, выберите режим **Быстрый** (или **YouTube / googlevideo**), дождитесь завершения и оцените результат. Во время сравнения обработка трафика будет временно отключаться для всех устройств.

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

Подключите репозиторий с проверкой подписей через `--add-feed` по инструкции выше. Дальше обновляйте списки и пакеты по имени в разделе **Система → ПО**. Установка локального APK способна закрепить его в `/etc/apk/world`. Чтобы снять такую привязку и заменить устаревшие адреса ленты, повторно запустите установщик с `--add-feed`. Проверьте, что напротив имён пакетов в `world` нет ограничений по хешу.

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

3. Подставьте версию пакета и свою архитектуру. Выполните блок целиком в оболочке BusyBox. На OpenWrt 25.12 предварительно установите проверенный ключ в `/etc/apk/keys/zapret2-wrt.rsa.pub`.

```sh
(
    set -e
    cd /tmp
    ver=1.0.9-r1
    arch=x86_64
    if command -v apk >/dev/null; then
        core="zapret2-wrt-$ver-$arch.apk"
        luci="luci-app-zapret2-wrt-$ver.apk"
    else
        core="zapret2-wrt_${ver}_$arch.ipk"
        luci="luci-app-zapret2-wrt_${ver}_all.ipk"
    fi
    for f in "$core" "$luci"; do
        awk -v file="$f" '$2 == file { print; n++ } END { exit n != 1 }' SHA256SUMS > z2-check
        sha256sum -c z2-check
    done
    rm -f z2-check
    if command -v apk >/dev/null; then
        apk update
        apk add "./$core" "./$luci"
    else
        opkg update
        opkg install "./$core" "./$luci"
    fi
    zapret2-ctl status
)
```

---

## Флаги `scripts/install.sh`

| Флаг | Назначение |
| --- | --- |
| `--repo <owner/repo>` | GitHub-репозиторий с релизами (по умолчанию `DaDoro/zapret2-wrt`, или `Z2_REPO`) |
| `--version <ver\|latest>` | Тег или версия релиза (по умолчанию `latest`). Конкретная версия доступна без `--add-feed` |
| `--no-luci` | Не устанавливать веб-интерфейс `luci-app-zapret2-wrt` (экономит место на flash) |
| `--add-feed` | Добавить GitHub Pages feed в `/etc/apk/repositories.d/zapret2-wrt.list` (и на `apk` явно установить публичный ключ `/etc/apk/keys/zapret2-wrt.rsa.pub`) или `/etc/opkg/customfeeds.conf` |
| `--key-sha256 HASH` | Проверенный SHA-256 файла открытого ключа в нижнем регистре |
| `--dry-run` | Показать планируемые действия без скачивания и изменений в системе |
| `--yes` | Подтвердить установку без запроса (обязательно без терминала) |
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
    https://dadoro.github.io/zapret2-wrt/apk/<arch>/packages.adb
    https://dadoro.github.io/zapret2-wrt/apk/noarch/packages.adb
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

    Если указан `--no-luci`, строка `zapret2_wrt_luci` не добавляется. Установщик загружает `ipk/zapret2-wrt.pub`, проверяет `Packages.sig` через `usign` и сохраняет ключ в `/etc/opkg/keys/<отпечаток>`. Контрольная копия для обнаружения смены ключа хранится в `/etc/opkg/zapret2-wrt.pub`. Проверка подписей в `/etc/opkg.conf` должна быть включена.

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

Лимиты сжатых пакетов в CI составляют 700 КиБ для ядра `mipsel_24kc` и 70 КиБ для LuCI. Расход места после установки зависит от файловой системы и установленных зависимостей.

---

## Что дальше

- Посмотрите описание всех 5 вкладок в разделе [LuCI и тестер стратегий](luci.md).
- Загляните в [FAQ](FAQ.md#fw4_offload_conflict), если нужно разобраться с `fw4_offload_conflict`, YouTube или `TCP Timestamps` в Windows.
