#!/bin/sh
# Reset X4 Manager on a test printer.
set -eu

if [ "$(id -u)" -ne 0 ] || { [ "$#" -ne 0 ] && [ "$#" -ne 2 ]; }; then
    echo "Usage: sudo sh reset_test_installation.sh [interface LAN_CIDR]" >&2
    exit 2
fi

cd /
for service in x4-manager-home.service x4-manager.service; do
    if systemctl cat "$service" >/dev/null 2>&1; then
        systemctl disable --now "$service"
    fi
    rm -f -- "/etc/systemd/system/$service" "/etc/systemd/system/multi-user.target.wants/$service"
done
systemctl daemon-reload
# A foreground launch may still be running outside systemd.
pkill -TERM -u mks -f '^(/usr/bin/)?python3(\.[0-9]+)?( -B)? /home/mks/x4-manager/app/core/api_server\.py([[:space:]]|$)' || [ "$?" -eq 1 ]

proxy=/etc/nginx/conf.d/x4-manager.conf
if [ -e "$proxy" ] || [ -L "$proxy" ]; then
    rm -f -- "$proxy"
    if systemctl is-active --quiet nginx.service; then
        nginx -t
        systemctl reload nginx.service
    fi
fi

if [ "$#" -eq 2 ] && command -v ufw >/dev/null 2>&1; then
    if ! ufw --force delete allow in on "$1" from "$2" to any port 8088 proto tcp; then
        echo "Check sudo ufw status numbered if the Manager rule is still present." >&2
    fi
fi

rm -rf --one-file-system -- /home/mks/x4-manager /opt/x4-manager /var/lib/x4-manager \
    /var/cache/x4-manager /var/backups/x4-manager

find /home/mks -xdev \
    \( -type d \( -name 'x4-manager-test-kit*' -o -name 'x4-manager-test-install-kit-*' \
        -o -name '.x4-manager-removal.*' \) \
    -o -type f \( -name 'x4-manager-test-install-kit-*.tar.gz' -o -name 'x4-manager-test-install-kit-*.tar.gz.sha256' \
        -o -name 'x4-manager-core-*.tar.gz' -o -name 'x4-manager-core-*.tar.gz.sha256' \) \) \
    -prune -exec rm -rf --one-file-system -- {} +

printf '%s\n' 'X4 Manager test installation removed.'
