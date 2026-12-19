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

core_dir=""
core_parent="$(cd -- "$source_dir/.." && pwd -P)" || exit 1
if [[ -e "$core_parent/coinpaper-core" ]]; then
    if [[ ! -d "$core_parent/coinpaper-core" || -L "$core_parent/coinpaper-core" ]]; then
        printf 'Некорректный путь репозитория Core: %s\n' "$core_parent/coinpaper-core" >&2
        exit 1
    fi
    core_dir="$(cd -- "$core_parent/coinpaper-core" && pwd -P)" || exit 1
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

helper_core_ready=0
if (( helper_ready )) && [[ -n "$core_dir" ]]; then
    if "$helper" python3 -c 'import os, sys; sys.exit(0 if os.path.isdir("/core") else 1)' \
            >/dev/null 2>&1; then
        helper_core_ready=1
    fi
fi

fallback_available=0
if [[ -x /usr/bin/bwrap ]]; then
    fallback_available=1
fi

use_fallback=0
sandbox=""
sandbox_reason=""
if (( helper_ready )); then
    if [[ -n "$core_dir" ]] && (( helper_core_ready == 0 )); then
        if (( fallback_available )); then
            use_fallback=1
            sandbox="bwrap-fallback"
            sandbox_reason="coinpaper-lite-test не предоставляет доступ к Git-объектам Core"
        else
            printf 'Штатный помощник не даёт доступ к Core, а резервный bwrap не найден.\n' >&2
            exit 1
        fi
    else
        sandbox="coinpaper-lite-test"
    fi
else
    if (( fallback_available )); then
        use_fallback=1
        sandbox="bwrap-fallback"
        sandbox_reason="coinpaper-lite-test недоступен или не запускается"
    else
        printf 'Штатный помощник недоступен, а резервный bwrap не найден.\n' >&2
        printf 'Запуск тестов без изоляции запрещён.\n' >&2
        exit 1
    fi
fi

run_fallback() {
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
    if [[ -n "$core_dir" ]]; then
        args+=(--ro-bind "$core_dir" /core)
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
        ' test "$@"
    )
    /usr/bin/bwrap "${args[@]}" </dev/null
}

run_isolated() {
    local -a prefix=(env QT_QUICK_BACKEND=software QSG_RHI_BACKEND=software)
    if [[ -n "$core_dir" ]]; then
        prefix+=(COINPAPER_CORE_REPO=/core)
    fi
    if (( use_fallback )); then
        run_fallback "${prefix[@]}" "$@"
    else
        "$helper" "${prefix[@]}" "$@"
    fi
}

if ! run_isolated python3 -c 'import PySide6' >/dev/null 2>&1; then
    printf 'Не удалось запустить изолированную среду (%s) или в ней отсутствует PySide6.\n' \
        "$sandbox" >&2
    exit 1
fi

lite_version="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' \
    "$repo_dir/coinpaper_lite/__init__.py" | head -n 1)"
core_version="$("$python_bin" -B -c \
    'import json, sys; print(json.load(open(sys.argv[1]))["tag"].lstrip("v"))' \
    "$repo_dir/core.lock" 2>/dev/null || printf 'unknown')"
commit="$(git -C "$repo_dir" rev-parse --short HEAD 2>/dev/null || printf 'unknown')"
started_at="$(date -Is)"
start_seconds="$(date +%s)"

{
    printf 'Тесты Coinpaper Lite: %s\n' "$started_at"
    printf 'Проект: %s\n' "$repo_dir"
    printf 'Coinpaper Lite %s\n' "${lite_version:-unknown}"
    printf 'Core %s\n' "$core_version"
    printf 'Commit %s\n' "$commit"
    printf 'Sandbox %s\n' "$sandbox"
    if [[ -n "$sandbox_reason" ]]; then
        printf 'Sandbox reason %s\n' "$sandbox_reason"
    fi
    printf '\n'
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
    passed=0
    failed_count=0
    error_count=0
    skipped_count=0
    skipped_details=()
    failed=()
    output=""
    module_status=0
    module_name=""
    tally_output() {
        local line status_text
        while IFS= read -r line; do
            [[ "$line" =~ ^[^[:space:]]+[[:space:]]+\(.+\)[[:space:]]+\.\.\.[[:space:]]+(.*)$ ]] || continue
            status_text="${BASH_REMATCH[1]}"
            case "$status_text" in
                ok) passed=$((passed + 1)) ;;
                FAIL) failed_count=$((failed_count + 1)) ;;
                ERROR) error_count=$((error_count + 1)) ;;
                skipped*)
                    skipped_count=$((skipped_count + 1))
                    skipped_details+=("  - $module_name.${line%% *}: ${status_text#skipped }")
                    ;;
            esac
        done <<< "$1"
    }
    for test_file in "${test_files[@]}"; do
        module="tests.$(basename -- "$test_file" .py)"
        module_name="$module"
        printf '\n=== %s ===\n' "$module" | tee -a "$log"
        output="$(run_isolated python3 -B -m unittest "$module" -v 2>&1)"
        module_status=$?
        printf '%s\n' "$output" | tee -a "$log"
        before=$((passed + failed_count + error_count + skipped_count))
        tally_output "$output"
        after=$((passed + failed_count + error_count + skipped_count))
        if (( module_status != 0 )) && (( after == before )); then
            error_count=$((error_count + 1))
        fi
        if (( module_status != 0 )); then
            failed+=("$module (код $module_status)")
        fi
    done
    total=$((passed + failed_count + error_count + skipped_count))
    if (( failed_count > 0 || error_count > 0 || status != 0 )); then
        result="FAIL"
        status=1
    elif (( skipped_count > 0 )); then
        result="INCOMPLETE"
        status=2
    else
        result="PASS"
        status=0
    fi
    duration=$(( $(date +%s) - start_seconds ))
    {
        printf '\nПродолжительность: %d с\n' "$duration"
        if (( skipped_count > 0 )); then
            printf '\nПропущено:\n'
            printf '%s\n' "${skipped_details[@]}"
        fi
        if (( ${#failed[@]} > 0 )); then
            printf '\nНе прошли:\n'
            printf '  - %s\n' "${failed[@]}"
        fi
        printf '\nTOTAL     %d\n' "$total"
        printf 'PASS      %d\n' "$passed"
        printf 'FAIL      %d\n' "$failed_count"
        printf 'ERROR     %d\n' "$error_count"
        printf 'SKIP      %d\n' "$skipped_count"
        printf '\nRESULT    %s\n' "$result"
        printf 'Код завершения: %d\n' "$status"
        printf 'Отчёт: %s\n' "$log"
    } | tee -a "$log"
fi

if [[ -t 0 && -t 1 ]]; then
    printf '\nНажмите Enter, чтобы закрыть окно... '
    read -r _
fi

exit "$status"
