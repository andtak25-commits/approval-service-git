"""
Простой бот для проверки approval-service через командную строку.
Запуск (сервер уже должен работать на :8000):

  .\\.venv\\Scripts\\python.exe check_bot.py
"""

from __future__ import annotations

import io
import os
import sys
import uuid
from typing import Any, Dict

import httpx

BASE_URL = "http://127.0.0.1:8000"
WORKSPACE = "ws_1"


def setup_console_utf8() -> None:
    """Включает корректный вывод кириллицы в консоли Windows."""
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    os.environ.setdefault("PYTHONUTF8", "1")

    if sys.platform == "win32":
        try:
            # Переключаем кодовую страницу консоли на UTF-8
            import ctypes

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except Exception:
            pass

    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None:
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            try:
                setattr(
                    sys,
                    stream_name,
                    io.TextIOWrapper(
                        stream.buffer,
                        encoding="utf-8",
                        errors="replace",
                        line_buffering=True,
                    ),
                )
            except Exception:
                pass


def headers(user_id: str, actions: str) -> Dict[str, str]:
    return {
        "X-User-Id": user_id,
        "X-Workspace-Id": WORKSPACE,
        "X-User-Actions": actions,
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
    }


def ok(name: str, detail: str = "") -> None:
    print(f"[OK]  {name}" + (f" — {detail}" if detail else ""))


def fail(name: str, detail: str) -> None:
    print(f"[FAIL] {name} — {detail}")
    sys.exit(1)


def expect(response: httpx.Response, code: int, name: str) -> Any:
    if response.status_code != code:
        fail(name, f"ожидали {code}, получили {response.status_code}: {response.text}")
    try:
        return response.json()
    except Exception:
        return None


def main() -> None:
    print("=== Бот проверки approval-service ===")
    print(f"Сервер: {BASE_URL}")
    print()

    client = httpx.Client(timeout=10.0)

    # 1. Health
    r = client.get(f"{BASE_URL}/health")
    data = expect(r, 200, "health")
    if not data or data.get("status") != "ok":
        fail("health", f"странный ответ: {data}")
    ok("health", "сервер жив")

    # 2. Ready
    r = client.get(f"{BASE_URL}/ready")
    data = expect(r, 200, "ready")
    if not data or data.get("status") != "ready":
        fail("ready", f"странный ответ: {data}")
    ok("ready", "база доступна")

    # 3. Create approval request (с кириллицей в title/description)
    source_id = f"pub_bot_{uuid.uuid4().hex[:8]}"
    cyrillic_title = "Черновик Instagram Reels"
    cyrillic_description = "Проверьте, пожалуйста, тон текста"
    payload = {
        "sourceType": "publication",
        "sourceId": source_id,
        "title": cyrillic_title,
        "description": cyrillic_description,
        "reviewerUserIds": ["usr_1", "usr_2"],
    }
    r = client.post(
        f"{BASE_URL}/api/v1/workspaces/{WORKSPACE}/approval-requests",
        headers=headers("creator_123", "approval:create"),
        json=payload,
    )
    created = expect(r, 201, "create")
    request_id = created.get("id")
    if not request_id:
        fail("create", "нет id в ответе")
    if created.get("status") != "pending":
        fail("create", f"статус не pending: {created.get('status')}")
    if created.get("title") != cyrillic_title:
        fail("create", f"кириллица в title повреждена: {created.get('title')}")
    if created.get("description") != cyrillic_description:
        fail("create", f"кириллица в description повреждена: {created.get('description')}")
    ok("create", f"заявка {request_id} (sourceId={source_id})")
    ok("cyrillic", f"title={created.get('title')}")

    # 4. List
    r = client.get(
        f"{BASE_URL}/api/v1/workspaces/{WORKSPACE}/approval-requests",
        headers=headers("creator_123", "approval:read"),
    )
    items = expect(r, 200, "list")
    if not isinstance(items, list) or not any(x.get("id") == request_id for x in items):
        fail("list", "созданной заявки нет в списке")
    ok("list", f"найдено заявок: {len(items)}")

    # 5. Get one
    r = client.get(
        f"{BASE_URL}/api/v1/workspaces/{WORKSPACE}/approval-requests/{request_id}",
        headers=headers("creator_123", "approval:read"),
    )
    one = expect(r, 200, "get")
    if one.get("id") != request_id:
        fail("get", "вернулась чужая заявка")
    ok("get", f"title={one.get('title')}")

    # 6. Approve by reviewer (кириллический комментарий)
    approve_comment = "Отлично, можно публиковать"
    r = client.post(
        f"{BASE_URL}/api/v1/workspaces/{WORKSPACE}/approval-requests/{request_id}/approve",
        headers=headers("usr_1", "approval:decide"),
        json={"comment": approve_comment},
    )
    approved = expect(r, 200, "approve")
    if approved.get("status") != "approved":
        fail("approve", f"статус не approved: {approved.get('status')}")
    if approved.get("comment") != approve_comment:
        fail("approve", f"кириллица в comment повреждена: {approved.get('comment')}")
    ok("approve", f"комментарий: {approved.get('comment')}")

    # 7. Cannot approve again (final state)
    r = client.post(
        f"{BASE_URL}/api/v1/workspaces/{WORKSPACE}/approval-requests/{request_id}/approve",
        headers=headers("usr_1", "approval:decide"),
        json={"comment": "ещё раз"},
    )
    if r.status_code != 400:
        fail("final-state", f"ожидали 400, получили {r.status_code}: {r.text}")
    ok("final-state", "повторное approve запрещено")

    # 8. Auth check: no headers -> 401
    r = client.post(
        f"{BASE_URL}/api/v1/workspaces/{WORKSPACE}/approval-requests",
        json=payload,
    )
    if r.status_code != 401:
        fail("auth-401", f"ожидали 401, получили {r.status_code}")
    ok("auth-401", "без заголовков доступ закрыт")

    # 9. Workspace isolation mismatch -> 403
    bad_headers = headers("creator_123", "approval:create")
    bad_headers["X-Workspace-Id"] = "ws_OTHER"
    r = client.post(
        f"{BASE_URL}/api/v1/workspaces/{WORKSPACE}/approval-requests",
        headers=bad_headers,
        json={**payload, "sourceId": f"pub_bot_{uuid.uuid4().hex[:8]}"},
    )
    if r.status_code != 403:
        fail("isolation-403", f"ожидали 403, получили {r.status_code}: {r.text}")
    ok("isolation-403", "чужой workspace блокируется")

    print()
    print("=== Все проверки пройдены ===")
    client.close()


if __name__ == "__main__":
    setup_console_utf8()
    try:
        main()
    except httpx.ConnectError:
        print()
        print("[FAIL] Не удалось подключиться к серверу.")
        print("Сначала в другом окне запусти:")
        print(r"  .\.venv\Scripts\uvicorn.exe src.main:app --reload --host 127.0.0.1 --port 8000")
        sys.exit(1)
