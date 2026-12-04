# SPDX-License-Identifier: GPL-2.0-or-later
"""Run with Python and BusyBox; --shell emits the same fixtures for a Toon."""
from pathlib import Path
import subprocess, sys
root = Path(__file__).resolve().parents[3]
ui = root / 'retoon/toon-ui'
api = (ui / 'api.sh').read_text()
prefix = api[api.index('reply()'):api.index('# esc and val')]
atomic = api[api.index('atomic_save()'):api.index('# Replace a key=value')]
route = api[api.index('"POST /settings/ntp")'):api.index('"POST /settings/hostname")')]
route = route.replace('/etc/init.d/S49ntpd restart', 'printf restart >> "$DIR/restarts"')
script = r"""set -eu
T=$(mktemp -d /tmp/ntp-test.XXXXXX)
trap 'rm -rf "$T"' EXIT
export T DIR=$T
"""
handler = prefix + atomic + r"""
body() { printf '%s\n' "server=$INPUT"; }
rw() { return 0; }
ro() { return 0; }
[ "${FAIL_COPY:-0}" = 0 ] || cp() { return 1; }
case 'POST /settings/ntp' in
""" + route + '\nesac\n'
script += "cat > \"$T/api\" <<'API'\n" + handler + 'API\n'
script += r"""
for INPUT in '' 'ntp.example.org' '10.0.0.1' '2001:db8::1' '::1' '::ffff:10.0.0.1' '2001:db8:0:0:0:0:0:1'; do
 export INPUT
 sh "$T/api" > "$T/result"
 grep -q '200 OK' "$T/result"
 grep -Fxq "server=$INPUT" "$T/ntp.conf"
 ls -l "$T/ntp.conf" | grep -q "^-rw-------"
done
cp "$T/ntp.conf" "$T/before"
for INPUT in '1.2.3.4:123' 'ntp.example.org:123' ':123' 'host:' '-q' 'host name' 'https://ntp.example.org' 'a;touch /tmp/nope' "$(printf '%0254d' 0)"; do
 export INPUT
 sh "$T/api" > "$T/result"
 grep -q '400 Bad Request' "$T/result"
 cmp "$T/before" "$T/ntp.conf"
done
INPUT=ntp.example.org FAIL_COPY=1 sh "$T/api" > "$T/result"
grep -q '500 Internal Server Error' "$T/result"
cmp "$T/before" "$T/ntp.conf"
"""
for model in ['toon1', 'toon2']:
    path = root / f'buildroot/board/quby/{model}/rootfs-overlay/etc/init.d/S49ntpd'
    service = path.read_text().replace('/mnt/data/toon-os/config/ntp.conf', '$T/ntp.conf')
    service = service.replace('case "$1" in', 'start-stop-daemon() { printf "%s\\n" "$*" >> "$T/daemon"; }\ncase "$1" in')
    service = service.replace('start-stop-daemon', 'daemon_stub')
    script += "cat > \"$T/service\" <<'SERVICE'\n" + service + '\nSERVICE\n'
    script += r"""
chmod +x "$T/service"
rm -f "$T/ntp.conf" "$T/daemon"
"$T/service" start
grep -q -- '-p pool.ntp.org$' "$T/daemon"
printf 'server=\n' > "$T/ntp.conf"
"$T/service" start
grep -q -- '-p pool.ntp.org$' "$T/daemon"
printf 'server=ntp.example.org\n' > "$T/ntp.conf"
"$T/service" restart
tail -n 2 "$T/daemon" | grep -q -- '^-K '
tail -n 1 "$T/daemon" | grep -q -- '-p ntp.example.org$'
"""
hook = (root / 'buildroot/board/quby/toon2/rootfs-overlay/usr/share/udhcpc/default.script.d/toon-time').read_text()
hook = hook.replace('/mnt/data/toon-os/config/ntp.conf', '$T/ntp.conf')
hook = hook.replace('[ "$1" = bound ]', 'date() { echo 1970; }\nntp_stub() { printf "%s\\n" "$*" >> "$T/dhcp"; }\n[ "$1" = bound ]')
hook = hook.replace('/usr/sbin/ntpd', 'ntp_stub')
script += "cat > \"$T/hook\" <<'HOOK'\n" + hook + '\nHOOK\n'
script += r"""
rm -f "$T/ntp.conf"
sh "$T/hook" bound
sleep 0.1
grep -q -- '-p pool.ntp.org$' "$T/dhcp"
printf 'server=ntp.example.org\n' > "$T/ntp.conf"
sh "$T/hook" bound
sleep 0.1
tail -n 1 "$T/dhcp" | grep -q -- '-p ntp.example.org$'
"""
script += 'echo "ok: NTP save/reset, IPv4/IPv6/hostname, invalid input, write failure, both board services and restart"\n'
if '--shell' in sys.argv:
    print(script)
else:
    subprocess.run(['busybox', 'sh'], input=script.encode(), check=True)
