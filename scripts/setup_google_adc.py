from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from typing import Any

from check_google_auth import spreadsheet_summary
from update_google_sheet import build_sheets_service


SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets"
CLOUD_PLATFORM_SCOPE = "https://www.googleapis.com/auth/cloud-platform"


def run_gcloud(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["gcloud", *args],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )


def gcloud_status() -> dict[str, Any]:
    executable = shutil.which("gcloud")
    if not executable:
        return {
            "installed": False,
            "executable": None,
            "version": "",
        }
    result = run_gcloud(["--version"])
    return {
        "installed": result.returncode == 0,
        "executable": executable,
        "version": result.stdout.splitlines()[0] if result.stdout else "",
        "error": result.stderr.strip(),
    }


def adc_status(spreadsheet_id: str | None) -> dict[str, Any]:
    try:
        service = build_sheets_service(None)
        output: dict[str, Any] = {
            "configured": True,
            "can_read_spreadsheet": None,
        }
        if spreadsheet_id:
            summary = spreadsheet_summary(service, spreadsheet_id)
            output["can_read_spreadsheet"] = True
            output["spreadsheet_title"] = summary.get("title", "")
            output["sheet_count"] = len(summary.get("sheets", []))
        return output
    except Exception as exc:
        return {
            "configured": False,
            "can_read_spreadsheet": False if spreadsheet_id else None,
            "error_type": type(exc).__name__,
            "error": str(exc),
        }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Set up or verify Google Application Default Credentials for local Sheets API writes."
    )
    parser.add_argument(
        "--spreadsheet-id",
        default=None,
        help="Optional spreadsheet ID to verify after ADC setup.",
    )
    parser.add_argument(
        "--login",
        action="store_true",
        help="Run `gcloud auth application-default login` before verification.",
    )
    parser.add_argument(
        "--no-launch-browser",
        action="store_true",
        help="Pass --no-launch-browser to gcloud login for remote/headless terminals.",
    )
    parser.add_argument(
        "--client-id-file",
        default="",
        help="Desktop OAuth client JSON required when requesting the Google Sheets scope.",
    )
    return parser


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    args = build_parser().parse_args()
    gcloud = gcloud_status()
    result: dict[str, Any] = {
        "ok": False,
        "gcloud": gcloud,
        "login_attempted": False,
    }

    if not gcloud["installed"]:
        result["next_step"] = "Install Google Cloud CLI, then run this script again with --login."
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2

    if args.login:
        if not args.client_id_file:
            result["next_step"] = (
                "Sheets is outside gcloud's default ADC scopes. Pass --client-id-file with a Desktop OAuth "
                "client JSON, or use --credentials with a service-account JSON."
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 2
        login_args = [
            "auth",
            "application-default",
            "login",
            f"--client-id-file={args.client_id_file}",
            f"--scopes={SHEETS_SCOPE},{CLOUD_PLATFORM_SCOPE}",
        ]
        if args.no_launch_browser:
            login_args.append("--no-launch-browser")
        login = run_gcloud(login_args)
        result["login_attempted"] = True
        result["login_returncode"] = login.returncode
        result["login_stdout_tail"] = "\n".join(login.stdout.splitlines()[-10:])
        result["login_stderr_tail"] = "\n".join(login.stderr.splitlines()[-10:])
        if login.returncode != 0:
            result["next_step"] = "Fix the gcloud login error and rerun."
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return login.returncode

    result["adc"] = adc_status(args.spreadsheet_id)
    result["ok"] = bool(result["adc"].get("configured")) and (
        args.spreadsheet_id is None or bool(result["adc"].get("can_read_spreadsheet"))
    )
    if not result["ok"] and not args.login:
        result["next_step"] = (
            "Use --credentials with a service-account JSON, or rerun with --login --client-id-file "
            "<desktop-oauth-client.json> to grant the Google Sheets scope."
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
