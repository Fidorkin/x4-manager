#!/usr/bin/env python3
"""Interactive, read-only installer decision flow for PuTTY terminals."""

from __future__ import annotations

import argparse
from typing import Any, Optional

from host_report import collect_report, print_human
from test_install_confirmation import (
    confirmation_token,
    evaluate_test_install_confirmations,
)


MODEL_CHOICES = {
    "1": "x4-pro",
    "2": "x4-plus",
}
MODEL_LABELS = {
    "x4-pro": "Artillery Sidewinder X4 Pro",
    "x4-plus": "Artillery Sidewinder X4 Plus",
}
REASON_LABELS = {
    "diagnostic_report_incomplete": "Отчёт диагностики неполный.",
    "manual_printer_model_confirmation_missing_or_mismatched": "Модель принтера не подтверждена вручную или не совпадает с выбранной.",
    "linux_release_confirmation_missing_or_mismatched": "Версия Linux введена неверно или не подтверждена.",
    "architecture_confirmation_missing_or_mismatched": "Архитектура введена неверно или не подтверждена.",
    "unverified_compatibility_risk_not_accepted": "Риск непроверенной совместимости не принят.",
    "host_is_not_in_a_clean_standard_state": "Установка Manager уже обнаружена или состояние системы неоднозначно.",
    "target_is_not_an_unverified_planned_combination": "Эта комбинация принтера и Linux не является запланированной непроверенной целью.",
    "test_install_must_not_bypass_or_write_compatibility_evidence": "Проверка совместимости не пройдена.",
    "test_install_is_not_a_candidate_for_this_host": "Тестовая установка недоступна для этой системы.",
    "report_is_not_read_only": "Отчёт не является read-only.",
    "test_install_readiness_is_missing": "Нет данных о готовности тестовой установки.",
    "test_install_pending_requirements_are_invalid": "Список обязательных подтверждений повреждён.",
    "required_manual_confirmation_gates_are_missing": "В отчёте отсутствуют обязательные ручные подтверждения.",
    "non_confirmation_requirements_remain_pending": "Остаются непроверенные требования установки.",
    "one_or_more_host_readiness_gates_are_blocked": "Одна или несколько проверок системы заблокированы.",
    "test_install_executor_must_remain_disabled_at_confirmation_stage": "Исполнитель установки должен оставаться выключенным на этом этапе.",
    "installer_preview_must_remain_read_only": "Предварительный просмотр установщика должен оставаться read-only.",
    "typed_target_confirmation_missing_or_mismatched": "Итоговая фраза подтверждения не совпадает.",
}


def _read(prompt: str) -> Optional[str]:
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print("\nОперация отменена. Изменений не внесено.")
        return None


def _choose_model() -> Optional[str]:
    print("\nПодтвердите модель физического принтера:")
    print("  1. Artillery Sidewinder X4 Pro")
    print("  2. Artillery Sidewinder X4 Plus")
    print("  0. Выход")
    choice = _read("Выбор: ")
    if choice is None or choice == "0":
        return None
    model = MODEL_CHOICES.get(choice)
    if model is None:
        print("Неизвестный выбор. Система не изменена.")
        return None
    return model


def _show_candidate_modes(report: dict[str, Any]) -> None:
    preview = report["installer_preview"]
    names = {
        "clean_install": "Чистая установка",
        "test_install": "Тестовая установка (совместимость ещё не подтверждена)",
        "update": "Обновление",
        "core_recovery": "Восстановление ядра",
        "full_reinstall": "Полная переустановка",
        "remove": "Удаление Manager",
    }
    candidates = preview.get("candidate_modes", [])
    print("\nПредлагаемые режимы:")
    if not candidates:
        print("  Нет безопасных режимов. Требуется ручная диагностика.")
        return
    for mode in candidates:
        readiness = preview.get("mode_readiness", {}).get(mode, {})
        status = readiness.get("status", "unknown")
        print("  - {}: {}".format(names.get(mode, mode), status))
    print("Сейчас режимы показываются для диагностики; действия установки не выполняются.")


def _select_candidate_mode(report: dict[str, Any]) -> Optional[str]:
    preview = report.get("installer_preview", {})
    candidates = preview.get("candidate_modes", [])
    if not isinstance(candidates, list) or not candidates:
        return None

    names = {
        "clean_install": "Чистая установка",
        "test_install": "Тестовая установка (совместимость не подтверждена)",
        "update": "Обновление",
        "core_recovery": "Восстановление ядра",
        "full_reinstall": "Полная переустановка",
        "remove": "Удаление Manager",
    }
    available = [mode for mode in candidates if isinstance(mode, str)]
    print("\nВыберите режим для просмотра плана:")
    for index, mode in enumerate(available, 1):
        print("  {}. {}".format(index, names.get(mode, mode)))
    print("  0. Выход")
    answer = _read("Выбор: ")
    if answer is None or answer == "0":
        return None
    try:
        selected = int(answer) - 1
    except ValueError:
        print("Неверный выбор. Система не изменена.")
        return None
    if selected < 0 or selected >= len(available):
        print("Неверный выбор. Система не изменена.")
        return None
    return available[selected]


def _show_mode_plan(report: dict[str, Any], mode: str) -> None:
    preview = report.get("installer_preview", {})
    readiness = preview.get("mode_readiness", {}).get(mode, {})
    print("\nГотовность режима: {}".format(readiness.get("status", "неизвестно")))
    blocked = readiness.get("blocked_requirements", [])
    if blocked:
        print("Блокирующие проверки:")
        for requirement in blocked:
            print("  - {}".format(requirement))

    plan = preview.get("operation_plans", {}).get(mode, {})
    steps = plan.get("steps", [])
    if steps:
        print("План режима:")
        for step in steps:
            if isinstance(step, dict):
                print("  - {}".format(step.get("summary", step.get("id", "шаг"))))
    print("\nИсполнитель этого режима ещё не подключён. Изменений не внесено.")


def _confirm_test_install(report: dict[str, Any], model: str) -> int:
    preview = report["installer_preview"]
    readiness = preview.get("mode_readiness", {}).get("test_install", {})
    if readiness.get("blocked_requirements"):
        print("\nТестовая установка заблокирована проверками системы:")
        for requirement in readiness["blocked_requirements"]:
            print("  - {}".format(requirement))
        print("Ничего не установлено и не изменено.")
        return 2

    system = report["system"]
    compatibility = report["compatibility_preview"]
    linux = compatibility["linux"]
    if not all(isinstance(value, str) and value for value in (
            system.get("os_id"), system.get("os_version_id"),
            linux.get("base_release"), system.get("architecture"))):
        print("\nНельзя сформировать точную цель подтверждения. Изменений не внесено.")
        return 2
    linux_label = "{} {} (Debian base {})".format(
        system["os_id"], system["os_version_id"], linux["base_release"]
    )
    architecture = system["architecture"]
    expected_token = confirmation_token(
        model,
        system["os_id"],
        system["os_version_id"],
        linux["base_release"],
        architecture,
    )
    if expected_token is None:
        print("\nНельзя сформировать фразу для подтверждения этой цели. Изменений не внесено.")
        return 2

    print("\nПодтвердите цель тестовой установки:")
    print("  Принтер: {}".format(MODEL_LABELS[model]))
    print("  Linux: {}".format(linux_label))
    print("  Архитектура: {}".format(architecture))
    print("Совместимость не проверена. Эта установка не подтвердит её автоматически.")

    confirmed_model = _read("Для подтверждения модели введите {}: ".format(model))
    if confirmed_model is None:
        return 1
    confirmed_linux = _read("Для подтверждения Linux введите точно [{}]: ".format(linux_label))
    if confirmed_linux is None:
        return 1
    confirmed_architecture = _read(
        "Для подтверждения архитектуры введите точно [{}]: ".format(architecture)
    )
    if confirmed_architecture is None:
        return 1
    risk = _read("Чтобы принять риск непроверенной совместимости, введите UNVERIFIED: ")
    if risk is None:
        return 1
    typed_token = _read("Введите фразу цели точно:\n{}\n> ".format(expected_token))
    if typed_token is None:
        return 1

    result = evaluate_test_install_confirmations(
        report,
        confirmed_model=confirmed_model,
        confirmed_linux_release=confirmed_linux,
        confirmed_architecture=confirmed_architecture,
        accept_unverified_risk=(risk == "UNVERIFIED"),
        typed_confirmation=typed_token,
    )
    if result["state"] != "confirmations_validated":
        print("\nПодтверждения не приняты:")
        for reason in result["reasons"]:
            print("  - {}".format(REASON_LABELS.get(reason, reason)))
        print("Ничего не установлено и не изменено.")
        return 2

    print("\nПодтверждения приняты, но исполнитель установки ещё не реализован.")
    print("Установка не запускалась; файлы, службы и совместимость не изменены.")
    return 0


def run() -> int:
    model = _choose_model()
    if model is None:
        return 1
    return _run_for_confirmed_model(model)


def _run_for_confirmed_model(model: str) -> int:
    try:
        report = collect_report(model_confirmation=model)
    except Exception:
        print("Не удалось собрать диагностику. Система не изменена.")
        return 2
    print_human(report)
    _show_candidate_modes(report)
    selected_mode = _select_candidate_mode(report)
    if selected_mode is None:
        return 0
    _show_mode_plan(report, selected_mode)
    if selected_mode != "test_install":
        return 0
    choice = _read("\nПроверить подтверждения цели тестовой установки? [да/нет]: ")
    if choice is None or choice.lower() not in {"да", "д", "yes", "y"}:
        print("Выход без изменений.")
        return 0
    return _confirm_test_install(report, model)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print a read-only JSON report")
    parser.add_argument("--model", choices=tuple(MODEL_CHOICES.values()), help="manually confirmed printer model")
    args = parser.parse_args()
    if args.json:
        if not args.model:
            parser.error("--json requires --model")
        try:
            from json import dumps
            print(dumps(collect_report(model_confirmation=args.model), ensure_ascii=False, indent=2))
        except Exception:
            parser.error("diagnostic report could not be collected")
        return 0
    if args.model:
        # A supplied model is manually confirmed; the user still selects a
        # candidate mode and confirms any test-install target separately.
        return _run_for_confirmed_model(args.model)
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
