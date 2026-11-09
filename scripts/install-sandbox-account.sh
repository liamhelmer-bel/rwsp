#!/bin/sh
# Reviewed local setup only. No model/service run, sudoers edit, or account reuse.
set -eu
[ "$#" -eq 0 ] || { echo 'No arguments accepted' >&2; exit 1; }
[ "$(/usr/bin/id -u)" -eq 0 ] || { echo 'Run the reviewed installer as root' >&2; exit 1; }
fail() { echo "$1" >&2; exit 1; }
existing_group=$(/usr/bin/getent group rwsp-sandbox || true)
existing_gid=$(/usr/bin/getent group 975 || true)
if [ -z "$existing_group" ]; then
    [ -z "$existing_gid" ] || fail 'GID975 already belongs to another group'
    /usr/sbin/groupadd --system --gid 975 rwsp-sandbox
fi
[ "$(/usr/bin/getent group rwsp-sandbox)" = 'rwsp-sandbox:x:975:' ] || fail 'Dedicated group identity/membership mismatch'
existing_user=$(/usr/bin/getent passwd rwsp-sandbox || true)
existing_uid=$(/usr/bin/getent passwd 975 || true)
if [ -z "$existing_user" ]; then
    [ -z "$existing_uid" ] || fail 'UID975 already belongs to another account'
    /usr/sbin/useradd --system --uid 975 --gid 975 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin --password '!' rwsp-sandbox
fi
[ "$(/usr/bin/id -u rwsp-sandbox)" = 975 ] || fail 'Dedicated UID mismatch'
[ "$(/usr/bin/id -g rwsp-sandbox)" = 975 ] || fail 'Dedicated primary GID mismatch'
[ "$(/usr/bin/id -G rwsp-sandbox)" = 975 ] || fail 'Dedicated account has extra groups'
record=$(/usr/bin/getent passwd rwsp-sandbox)
[ "$(echo "$record" | /usr/bin/cut -d: -f6)" = /nonexistent ] || fail 'Dedicated home mismatch'
[ "$(echo "$record" | /usr/bin/cut -d: -f7)" = /usr/sbin/nologin ] || fail 'Dedicated login shell mismatch'
[ "$(/usr/bin/passwd -S rwsp-sandbox | /usr/bin/cut -d' ' -f2)" = L ] || fail 'Dedicated password is not locked'
# A sudo -l exit code alone does not distinguish denial on every sudo build.
# Accept only the exact localized denial, never any grant or unknown/error text.
sudo_status=0
sudo_policy=$(LC_ALL=C /usr/bin/sudo -n -l -U rwsp-sandbox 2>&1) || sudo_status=$?
[ "$sudo_status" -eq 0 ] || [ "$sudo_status" -eq 1 ] || fail 'Cannot inspect dedicated sudo policy'
expected_denial="User rwsp-sandbox is not allowed to run sudo on $(/usr/bin/hostname)."
[ "$sudo_policy" = "$expected_denial" ] || fail 'Dedicated sudo policy is granted or indeterminate'
# Other users must not share its primary gid, even without group-member entries.
others=$(/usr/bin/getent passwd | /usr/bin/awk -F: '$4 == 975 && $1 != "rwsp-sandbox" {print $1}')
[ -z "$others" ] || fail 'Dedicated primary group is shared'
echo 'rwsp-sandbox account verified: uid975 gid975, no shared groups/login/password/sudo'
