# Approval Service

Сервис согласования контента на **Python + FastAPI**.
Принимает заявки до публикации и фиксирует решение: approve / reject / cancel.

---

## Быстрый старт (Windows)

```powershell
cd approval-service
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\start.bat
```

Или без `start.bat`:

```powershell
.\.venv\Scripts\uvicorn.exe src.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir src --reload-dir static
```

Открыть:
- UI проверки: http://127.0.0.1:8000/
- Swagger: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/health

---

## Auth-заглушка (локально)

Для локального запуска достаточно заголовков:

| Header | Пример | Смысл |
|---|---|---|
| `X-User-Id` | `creator_123` | кто выполняет действие |
| `X-Workspace-Id` | `ws_1` | текущий workspace (**должен совпадать** с `{workspace_id}` в URL) |
| `X-User-Actions` | `approval:create,approval:read,approval:decide,approval:cancel` | права через запятую |

### Права

| Action | Когда нужно |
|---|---|
| `approval:read` | список / получение заявки |
| `approval:create` | создание |
| `approval:decide` | approve / reject |
| `approval:cancel` | cancel |

Дополнительно:
- approve/reject — только пользователи из `reviewerUserIds`;
- cancel — создатель **или** рецензент.

Опционально для POST: `Idempotency-Key` (повтор не создаёт дубль).

---

## HTTP API

- `GET /health`
- `GET /ready`
- `POST /api/v1/workspaces/{workspace_id}/approval-requests`
- `GET /api/v1/workspaces/{workspace_id}/approval-requests`
- `GET /api/v1/workspaces/{workspace_id}/approval-requests/{request_id}`
- `POST /api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/approve`
- `POST /api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/reject`
- `POST /api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/cancel`

### Пример создания

```json
{
  "sourceType": "publication",
  "sourceId": "pub_123",
  "title": "Instagram Reels Draft",
  "description": "Needs final approval",
  "reviewerUserIds": ["usr_1", "usr_2"]
}
```

`sourceType`: `publication` | `scenario` | `edit` | `external`

---

## Тесты

```powershell
.\.venv\Scripts\pytest.exe -v
```

Бот живой проверки API (сервер должен быть запущен):

```powershell
.\.venv\Scripts\python.exe check_bot.py
```

---

## Docker

```powershell
docker compose up --build
```

API: http://localhost:8000/

Остановка:

```powershell
docker compose down -v
```

---

## Что внутри

- изоляция workspace;
- идемпотентность (`Idempotency-Key` + запрет двух pending на один source);
- финальные статусы нельзя менять повторно;
- audit trail (`approval_history`);
- transactional outbox (`outbox_events`);
- scrubbing секретов/email/query в логах;
- миграции Alembic;
- UI панель для ручной проверки.

Подробности архитектуры: [DESIGN.md](DESIGN.md)
