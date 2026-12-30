---
title: "Миграция с remittor/zapret-openwrt на zapret2-wrt"
description: "Пошаговая безопасная миграция с remittor/zapret-openwrt (zapret / luci-app-zapret) на zapret2-wrt: бэкап, перенос доменов, проверка fw4_offload_conflict и откат."
---

# Миграция с `remittor/zapret-openwrt` / Migrating from `remittor/zapret-openwrt`

[Русский](#ru) · [English](#english) · [Главная](index.md) · [README EN](https://github.com/DaDoro/zapret2-wrt/blob/main/README.en.md)

---

<a id="ru"></a>
## Русский

Пошаговая безопасная миграция с пакета `remittor/zapret-openwrt` (`zapret` / `luci-app-zapret`) на `zapret2-wrt` (`nfqws2` + Lua).

### 1. Полная резервная копия системы

Перед любыми изменениями сделайте бэкап конфигурации роутера и сохраните его **на компьютер** (а не только в `/tmp`):

```sh
sysupgrade -b /tmp/openwrt-backup-before-zapret2.tar.gz
```

Скачайте `/tmp/openwrt-backup-before-zapret2.tar.gz` по `scp` или через LuCI (**Система → Резервное копирование и перепрошивка**).

### 2. Экспорт пользовательских доменов и настроек

Сохраните свои списки доменов и текущую конфигурацию старого `zapret` (пути зависят от версии, проверьте существующие файлы):

```sh
mkdir -p /tmp/zapret-old-export
cp -a /etc/config/zapret /tmp/zapret-old-export/ 2>/dev/null || true
cp -a /opt/zapret/ipset /tmp/zapret-old-export/ 2>/dev/null || true
ls -la /tmp/zapret-old-export/
```

Скопируйте `/tmp/zapret-old-export/` на компьютер или оставьте копию вне `/opt/zapret` (она понадобится на шаге 5).

### 3. Остановка, отключение и удаление старого `zapret`

`zapret2-wrt` нельзя запускать одновременно со старым `zapret` (или `zapret2`): они оба перехватывают трафик через `nfqueue` и `nftables`.

```sh
# Остановить и отключить службу
[ -x /etc/init.d/zapret ] && /etc/init.d/zapret stop && /etc/init.d/zapret disable
[ -x /etc/init.d/zapret2 ] && /etc/init.d/zapret2 stop && /etc/init.d/zapret2 disable
```

Удалите пакеты через пакетный менеджер вашей версии OpenWrt:

**OpenWrt 25.12+ (`apk`):**

```sh
apk del luci-app-zapret zapret 2>/dev/null || true
# Если использовался пакет zapret2:
apk del zapret2 2>/dev/null || true
```

**OpenWrt 23.05 / 24.10 (`opkg`):**

```sh
opkg remove luci-app-zapret zapret 2>/dev/null || true
# Если использовался пакет zapret2:
opkg remove zapret2 2>/dev/null || true
```

Убедитесь, что старые процессы не запущены, и на `/overlay` достаточно места (≥ 750 KiB с LuCI, ≥ 650 KiB без LuCI):

```sh
pgrep -af 'nfqws|tpws' || echo "OK: no old zapret processes"
df -h /overlay
```

### 4. Установка `zapret2-wrt`

Установите `zapret2-wrt` через `scripts/install.sh`:

```sh
uclient-fetch -qO /tmp/install.sh \
  https://raw.githubusercontent.com/DaDoro/zapret2-wrt/main/scripts/install.sh
sh /tmp/install.sh --repo DaDoro/zapret2-wrt --add-feed
```

Подробности ручной установки `.apk` / `.ipk` приведены в разделе [Установка](install.md).

### 5. Импорт пользовательских доменов

Перенесите ваши домены в `/etc/zapret2-wrt/lists/list-general-user.txt` (или в `list-exclude-user.txt` для исключений). Команда `zapret2-ctl list clean` автоматически удалит комментарии, схемы `https://`, префиксы `www.`, пути URL и дубликаты:

```sh
# Пример: объединить старый пользовательский список с list-general-user.txt
cat /tmp/zapret-old-export/ipset/zapret-hosts-user.txt \
  >> /etc/zapret2-wrt/lists/list-general-user.txt 2>/dev/null || true

zapret2-ctl list clean /etc/zapret2-wrt/lists/list-general-user.txt
zapret2-ctl apply --reason migration
```

Также это можно сделать через LuCI: **Службы → Zapret2 → Списки и устройства**.

### 6. Проверка `fw4_offload_conflict` и подбор стратегии

Проверьте статус и наличие конфликта с `firewall.@defaults[0].flow_offloading`:

```sh
zapret2-ctl status
```

- Если в `issues` указано `fw4_offload_conflict` — проверьте последствия отключения программной разгрузки на всём роутере и подтвердите изменение в LuCI (**Обзор** или **Настройки и диагностика**) либо через `ubus call zapret2 fix_fw4_offload`. Подробнее см. [FAQ](FAQ.md#fw4_offload_conflict).
- Запустите встроенный тестер стратегий, чтобы подобрать оптимальную комбинацию для вашего провайдера:

```sh
zapret2-ctl test start --mode youtube
zapret2-ctl test status
```

### 7. Откат на старый `zapret` (если потребуется)

Если по какой-то причине нужно вернуться:

```sh
/etc/init.d/zapret2-wrt stop
/etc/init.d/zapret2-wrt disable
```

Затем удалите пакеты (`apk del luci-app-zapret2-wrt zapret2-wrt` или `opkg remove luci-app-zapret2-wrt zapret2-wrt`), установите обратно прежний пакет `remittor/zapret-openwrt` и при необходимости восстановите `/tmp/openwrt-backup-before-zapret2.tar.gz` (`sysupgrade -r /tmp/openwrt-backup-before-zapret2.tar.gz` или через LuCI).

---

## English

Step-by-step safe migration from `remittor/zapret-openwrt` (`zapret` / `luci-app-zapret`) to `zapret2-wrt` (`nfqws2` + Lua).

### 1. Create a Full System Backup

Before making any changes, back up your router configuration and copy it **to your computer** (not just `/tmp`):

```sh
sysupgrade -b /tmp/openwrt-backup-before-zapret2.tar.gz
```

Download `/tmp/openwrt-backup-before-zapret2.tar.gz` via `scp` or LuCI (**System → Backup / Flash Firmware**).

### 2. Export Custom Domains and Settings

Save your custom domain lists and previous `zapret` config (exact paths vary by version — check what exists on your router):

```sh
mkdir -p /tmp/zapret-old-export
cp -a /etc/config/zapret /tmp/zapret-old-export/ 2>/dev/null || true
cp -a /opt/zapret/ipset /tmp/zapret-old-export/ 2>/dev/null || true
ls -la /tmp/zapret-old-export/
```

Copy `/tmp/zapret-old-export/` off the router or keep it outside `/opt/zapret` for Step 5.

### 3. Stop, Disable, and Remove the Old `zapret`

`zapret2-wrt` cannot run alongside an older `zapret` (or `zapret2`) package because both intercept traffic via `nfqueue` and `nftables`.

```sh
# Stop and disable the service
[ -x /etc/init.d/zapret ] && /etc/init.d/zapret stop && /etc/init.d/zapret disable
[ -x /etc/init.d/zapret2 ] && /etc/init.d/zapret2 stop && /etc/init.d/zapret2 disable
```

Remove the old packages using your OpenWrt package manager:

**OpenWrt 25.12+ (`apk`):**

```sh
apk del luci-app-zapret zapret 2>/dev/null || true
# If zapret2 was installed:
apk del zapret2 2>/dev/null || true
```

**OpenWrt 23.05 / 24.10 (`opkg`):**

```sh
opkg remove luci-app-zapret zapret 2>/dev/null || true
# If zapret2 was installed:
opkg remove zapret2 2>/dev/null || true
```

Confirm no legacy processes remain and verify free `/overlay` space (≥ 750 KiB with LuCI, ≥ 650 KiB without LuCI):

```sh
pgrep -af 'nfqws|tpws' || echo "OK: no old zapret processes"
df -h /overlay
```

### 4. Install `zapret2-wrt`

Run `scripts/install.sh`:

```sh
uclient-fetch -qO /tmp/install.sh \
  https://raw.githubusercontent.com/DaDoro/zapret2-wrt/main/scripts/install.sh
sh /tmp/install.sh --repo DaDoro/zapret2-wrt --add-feed
```

For manual `.apk` / `.ipk` installation commands, see [README.en.md](https://github.com/DaDoro/zapret2-wrt/blob/main/README.en.md#quick-install).

### 5. Import Custom Domains

Import your domains into `/etc/zapret2-wrt/lists/list-general-user.txt` (or `list-exclude-user.txt` for exclusions). `zapret2-ctl list clean` automatically strips comments, `https://` schemes, `www.` prefixes, URL paths, and duplicates:

```sh
# Example: append your old user hostlist into list-general-user.txt
cat /tmp/zapret-old-export/ipset/zapret-hosts-user.txt \
  >> /etc/zapret2-wrt/lists/list-general-user.txt 2>/dev/null || true

zapret2-ctl list clean /etc/zapret2-wrt/lists/list-general-user.txt
zapret2-ctl apply --reason migration
```

You can also paste domains directly in LuCI: **Services → Zapret2 → Lists & Devices**.

### 6. Check `fw4_offload_conflict` and Tune Strategy

Inspect service health and check for `firewall.@defaults[0].flow_offloading` conflict:

```sh
zapret2-ctl status
```

- If `issues` reports `fw4_offload_conflict`, review the effects of disabling software offloading router-wide and confirm in LuCI (**Overview** or **Settings & Diagnostics**) or via `ubus call zapret2 fix_fw4_offload`. See [FAQ](FAQ.md#fw4_offload_conflict-en).
- Run the built-in Strategy Tester to pick the best preset for your ISP:

```sh
zapret2-ctl test start --mode youtube
zapret2-ctl test status
```

### 7. Rolling Back to Old `zapret`

If you ever need to revert:

```sh
/etc/init.d/zapret2-wrt stop
/etc/init.d/zapret2-wrt disable
```

Then remove `zapret2-wrt` (`apk del luci-app-zapret2-wrt zapret2-wrt` or `opkg remove luci-app-zapret2-wrt zapret2-wrt`), reinstall `remittor/zapret-openwrt`, and if needed restore `/tmp/openwrt-backup-before-zapret2.tar.gz` (`sysupgrade -r /tmp/openwrt-backup-before-zapret2.tar.gz` or via LuCI).
