---
title: "Частые вопросы (FAQ) по zapret2-wrt на OpenWrt"
description: "Ответы на частые вопросы о zapret2-wrt: конфликт fw4_offload_conflict, ошибка tls_reset на YouTube, TCP Timestamps в Windows, 16 МиБ flash, исключения LAN, sysupgrade, откат и обновления пресетов."
---

# Частые вопросы (FAQ) / Frequently Asked Questions

[Русский](#ru) · [English](#english) · [Главная](index.md) · [README EN](https://github.com/DaDoro/zapret2-wrt/blob/main/README.en.md)

---

<a id="ru"></a>
## Русский

<a id="fw4_offload_conflict"></a>
### Почему появляется предупреждение `fw4_offload_conflict` и как его исправить?

В OpenWrt глобальный `flow_offloading` (`firewall.@defaults[0].flow_offloading='1'`) отправляет уже установленные соединения в быстрый путь (fastpath) ядра/железа в обход `nftables` hook, из-за чего `nfqws2` перестаёт получать пакеты этих соединений.

`zapret2-wrt` сам управляет offload безопасно через собственный `flowoffload` (`hardware` / `software` / `none`). Чтобы убрать конфликт:

- **В LuCI** подтвердите исправление на вкладке **Обзор** или **Настройки и диагностика**. Программная разгрузка отключится для всего роутера, firewall перезагрузится, а Zapret2 перейдёт в аппаратный режим. Соединения могут прерваться.
- **Через CLI / `ubus`:**
  ```sh
  ubus call zapret2 fix_fw4_offload
  ```

На MT7621 (Xiaomi Mi Router 4A Gigabit v1, OpenWrt 25.12.5, 1 Гбит/с IPoE) с `flowoffload=hardware` внутри `zapret2-wrt` скорость составляет **~900 Mbps**.

### Видео на YouTube не загружаются (ошибка `tls_reset`)

У некоторых провайдеров дополнительные параметры `youtube_ws` ломают TLS-рукопожатие. Реальный замер на провайдере **МТС** встроенным тестером стратегий:

- `general_ALT13` + `youtube_ws=ws-disorder2` / `ws-disorder` / `ws-fake`: **`3/5`** (`tls_reset` на `redirector.googlevideo.com` и `manifest.googlevideo.com`);
- `general_ALT13` + `youtube_ws=disabled`: **`5/5`**.

Решение: отключите `youtube_ws` (`zapret2-ctl set-toggle youtube_ws disabled && zapret2-ctl apply --reason youtube`) или запустите автоматический подбор в **Службы → Zapret2 → Тест стратегий** (`youtube`) либо через CLI:

```sh
zapret2-ctl test start --mode youtube
zapret2-ctl test status
zapret2-ctl test apply <id_победителя>
```

### Windows и `TCP Timestamps`

Некоторые стратегии используют модификации, зависящие от TCP Timestamps (в статусе отображается `tcp_ts_required: true`). Если на Windows-клиенте такая стратегия работает нестабильно, включите их от имени администратора:

```cmd
netsh int tcp set global timestamps=enabled
```

### Советы для роутеров с 16 МиБ flash

- Размер `zapret2-wrt` (`mipsel_24kc`): **471.7 KiB** `.apk` / **470.5 KiB** `.ipk` (бюджет ≤ 700 KiB), `luci-app-zapret2-wrt`: **64.0 KiB** `.apk` / **64.5 KiB** `.ipk` (бюджет ≤ 70 KiB).
- Если места впритык, можно установить только CLI-пакет без веб-интерфейса: `sh /tmp/install.sh --no-luci --repo DaDoro/zapret2-wrt` (минимум 650 KiB на `/overlay` вместо 750 KiB).
- Не оставляйте включённым `debug_log` надолго — используйте временный 5-минутный режим во вкладке **Настройки и диагностика**.
- В UI редактор списков защищён лимитом **128 KiB**, а загрузка пользовательских `.bin`-фейков ограничена **16 KiB**.

### Как исключить отдельные устройства LAN (консоль, ТВ, рабочий ПК)?

Исключения применяются **на лету** в `nftables` без перезапуска `nfqws2`. Поддерживаются IP, CIDR и MAC:

- В LuCI: **Службы → Zapret2 → Списки и устройства** (список формируется из DHCP/ARP).
- Через CLI:
  ```sh
  zapret2-ctl devices list
  zapret2-ctl devices exclude 192.168.1.50
  zapret2-ctl devices exclude AA:BB:CC:DD:EE:FF
  zapret2-ctl devices include 192.168.1.50
  ```

### Сохраняются ли настройки при обновлении пакета и `sysupgrade`?

Да. При установке скрипт `90-zapret2-wrt` автоматически добавляет в `/etc/sysupgrade.conf` две записи:

- `/etc/config/zapret2`
- `/etc/zapret2-wrt/` (списки, фейки, Lua, пресеты, `custom.profile`, `hooks.d/`, `last-good/`)

### Как откатить неудачное изменение и сделать резервную копию?

После успешного применения контроллер хранит подтверждённый и предыдущий снимки. При отказе запуска он пытается вернуть подтверждённую конфигурацию. Проверьте результат в статусе и журнале. Возврат к предыдущему снимку выполняется командой

```sh
zapret2-ctl rollback
```

Полный экспорт/импорт конфигурации и пользовательских файлов в архиве `.tar.gz` доступен в LuCI (**Настройки и диагностика → Резервное копирование и восстановление**) и через методы `ubus`: `backup_export` / `backup_restore`.

### Как обновляются пресеты Flowseal и проверяется их целостность?

Бандл `presets-latest` собирается ежедневно в GitHub Actions (`presets-sync.yml`) с проверкой каждого пресета через `nfqws2 --dry-run`. При обновлении на роутере (`zapret2-ctl update presets` или кнопка в LuCI):

- скачиваются `SHA256SUMS` и `presets-bundle.tar.gz` (ограничение размера — 2 МиБ);
- обязательно проверяется совпадение **SHA-256** (без совпадения установка отменяется);
- пути внутри архива проверяются на безопасность (разрешены только `manifest.json`, `presets/`, `lists/`, `fakes/`, `lua/` без `..`, ведущих `/` и ссылок);
- установка выполняется атомарно.

---

## English

<a id="fw4_offload_conflict-en"></a>
### Why does `fw4_offload_conflict` appear and how do I fix it?

OpenWrt's global `flow_offloading` (`firewall.@defaults[0].flow_offloading='1'`) sends established flows through the kernel/hardware fastpath, bypassing the `nftables` queue hook so `nfqws2` stops seeing packets for those connections.

`zapret2-wrt` manages flow offloading safely via its own `flowoffload` setting (`hardware` / `software` / `none`). To fix the conflict:

- **In LuCI** confirm the change on **Overview** or **Settings & Diagnostics**. The fix disables software offloading router-wide, reloads the firewall and sets Zapret2 to hardware mode. Connections may be interrupted.
- **Via CLI / `ubus`:**
  ```sh
  ubus call zapret2 fix_fw4_offload
  ```

On a Xiaomi Mi Router 4A Gigabit v1 (`mt7621`, OpenWrt 25.12.5, 1 Gbps IPoE) using `flowoffload=hardware` inside `zapret2-wrt`, throughput reaches **~900 Mbps**.

### YouTube videos do not load (`tls_reset`)

On some ISPs, extra `youtube_ws` options break TLS handshakes. Real Strategy Tester measurement on **MTS ISP**:

- `general_ALT13` + `youtube_ws=ws-disorder2` / `ws-disorder` / `ws-fake`: **`3/5`** (`tls_reset` on `redirector.googlevideo.com` and `manifest.googlevideo.com`);
- `general_ALT13` + `youtube_ws=disabled`: **`5/5`**.

Fix: disable `youtube_ws` (`zapret2-ctl set-toggle youtube_ws disabled && zapret2-ctl apply --reason youtube`), or run the built-in Strategy Tester under **Services → Zapret2 → Strategy Tester** (`youtube`) or via CLI:

```sh
zapret2-ctl test start --mode youtube
zapret2-ctl test status
zapret2-ctl test apply <winner_id>
```

### Windows `TCP Timestamps`

Some strategies require TCP Timestamps (`tcp_ts_required: true` in status output). If such a strategy behaves inconsistently on a Windows client, enable them from an elevated Command Prompt:

```cmd
netsh int tcp set global timestamps=enabled
```

### Tips for 16 MiB Flash Routers

- Package sizes: `zapret2-wrt` (`mipsel_24kc`) is **471.7 KiB** `.apk` / **470.5 KiB** `.ipk` (budget ≤ 700 KiB); `luci-app-zapret2-wrt` is **64.0 KiB** `.apk` / **64.5 KiB** `.ipk` (budget ≤ 70 KiB).
- If flash is extremely tight, install the CLI package without LuCI: `sh /tmp/install.sh --no-luci --repo DaDoro/zapret2-wrt` (requires ≥ 650 KiB free on `/overlay` instead of 750 KiB).
- Avoid leaving `debug_log` enabled persistently — use the temporary 5-minute debug mode in **Settings & Diagnostics**.
- List editing in the UI is guarded at **128 KiB**, and custom `.bin` fake uploads are capped at **16 KiB**.

### How do I exclude specific LAN devices (console, TV, work PC)?

Exclusions apply **live** in `nftables` without restarting `nfqws2`. IP, CIDR, and MAC targets are supported:

- In LuCI: **Services → Zapret2 → Lists & Devices** (populated from DHCP/ARP).
- Via CLI:
  ```sh
  zapret2-ctl devices list
  zapret2-ctl devices exclude 192.168.1.50
  zapret2-ctl devices exclude AA:BB:CC:DD:EE:FF
  zapret2-ctl devices include 192.168.1.50
  ```

### Are settings preserved across package upgrades and `sysupgrade`?

Yes. During install, `90-zapret2-wrt` adds both paths to `/etc/sysupgrade.conf`:

- `/etc/config/zapret2`
- `/etc/zapret2-wrt/` (lists, fakes, Lua, presets, `custom.profile`, `hooks.d/`, `last-good/`)

### How do I roll back a bad change or create a backup?

After a successful apply the controller keeps the confirmed and previous snapshots. If startup fails, check whether recovery succeeded in the status and log. To restore the previous snapshot, run

```sh
zapret2-ctl rollback
```

Full `.tar.gz` backup & restore of configuration and user files is available in LuCI (**Settings & Diagnostics → Backup & Restore**) and via the `ubus` methods `backup_export` / `backup_restore`.

### How are Flowseal presets updated and verified?

The rolling `presets-latest` bundle is rebuilt daily in GitHub Actions (`presets-sync.yml`) and validated with `nfqws2 --dry-run`. When updating on the router (`zapret2-ctl update presets` or via LuCI):

- `SHA256SUMS` and `presets-bundle.tar.gz` are downloaded (2 MiB max size);
- **SHA-256** checksum must match or the update is aborted;
- tar entries are strictly validated (only `manifest.json`, `presets/`, `lists/`, `fakes/`, `lua/` — no `..`, leading `/`, or symlinks);
- installation is performed atomically.
