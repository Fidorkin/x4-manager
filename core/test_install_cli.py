#!/usr/bin/env python3
"""PuTTY-friendly interactive test installer for X4 Manager core."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Optional

from host_report import collect_report, print_human
from install_preflight import collect_install_preflight
from console_progress import report_step
from test_install_confirmation import confirmation_token, evaluate_test_install_confirmations
from test_install_executor import FINAL_CONFIRMATION, TestInstallError, execute_test_install


MODEL_LABELS = {
    "x4-pro": "Artillery Sidewinder X4 Pro",
    "x4-plus": "Artillery Sidewinder X4 Plus",
}


def _read(prompt: str) -> Optional[str]:
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print("\nОперация отменена.")
        return None


def _choose_model() -> Optional[str]:
    print("Подтвердите модель физического принтера:")
    print("  1. Artillery Sidewinder X4 Pro")
    print("  2. Artillery Sidewinder X4 Plus")
    print("  0. Выход")
    answer = _read("Выбор: ")
    return {"1": "x4-pro", "2": "x4-plus"}.get(answer or "")


def _print_blockers(preflight: dict) -> None:
    for reason in preflight.get("reasons", []):
        print("Блокировка: {}".format(reason))
    if preflight.get("package_error"):
        print("Проблема пакета: {}".format(preflight["package_error"]))
    readiness = preflight.get("readiness", {})
    for reason in readiness.get("blocked_requirements", []):
        print("Не пройдена проверка хоста: {}".format(reason))


def run(archive: Path, model: Optional[str] = None) -> int:
    if os.geteuid() != 0:
        print("Запустите команду через sudo; до подтверждений система не меняется.")
        return 2
    selected_model = model or _choose_model()
    if selected_model not in MODEL_LABELS:
        print("Модель не выбрана. Изменений не внесено.")
        return 1

    try:
        report = collect_report(model_confirmation=selected_model)
        print_human(report)
        preflight = collect_install_preflight(archive, selected_model)
    except Exception as error:
        print("Не удалось собрать предварительную проверку: {}".format(error))
        print("Изменений не внесено.")
        return 2

    if preflight.get("state") != "ready_for_manual_confirmation":
        print("\nУстановка заблокирована:")
        _print_blockers(preflight)
        print("Файлы и службы не изменены.")
        return 2

    system = report["system"]
    linux = report["compatibility_preview"].get("linux", {})
    base_release = linux.get("base_release")
    architecture = system.get("architecture")
    if not all(isinstance(value, str) and value for value in (
            system.get("os_id"), system.get("os_version_id"), base_release, architecture)):
        print("Нельзя сформировать точную цель подтверждения. Изменений не внесено.")
        return 2
    linux_label = "{} {} (Debian base {})".format(
        system["os_id"], system["os_version_id"], base_release
    )
    token = confirmation_token(
        selected_model, system["os_id"], system["os_version_id"], base_release, architecture
    )
    if token is None:
        print("Для этой системы нельзя сформировать безопасную фразу подтверждения.")
        return 2

    print("\nБудет установлено только ядро X4 Manager.")
    print("Принтер: {}".format(MODEL_LABELS[selected_model]))
    print("Linux: {}".format(linux_label))
    print("Архитектура: {}".format(architecture))
    print("Совместимость не подтверждена; это не является доказательством совместимости.")
    print("Изменятся только /opt/x4-manager, /var/lib/x4-manager,")
    print("/etc/systemd/system/x4-manager.service и /etc/nginx/conf.d/x4-manager.conf.")
    print("Модули, расширения, прошивка и конфигурация принтера не устанавливаются и не меняются.")

    confirmed_model = _read("Введите модель [{}]: ".format(selected_model))
    if confirmed_model is None:
        print("Операция отменена. Изменений не внесено.")
        return 1
    confirmed_linux = _read("Введите Linux точно [{}]: ".format(linux_label))
    if confirmed_linux is None:
        print("Операция отменена. Изменений не внесено.")
        return 1
    confirmed_architecture = _read("Введите архитектуру точно [{}]: ".format(architecture))
    if confirmed_architecture is None:
        print("Операция отменена. Изменений не внесено.")
        return 1
    risk = _read("Чтобы принять непроверенную совместимость, введите UNVERIFIED: ")
    if risk is None:
        print("Операция отменена. Изменений не внесено.")
        return 1
    typed_token = _read("Введите цель точно:\n{}\n> ".format(token))
    if typed_token is None:
        print("Операция отменена. Изменений не внесено.")
        return 1

    accepted = evaluate_test_install_confirmations(
        report,
        confirmed_model=confirmed_model or "",
        confirmed_linux_release=confirmed_linux or "",
        confirmed_architecture=confirmed_architecture or "",
        accept_unverified_risk=(risk == "UNVERIFIED"),
        typed_confirmation=typed_token or "",
    )
    if accepted.get("state") != "confirmations_validated":
        print("Подтверждения не приняты:")
        for reason in accepted.get("reasons", []):
            print("  - {}".format(reason))
        print("Изменений не внесено.")
        return 2

    print("\nПакет: {} {}".format(
        preflight["package"].get("core_version"),
        preflight["package"].get("source_revision"),
    ))
    print("После этого шага Manager начнёт работать через локальный Nginx.")
    final = _read("Для начала установки введите точно [{}]: ".format(FINAL_CONFIRMATION))
    if final != FINAL_CONFIRMATION:
        print("Операция отменена. Изменений не внесено.")
        return 1

    try:
        result = execute_test_install(
            archive=archive,
            model=selected_model,
            confirmed_linux_release=confirmed_linux or "",
            confirmed_architecture=confirmed_architecture or "",
            accept_unverified_risk=(risk == "UNVERIFIED"),
            typed_confirmation=typed_token or "",
            final_confirmation=final or "",
            progress=report_step,
        )
    except TestInstallError as error:
        print("\nУстановка не завершена: {}".format(error))
        return 2
    print("\nУстановка завершена:")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("Доступ к X4 Manager: http://IP_ПРИНТЕРА:8088/")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path,
                        help="validated offline core payload and adjacent .sha256 file")
    parser.add_argument("--model", choices=tuple(MODEL_LABELS),
                        help="skip the model menu only when the physical model is known")
    args = parser.parse_args()
    return run(args.archive, args.model)


if __name__ == "__main__":
    raise SystemExit(main())
