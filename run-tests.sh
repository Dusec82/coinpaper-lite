#!/usr/bin/env bash
# Run the complete isolated test suite and save a readable report.
set -uo pipefail

repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)" || exit 1
log="$repo_dir/test-report.log"

# The checkout normally lives in <home>/Work/coinpaper-lite. Deriving <home>
# from the script location keeps the helper working from mounted images too.
checkout_home="$(cd -- "$repo_dir/../.." && pwd -P)" || exit 1
helper="$checkout_home/.local/bin/coinpaper-lite-test"
source_dir="$checkout_home/Work/coinpaper-lite"

if [[ ! -x "$helper" || ! -d "$source_dir" || -L "$source_dir" ||
      "$(cd -- "$source_dir" && pwd -P)" != "$repo_dir" ]]; then
    printf 'Не найдена изолированная среда тестов: %s\n' "$helper" >&2
    printf 'Ожидается проект в %s\n' "$source_dir" >&2
    exit 1
fi

python_bin="/usr/bin/python3"
[[ -x "$python_bin" ]] || python_bin="$(command -v python3 || true)"
if [[ -z "$python_bin" ]] || ! "$python_bin" -c 'import PySide6' >/dev/null 2>&1; then
    printf 'Не найден PySide6 в системном Python (%s).\n' "${python_bin:-python3}" >&2
    printf 'Изолированные тесты не используют сеть и не ставят PySide6 через pip.\n' >&2
    printf 'Запустите тесты в окружении с установленным PySide6.\n' >&2
    exit 1
fi

export HOME="$checkout_home"

# The installed helper hardcodes /lib64 -> usr/lib, which only matches layouts
# where the dynamic loader lives in /usr/lib (for example Arch). On merged-usr
# systems with /lib64 -> usr/lib64 (Debian, Ubuntu) that makes execvp fail with
# ENOENT. Keep using the helper when it works, otherwise mirror the host's
# /bin, /lib and /lib64 entries into the same sandbox.
helper_ready=0
if "$helper" true >/dev/null 2>&1; then
    helper_ready=1
fi

run_isolated() {
    if (( helper_ready )); then
        "$helper" env QT_QUICK_BACKEND=software QSG_RHI_BACKEND=software "$@"
        return
    fi
    if [[ ! -x /usr/bin/bwrap ]]; then
        printf 'Не найден /usr/bin/bwrap для изолированного запуска\n' >&2
        return 1
    fi
    local bash_bin
    bash_bin="$(command -v bash)" || return 1
    local -a args=(
        --unshare-all --die-with-parent --new-session --cap-drop ALL
        --clearenv --setenv PATH /usr/bin --setenv HOME /tmp/home
        --setenv LANG C.UTF-8 --setenv QT_QPA_PLATFORM offscreen
        --setenv XDG_RUNTIME_DIR /tmp/runtime
        --ro-bind /usr /usr
    )
    local name target
    for name in /bin /lib /lib64; do
        if [[ -L "$name" ]]; then
            target="$(readlink "$name")" || return 1
            args+=(--symlink "$target" "$name")
        elif [[ -d "$name" ]]; then
            args+=(--ro-bind "$name" "$name")
        fi
    done
    if [[ -f /etc/ld.so.cache ]]; then
        args+=(--ro-bind /etc/ld.so.cache /etc/ld.so.cache)
    fi
    if [[ -e /etc/fonts ]]; then
        args+=(--ro-bind /etc/fonts /etc/fonts)
    fi
    if [[ -e /etc/localtime ]]; then
        args+=(--ro-bind /etc/localtime /etc/localtime)
    fi
    args+=(
        --ro-bind "$source_dir" /src --dev /dev --proc /proc --tmpfs /tmp
        --chdir /tmp
        -- "$bash_bin" -euc '
            umask 077
            mkdir home runtime lite
            shopt -s dotglob
            for item in /src/*; do
                [[ "$item" == /src/.git ]] || cp -a -- "$item" lite/
            done
            cd lite
            exec "$@"
        ' test env QT_QUICK_BACKEND=software QSG_RHI_BACKEND=software "$@"
    )
    /usr/bin/bwrap "${args[@]}" </dev/null
}

{
    printf 'Тесты Coinpaper Lite: %s\n' "$(date -Is)"
    printf 'Проект: %s\n' "$repo_dir"
    printf 'Изоляция: %s\n\n' "$helper"
} | tee "$log"

status=0
if (( $# )); then
    run_isolated "$@" 2>&1 | tee -a "$log"
    status=${PIPESTATUS[0]}
else
    shopt -s nullglob
    test_files=("$repo_dir"/tests/test_*.py)
    if (( ${#test_files[@]} == 0 )); then
        printf 'Тестовые модули не найдены в %s/tests\n' "$repo_dir" | tee -a "$log"
        status=1
    fi
    failed=()
    for test_file in "${test_files[@]}"; do
        module="tests.$(basename -- "$test_file" .py)"
        printf '\n=== %s ===\n' "$module" | tee -a "$log"
        run_isolated python3 -B -m unittest "$module" -v 2>&1 | tee -a "$log"
        module_status=${PIPESTATUS[0]}
        if (( module_status != 0 )); then
            failed+=("$module (код $module_status)")
            status=1
        fi
    done
    if (( ${#failed[@]} )); then
        printf '\nНе прошли:\n' | tee -a "$log"
        printf '  - %s\n' "${failed[@]}" | tee -a "$log"
    fi
fi

printf '\nКод завершения: %d\nОтчёт: %s\n' "$status" "$log" | tee -a "$log"

if [[ -t 0 && -t 1 ]]; then
    printf '\nНажмите Enter, чтобы закрыть окно... '
    read -r _
fi

exit "$status"
