# IMap Management Backend

REST API for reporting problems in SDU rooms. Every room has a QR code.
Students and teachers scan it and report an issue without logging in.
Maintenance staff log in and work through the issues.

Built with Django 5.2, django-ninja and PostgreSQL.

## Setup

### With Docker

```bash
cp .env.example .env
docker compose up --build
docker compose exec api python manage.py createsuperuser
```

The API runs on http://localhost:8000. Migrations run automatically on
start.

### Local development

Run only the database in Docker and Django on your machine:

```bash
cp .env.example .env
docker compose up -d db
uv sync
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver
```

Run the checks the same way CI does:

```bash
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run pytest
```

### Environment variables

| Variable | Example | Description |
|---|---|---|
| `SECRET_KEY` | long random string | Django secret, also signs JWTs |
| `DEBUG` | `True` | Never `True` in production |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma separated |
| `DATABASE_URL` | `postgres://imap:imap@localhost:5432/imap` | |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173` | Frontend origins |
| `FRONTEND_URL` | `http://localhost:5173` | Used in QR codes |

## API

Base URL: `/api/v1`

Interactive docs (Swagger) are at `/api/v1/docs` and the OpenAPI schema
is at `/api/v1/openapi.json`. Use the Authorize button in Swagger to test
staff endpoints.

### Access levels

| Level | Who | How |
|---|---|---|
| Public | Anyone who scans a QR code | No token |
| Staff | Maintenance workers (`is_staff`) | `Authorization: Bearer <access>` |
| Superuser | Admins (`is_superuser`) | `Authorization: Bearer <access>` |

Superusers are also staff. Users are created in the Django admin at
`/admin/`.

### How the QR flow works

1. Staff download the QR code for a room from
   `GET /staff/rooms/{room_id}/qr`.
2. The QR code points to `FRONTEND_URL/report/{qr_token}`.
3. The frontend reads the token from the URL, shows the room with
   `GET /rooms/{token}` and sends the report to
   `POST /rooms/{token}/issues`.
4. The response has a `tracking_token`. Keep it on the device, then
   `GET /reports/{tracking_token}` shows the reporter the current status.

Both tokens are random, so room and issue ids are never needed by the
public.

### Pagination

`GET /issues` and `GET /staff/rooms` take `?limit=&offset=` (default limit
100) and return:

```
{"items": [...], "count": 42}
```

`count` is the total number of matches, not the number of items on the
page.

### Endpoints

#### Auth

| Method | Path | Access | Description |
|---|---|---|---|
| POST | `/auth/login` | Public | Get access and refresh token |
| POST | `/auth/refresh` | Public | Get a new access token |
| GET | `/auth/me` | Staff | The logged in user |
| GET | `/staff/users` | Staff | All active staff users |

Only staff users can log in. The access token lasts 15 minutes and the
refresh token 7 days.

```
POST /api/v1/auth/login
{"username": "worker", "password": "secret"}

200 {"access": "eyJ...", "refresh": "eyJ..."}
```

```
POST /api/v1/auth/refresh
{"refresh": "eyJ..."}

200 {"access": "eyJ..."}
```

#### Rooms

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/rooms/{token}` | Public | Room for a QR token |
| GET | `/staff/rooms` | Staff | Rooms, paginated |
| GET | `/staff/buildings` | Staff | Buildings and their floors |
| GET | `/staff/rooms/{room_id}/qr` | Staff | QR code as PNG |
| POST | `/staff/rooms` | Superuser | Create a room |
| PATCH | `/staff/rooms/{room_id}` | Superuser | Change a room |
| DELETE | `/staff/rooms/{room_id}` | Superuser | Delete a room |

Filters on `GET /staff/rooms` (all optional):

| Param | Example | Description |
|---|---|---|
| `search` | `u2` | Part of the room code or name |
| `building` | `Odense` | Not case sensitive |
| `limit`, `offset` | `20`, `0` | Pagination |

`GET /staff/buildings` is meant for filter dropdowns:

```
200 [{"building": "Odense", "floors": [0, 1, 2]}]
```

Room codes are stored in upper case, so `u20` becomes `U20`. A room with
issues cannot be deleted.

```
POST /api/v1/staff/rooms
{"code": "U20", "name": "Lecture room", "building": "Odense", "floor": 1}

201 {"id": 1, "code": "U20", "name": "Lecture room",
     "building": "Odense", "floor": 1}
```

PATCH only changes the fields you send.

The QR endpoint needs the Bearer token, so `<img src>` can't load it
directly. Fetch it with the header and show it with an object URL
(`URL.createObjectURL(blob)` in JS,
`web_sys::Url::create_object_url_with_blob` in Rust/wasm).

#### Issues

| Method | Path | Access | Description |
|---|---|---|---|
| POST | `/rooms/{token}/issues` | Public | Report an issue |
| GET | `/reports/{tracking_token}` | Public | Status of a reported issue |
| GET | `/issues` | Staff | List issues, paginated |
| GET | `/issues/{issue_id}` | Staff | One issue |
| PATCH | `/issues/{issue_id}` | Staff | Change status, assignee etc. |

Report an issue:

```
POST /api/v1/rooms/{token}/issues
{
  "category": "it_av",
  "description": "Projector is not working",
  "reporter_type": "student",
  "reporter_email": "abc@student.sdu.dk"
}

201 {"id": 12, "status": "open", "created_at": "2026-10-20T10:00:00Z",
     "tracking_token": "Xb3..."}
```

Only `category` and `description` are required. `description` is max
2000 characters.

Track a reported issue. The description and reporter are left out, so
the token only shows what the reporter needs:

```
GET /api/v1/reports/{tracking_token}

200 {
  "id": 12,
  "category": "it_av",
  "status": "in_progress",
  "room": {"code": "U20", "name": "Lecture room",
           "building": "Odense", "floor": 1},
  "created_at": "2026-10-20T10:00:00Z",
  "updated_at": "2026-10-20T11:30:00Z"
}
```

Filters on `GET /issues` (all optional):

| Param | Example | Description |
|---|---|---|
| `status` | `open` | |
| `category` | `it_av` | |
| `building` | `Odense` | Not case sensitive |
| `room` | `U20` | Room code, not case sensitive |
| `assignee` | `worker` | Username of the assignee |
| `mine` | `true` | Only issues assigned to you |
| `reporter_type` | `student` | |
| `reporter_email` | `abc@student.sdu.dk` | |
| `created_after` | `2026-10-01T00:00:00Z` | |
| `limit`, `offset` | `20`, `0` | Pagination |

Newest issues come first. Each issue in the list, and from
`GET /issues/{issue_id}`, looks like this:

```
{
  "id": 12,
  "category": "it_av",
  "description": "Projector is not working",
  "status": "open",
  "room": {"id": 1, "code": "U20", "name": "Lecture room",
           "building": "Odense", "floor": 1},
  "assignee": null,
  "reporter_type": "student",
  "reporter_email": "abc@student.sdu.dk",
  "created_at": "2026-10-20T10:00:00Z",
  "updated_at": "2026-10-20T10:00:00Z"
}
```

Update an issue. Only the fields you send are changed:

```
PATCH /api/v1/issues/12
{"status": "in_progress", "assignee_id": 3}
```

Set `assignee_id` to `null` to unassign. The assignee must be an active
staff user.

### Values

| Field | Values |
|---|---|
| `category` | `missing_equipment`, `broken_equipment`, `it_av`, `cleaning`, `other` |
| `status` | `open`, `in_progress`, `resolved`, `rejected` |
| `reporter_type` | `student`, `teacher`, `other` |

### Errors

Errors return JSON with a `detail` field:

```
{"detail": "Superuser required"}
```

| Code | When |
|---|---|
| 400 | Invalid value, e.g. a field set to `null` |
| 401 | Missing, invalid or expired token |
| 403 | Logged in but not allowed (superuser endpoints) |
| 404 | Unknown token, room or issue |
| 409 | Duplicate room code, or deleting a room with issues |
| 422 | Request body does not match the schema |
