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

STATUS_LABELS = {
    "blocked": "заблокирован проверками",
    "confirmation_or_action_required": "нужны подтверждения",
    "ready_for_cli_confirmation": "готово к подтверждению",
    "executor_unavailable": "действие недоступно",
    "gates_satisfied_but_executor_not_implemented": "проверки пройдены, исполнитель пока не подключён",
}
REQUIREMENT_LABELS = {
    "root_privileges": "запуск от имени root",
    "confirm_printer_model": "подтвердить физическую модель принтера",
    "confirm_linux_release": "подтвердить обнаруженную версию Linux",
    "confirm_architecture": "подтвердить архитектуру системы",
    "linux_adapter_available": "наличие автономного адаптера Linux",
    "python_runtime_compatible": "поддерживаемая версия Python",
    "service_unit_template_valid": "проверенный шаблон службы X4 Manager",
    "systemd_version_compatible": "совместимая версия systemd",
    "service_identity_available": "доступность системной учётной записи службы",
    "nginx_proxy_ready": "готовность Nginx для локального интерфейса",
    "compatibility_verified": "подтверждённая совместимость принтера и Linux",
    "confirm_install_target": "подтвердить цель установки",
    "confirm_no_existing_manager_installation": "подтвердить отсутствие другой установки Manager",
    "explicit_confirmation": "явно подтвердить выбранное действие",
    "accept_unverified_compatibility": "принять риск непроверенной совместимости",
    "healthy_manager": "работающий Manager и локальный API",
    "recognized_manager_installation": "распознанная установка Manager",
    "manager_owned_scope_verified": "проверенный список файлов Manager",
    "backup_created": "создать и проверить резервную копию",
    "factory_archive_available": "загрузить и проверить заводской архив",
    "backup_offered_or_skipped": "выбрать создание или пропуск резервной копии",
    "check_compatibility_evidence": "проверить данные о совместимости",
    "verify_linux_adapter": "проверить адаптер Linux",
}
MODE_PURPOSES = {
    "test_install": "Установить тестовую сборку на вручную подтверждённый принтер и запланированную, но ещё не проверенную версию Linux.",
    "clean_install": "Установить ядро Manager и модули/расширения, выбранные для этого выпуска.",
    "update": "Обновить работающий Manager до совместимой версии.",
    "core_recovery": "Заменить только ядро Manager, сохранив модули, расширения и данные.",
    "full_reinstall": "Сохранить резервную копию, удалить установку Manager и установить выпуск заново.",
    "remove": "Удалить распознанную установку Manager, не меняя работу принтера и Linux.",
    "printer_stack_recovery": "Восстановить заводские Klipper, Moonraker, Fluidd и файлы принтера из проверенного архива.",
    "printer_stack_check": "Сравнить файлы Klipper, Moonraker, Fluidd и связанные файлы Fluidd с заводским архивом, ничего не меняя.",
}
STEP_LABELS = {
    "preflight": "Повторно проверить состояние принтера, системы и Manager.",
    "confirm_unverified_target": "Показать модель, Linux и архитектуру; отдельно подтвердить каждое значение и принять непроверенный статус.",
    "stage_package": "Подготовить полный пакет офлайн и проверить контрольные суммы.",
    "activate_test_manager": "Установить только файлы Manager, запустить только его службу, проверить API и затем включить локальный прокси Nginx.",
    "verify_health": "Проверить службу Manager и ответ локального API.",
    "confirm_install": "Показать цель и запросить подтверждение чистой установки.",
    "activate_manager": "Установить файлы Manager, запустить его службу и включить прокси Nginx после проверки конфигурации.",
    "confirm_update": "Показать текущую и целевую версии и запросить подтверждение.",
    "stage_update": "Подготовить и проверить выпуск до остановки Manager.",
    "stop_manager": "Остановить только службу x4-manager.service.",
    "backup": "Создать и проверить резервную копию вне папок Manager.",
    "activate_update": "Обновить Manager и запустить только его службу.",
    "confirm_recovery": "Показать объём восстановления и запросить подтверждение.",
    "stage_core": "Подготовить и проверить файлы ядра.",
    "replace_core": "Заменить только ядро, сохранив модули, расширения и данные.",
    "confirm_full_reinstall": "Показать состав удаления и новую версию; запросить подтверждение.",
    "stage_release": "Подготовить и проверить полный выпуск до остановки или удаления.",
    "remove_manager": "Удалить только файлы и службу, принадлежащие Manager.",
    "install_fresh": "Установить ядро, выбранные модули и расширения как новую установку.",
    "offer_backup": "Предложить резервную копию вне папок Manager.",
    "confirm_removal": "Показать точный список файлов Manager и запросить окончательное подтверждение.",
    "backup_if_selected": "Если выбрана копия, создать и проверить её до удаления.",
    "download_and_verify": "Загрузить заводской архив и сверить размер, SHA-256 и состав файлов.",
    "confirm_factory_restore": "Показать область восстановления и запросить финальное подтверждение.",
    "backup_printer_files": "Остановить Klipper и Moonraker, затем сохранить и проверить весь /home/mks.",
    "stop_printer_services": "Остановить только Klipper и Moonraker.",
    "restore_factory_roots": "Восстановить выбранные файлы Klipper, Moonraker и Fluidd.",
    "restart_printer_services": "Перезапустить Klipper и Moonraker.",
    "confirm_factory_check": "Показать область проверки и запросить подтверждение.",
    "compare_printer_files": "Сравнить наличие, содержимое, тип, права и владельцев файлов.",
    "report_service_states": "Прочитать состояния служб Klipper и Moonraker.",
    "remove_temporary_archive": "Удалить временно скачанный заводской архив.",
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
        "printer_stack_recovery": "Восстановление Klipper, Moonraker и Fluidd",
        "printer_stack_check": "Проверка Klipper, Moonraker и Fluidd",
    }
    candidates = preview.get("candidate_modes", [])
    print("\nПредлагаемые режимы:")
    if not candidates:
        print("  Нет безопасных режимов. Требуется ручная диагностика.")
        return
    for mode in candidates:
        readiness = preview.get("mode_readiness", {}).get(mode, {})
        status = readiness.get("status", "unknown")
        print("  - {}: {}".format(names.get(mode, mode), STATUS_LABELS.get(status, status)))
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
        "printer_stack_recovery": "Восстановление Klipper, Moonraker и Fluidd",
        "printer_stack_check": "Проверка Klipper, Moonraker и Fluidd",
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
    status = readiness.get("status", "неизвестно")
    print("\nГотовность режима: {}".format(STATUS_LABELS.get(status, status)))
    blocked = readiness.get("blocked_requirements", [])
    if blocked:
        print("Что блокирует режим:")
        for requirement in blocked:
            print("  - {}".format(REQUIREMENT_LABELS.get(requirement, requirement)))
    pending = [
        item for item in readiness.get("pending_requirements", [])
        if item not in blocked
    ]
    if pending:
        print("Что ещё потребуется:")
        for requirement in pending:
            print("  - {}".format(REQUIREMENT_LABELS.get(requirement, requirement)))

    plan = preview.get("operation_plans", {}).get(mode, {})
    purpose = MODE_PURPOSES.get(mode)
    if purpose:
        print("Назначение: {}".format(purpose))
    steps = plan.get("steps", [])
    if steps:
        print("План режима:")
        for step in steps:
            if isinstance(step, dict):
                step_id = step.get("id", "")
                label = STEP_LABELS.get(step_id, step.get("summary", step_id or "шаг"))
                print("  - {}".format(label))
    print("\nЭто предварительный план; этот экран не выполняет действий.")


def _confirm_test_install(report: dict[str, Any], model: str) -> int:
    preview = report["installer_preview"]
    readiness = preview.get("mode_readiness", {}).get("test_install", {})
    if readiness.get("blocked_requirements"):
        print("\nТестовая установка заблокирована проверками системы:")
        for requirement in readiness["blocked_requirements"]:
            print("  - {}".format(REQUIREMENT_LABELS.get(requirement, requirement)))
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

    print("\nПодтверждения приняты. Этот просмотр остаётся read-only и ничего не устанавливает.")
    print("Для отдельной тестовой установки ядра используйте test_install_cli.py с проверенным пакетом.")
    print("Совместимость этим шагом не подтверждается.")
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
