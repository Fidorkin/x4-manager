#!/usr/bin/env python3
"""PuTTY installer for Manager lifecycle and guarded printer-software actions."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any, Optional

from core_package_validator import validate_package
from host_report import collect_report
from installer_cli import STATUS_LABELS
from install_preflight import _verify_installer_sources
from installer_lifecycle import full_reinstall, recover_core, remove_manager
from printer_data import SECTIONS, collect_printer_data
from printer_stack_recovery import (
    PrinterStackRecoveryError,
    check_printer_stack,
    inspect_factory_archive,
    recover_printer_stack,
)
from terminal_menu import select_menu
from test_install_cli import run as run_test_install


MODEL_LABELS = {
    "x4-pro": "Artillery Sidewinder X4 Pro",
    "x4-plus": "Artillery Sidewinder X4 Plus",
}
MODE_LABELS = {
    "test_install": "Чистая тестовая установка ядра",
    "core_recovery": "Восстановление ядра с сохранением данных",
    "full_reinstall": "Полная переустановка с резервной копией",
    "printer_stack_recovery": "Восстановление Klipper, Moonraker, Fluidd и файлов Fluidd",
    "printer_stack_check": "Проверка соответствия Klipper, Moonraker и Fluidd заводскому архиву",
    "remove": "Полное удаление X4 Manager",
}
FINAL_CONFIRMATIONS = {
    "core_recovery": "RECOVER X4 MANAGER CORE",
    "full_reinstall": "REINSTALL X4 MANAGER COMPLETELY",
    "remove": "REMOVE X4 MANAGER COMPLETELY",
}
def _read(prompt: str) -> Optional[str]:
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print("\nОперация отменена.")
        return None


def _choose_model() -> Optional[str]:
    return select_menu(
        "Подтвердите модель физического принтера",
        [
            ("Artillery Sidewinder X4 Pro", "x4-pro"),
            ("Artillery Sidewinder X4 Plus", "x4-plus"),
            ("Выход", None),
        ],
        "Выбирайте модель самого принтера; сведения платы сами по себе её не подтверждают.",
    )


def _validate_payload(archive: Path) -> dict[str, Any]:
    package = validate_package(archive, include_source_checksums=True)
    checksums = package.pop("_source_checksums", {})
    _verify_installer_sources(checksums, package)
    return package


def _available_modes(report: dict[str, Any]) -> list[str]:
    preview = report.get("installer_preview", {})
    candidates = preview.get("candidate_modes", [])
    return [mode for mode in candidates if mode in MODE_LABELS]


def _choose_mode(report: dict[str, Any]) -> Optional[str]:
    available = _available_modes(report)
    if not available:
        print("\nНет безопасных режимов для этого состояния. Система не изменена.")
        for reason in report.get("installer_preview", {}).get("reasons", []):
            print("  - {}".format(reason))
        return None
    choices = []
    for mode in available:
        readiness = report.get("installer_preview", {}).get("mode_readiness", {}).get(mode, {})
        status = STATUS_LABELS.get(readiness.get("status"), "статус неизвестен")
        choices.append(("{}  [{}]".format(MODE_LABELS[mode], status), mode))
    return select_menu(
        "Выберите действие",
        choices,
        "Только перечисленные действия подходят к обнаруженному состоянию принтера.",
    )


def _readiness_blockers(report: dict[str, Any], mode: str) -> list[str]:
    readiness = report.get("installer_preview", {}).get("mode_readiness", {}).get(mode, {})
    blocked = readiness.get("blocked_requirements", [])
    if not isinstance(blocked, list):
        return ["invalid_readiness_record"]
    if mode in {"core_recovery", "full_reinstall"}:
        compatibility = report.get("compatibility_preview", {})
        if (compatibility.get("status") == "planned_not_verified"
                and compatibility.get("compatibility_verified") is False):
            return [item for item in blocked if item != "compatibility_verified"]
    return list(blocked)


def _confirm_unverified_target(report: dict[str, Any], model: str) -> bool:
    system = report.get("system", {})
    compatibility = report.get("compatibility_preview", {})
    if compatibility.get("compatibility_verified") is True:
        return True
    linux = compatibility.get("linux", {})
    os_id = system.get("os_id")
    os_version = system.get("os_version_id")
    base_release = linux.get("base_release")
    architecture = system.get("architecture")
    if (compatibility.get("status") != "planned_not_verified"
            or compatibility.get("compatibility_verified") is not False
            or not all(isinstance(value, str) and value for value in (
                os_id, os_version, base_release, architecture))):
        print("Совместимость этой цели нельзя подтвердить как запланированную непроверенную.")
        return False
    label = "{} {} (Debian base {})".format(os_id, os_version, base_release)
    print("\nЦель: {} / {} / {}".format(MODEL_LABELS[model], label, architecture))
    print("Совместимость не подтверждена испытаниями. Операция не добавит запись о совместимости.")
    confirmed_model = _read("Введите модель [{}]: ".format(model))
    confirmed_linux = _read("Введите Linux точно [{}]: ".format(label))
    confirmed_arch = _read("Введите архитектуру точно [{}]: ".format(architecture))
    risk = _read("Для принятия риска введите UNVERIFIED: ")
    if None in (confirmed_model, confirmed_linux, confirmed_arch, risk):
        return False
    return (
        confirmed_model == model
        and confirmed_linux == label
        and confirmed_arch == architecture
        and risk == "UNVERIFIED"
    )


def _show_owned_scope(report: dict[str, Any]) -> None:
    ownership = report.get("manager_ownership", {})
    print("\nОбласть установки X4 Manager, подтверждённая манифестом:")
    for entry in ownership.get("owned_paths", []):
        if isinstance(entry, dict):
            print("  - {} ({}, {})".format(
                entry.get("path"), entry.get("kind"), entry.get("state")
            ))
    print("Резервная копия хранится отдельно: /var/backups/x4-manager")


def _confirm_action(report: dict[str, Any], mode: str) -> tuple[bool, bool]:
    """Return (confirmed, create_backup)."""
    readiness = report.get("installer_preview", {}).get("mode_readiness", {}).get(mode, {})
    blocked = _readiness_blockers(report, mode)
    if blocked:
        print("\nОперация заблокирована проверками:")
        for requirement in blocked:
            print("  - {}".format(requirement))
        return False, False
    if mode in {"core_recovery", "full_reinstall"}:
        if not _confirm_unverified_target(report, report["printer_model"]["value"]):
            print("Подтверждения цели не приняты. Изменений не внесено.")
            return False, False
    create_backup = True
    if mode == "remove":
        _show_owned_scope(report)
        answer = _read("Создать резервную копию перед удалением? [Д/н]: ")
        if answer is None:
            return False, False
        create_backup = answer.lower() not in {"н", "нет", "n", "no"}
        if not create_backup:
            skip = _read("Для удаления без копии введите WITHOUT BACKUP: ")
            if skip != "WITHOUT BACKUP":
                print("Пропуск копии не подтверждён. Удаление отменено.")
                return False, False
    else:
        _show_owned_scope(report)
        if mode == "core_recovery":
            print("Будет заменено только ядро; данные и установленные дополнения сохранятся.")
        else:
            print("Будет создана проверенная резервная копия, затем данные Manager будут очищены.")
            print("После переустановки модулей и расширений не будет: они пока не входят в пакет.")
    expected = FINAL_CONFIRMATIONS[mode]
    print("\nВыбранное действие: {}".format(MODE_LABELS[mode]))
    final = _read("Для продолжения введите точно [{}]: ".format(expected))
    if final != expected:
        print("Финальное подтверждение не совпало. Изменений не внесено.")
        return False, create_backup
    return True, create_backup


def _confirm_printer_stack_recovery(report: dict[str, Any], model: str) -> bool:
    blocked = _readiness_blockers(report, "printer_stack_recovery")
    if blocked:
        print("\nВосстановление принтерных файлов заблокировано проверками:")
        for requirement in blocked:
            print("  - {}".format(requirement))
        return False
    if not _confirm_unverified_target(report, model):
        print("Подтверждения модели и Linux не приняты. Изменений не внесено.")
        return False
    archive = inspect_factory_archive(model)
    if archive.get("state") != "available":
        print("Для этой модели нет закреплённого заводского архива. Изменений не внесено.")
        return False
    print("\nВосстановление затронет только файловые каталоги Klipper/Fluidd под /home/mks:")
    for path in ("klipper", "klippy-env", "klipper_config", "klipper_logs",
                 "moonraker", "moonraker-env", "fluidd", "printer_data", "gcode_files"):
        print("  - /home/mks/{}".format(path))
    print("Перед остановкой служб создаётся проверенная полная копия /home/mks:")
    print("  /var/backups/x4-printer-stack")
    print("Заводские файлы перезапишут совпадающие пути. Файлы, которых нет в архиве, останутся.")
    print("Linux, разделы eMMC и прошивка платы не перепрошиваются. Требуется интернет для загрузки архива.")
    print("Размер архива: {} МБ; контрольная сумма SHA-256 закреплена в установщике.".format(
        round(archive["size"] / (1024 * 1024), 1)
    ))
    expected = "RECOVER X4 PRINTER SOFTWARE"
    final = _read("Для продолжения введите точно [{}]: ".format(expected))
    if final != expected:
        print("Финальное подтверждение не совпало. Изменений не внесено.")
        return False
    return True


def _confirm_printer_stack_check(report: dict[str, Any], model: str) -> bool:
    blocked = _readiness_blockers(report, "printer_stack_check")
    if blocked:
        print("\nПроверка принтерных файлов заблокирована проверками:")
        for requirement in blocked:
            print("  - {}".format(requirement))
        return False
    if not _confirm_unverified_target(report, model):
        print("Подтверждения модели и Linux не приняты. Изменений не внесено.")
        return False
    archive = inspect_factory_archive(model)
    if archive.get("state") != "available":
        print("Для этой модели нет закреплённого заводского архива. Изменений не внесено.")
        return False
    print("\nБудут сравнены файлы Klipper, Moonraker, Fluidd, конфигурации, журналов и G-code в /home/mks.")
    print("Проверка сверяет наличие файлов, содержимое, тип, права и владельца с заводским архивом.")
    print("Пользовательские G-code, журналы и настройки могут отличаться от заводских; проверка лишь покажет эти отличия.")
    print("Она не меняет принтерные файлы или службы. Архив временно скачается ({} МБ) и удалится после проверки.".format(
        round(archive["size"] / (1024 * 1024), 1)
    ))
    print("Если найдутся различия, можно отдельно запустить режим восстановления с резервной копией.")
    expected = "CHECK X4 PRINTER SOFTWARE"
    final = _read("Для запуска проверки введите точно [{}]: ".format(expected))
    if final != expected:
        print("Подтверждение не совпало. Проверка не запущена.")
        return False
    return True


def _print_printer_data(section: str, model: Optional[str]) -> int:
    report = collect_printer_data(section, model)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def _choose_data_section() -> Optional[str]:
    return select_menu(
        "Сбор данных и статистика",
        [
            ("Система и устройства", "system"),
            ("Состояние Klipper и Moonraker", "printer"),
            ("Итоги печати из истории Moonraker", "statistics"),
            ("Полный отчёт", "all"),
            ("Назад", None),
        ],
        "Разовый локальный снимок. Результат выводится в терминал в формате JSON.",
    )


def run(archive: Path, model: Optional[str] = None) -> int:
    while True:
        category = select_menu(
            "Выберите категорию",
            [
                ("Установка и обслуживание", "maintenance"),
                ("Сбор данных и статистика", "collection"),
                ("Выход", None),
            ],
        )
        if category is None:
            return 0
        if category == "maintenance":
            break
        section = _choose_data_section()
        if section is not None:
            return _print_printer_data(section, model)
    if os.geteuid() != 0:
        print("Запустите установщик через sudo; до подтверждений система не меняется.")
        return 2
    selected_model = model or _choose_model()
    if selected_model not in MODEL_LABELS:
        print("Модель не выбрана. Изменений не внесено.")
        return 1
    try:
        package = _validate_payload(archive)
        report = collect_report(model_confirmation=selected_model)
    except Exception as error:
        print("Предварительная проверка не пройдена: {}".format(error))
        print("Файлы и службы не изменены.")
        return 2
    system = report["system"]
    print("\n{}".format(MODEL_LABELS[selected_model]))
    print("Linux: {} ({})".format(system.get("os_name") or system.get("os_id") or "не определён",
                                  system.get("architecture") or "архитектура не определена"))
    print("Пакет: {} {}".format(package.get("core_version"), package.get("source_revision")))
    mode = _choose_mode(report)
    if mode is None:
        return 0
    if mode == "test_install":
        return run_test_install(archive, selected_model)
    if mode == "printer_stack_recovery":
        if not _confirm_printer_stack_recovery(report, selected_model):
            return 1
        try:
            result = recover_printer_stack(selected_model)
        except Exception as error:
            print("\nВосстановление не завершено: {}".format(error))
            print("Стадия остановки, статус резервной копии и её путь указаны в сообщении выше.")
            print("Linux и eMMC не перепрошивались.")
            return 2
        print("\nВосстановление завершено:")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if mode == "printer_stack_check":
        if not _confirm_printer_stack_check(report, selected_model):
            return 1
        print("\nЗагружаю архив и сравниваю файлы; принтерные службы не останавливаются...")
        try:
            result = check_printer_stack(selected_model)
        except Exception as error:
            print("\nПроверка не завершена: {}".format(error))
            print("Файлы принтера, службы, Linux и eMMC не изменены.")
            return 2
        print("\nРезультат сравнения с заводским состоянием:")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if result.get("factory_match"):
            print("\nВыбранные файлы совпадают с заводским архивом; Klipper и Moonraker работают.")
        else:
            print("\nОбнаружены отличия или неработающая служба. Для возврата к заводским файлам выберите отдельный режим восстановления.")
        print("Проверка не изменяла файлы и службы принтера.")
        return 0
    if mode not in {"core_recovery", "full_reinstall", "remove"}:
        print("Этот режим пока недоступен. Изменений не внесено.")
        return 2
    confirmed, create_backup = _confirm_action(report, mode)
    if not confirmed:
        return 1
    try:
        if mode == "core_recovery":
            result = recover_core(archive, selected_model)
        elif mode == "full_reinstall":
            result = full_reinstall(archive, selected_model)
        else:
            result = remove_manager(selected_model, create_backup)
    except Exception as error:
        print("\nОперация не завершена: {}".format(error))
        return 2
    print("\nОперация завершена:")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?",
                        help="validated offline core package with adjacent .sha256 sidecar")
    parser.add_argument("--model", choices=tuple(MODEL_LABELS),
                        help="skip model menu only when the physical printer is confirmed")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="print the read-only diagnostic report")
    output.add_argument("--collect-data", choices=(*SECTIONS, "all"),
                        help="print a local printer snapshot as JSON without sudo or a payload")
    args = parser.parse_args()
    if args.collect_data:
        return _print_printer_data(args.collect_data, args.model)
    if args.archive is None:
        parser.error("archive is required for the installer or --json")
    if args.json:
        if not args.model:
            parser.error("--json requires --model")
        try:
            print(json.dumps(collect_report(model_confirmation=args.model), ensure_ascii=False, indent=2))
        except Exception as error:
            parser.error("diagnostic report could not be collected: {}".format(error))
        return 0
    return run(args.archive, args.model)


if __name__ == "__main__":
    raise SystemExit(main())
