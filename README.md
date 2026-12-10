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

Interactive docs are at `/api/v1/docs` and the OpenAPI schema
is at `/api/v1/openapi.json`. Use the Authorize button in Swagger to test
staff endpoints.

### Access levels

| Level | Who | How |
|---|---|---|
| Public | Anyone who scans a QR code | No token |
| Staff | Maintenance workers (`is_staff`) | `Authorization: Bearer <access>` |
| Admin | Staff in the `admin` group | `Authorization: Bearer <access>` |
| Superuser | Superadmins (`is_superuser`) | `Authorization: Bearer <access>` |

Superusers are also admins, and admins are also staff. Admins make workers
with `POST /staff/users`, and superusers make a worker an admin with
`PATCH /staff/users/{user_id}`. Superusers themselves are only made in the
Django admin at `/admin/`. The role is shown as `worker`, `admin` or
`superadmin` in `/auth/me` and `/staff/users`.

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

`GET /issues`, `GET /events`, `GET /rooms` and `GET /staff/rooms` take
`?limit=&offset=` (default limit 100) and return:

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
| POST | `/staff/users` | Admin | Create a worker |
| PATCH | `/staff/users/{user_id}` | Superuser | Change role |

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

`GET /auth/me` returns one user, `GET /staff/users` a list of them:

```
200 {"id": 3, "username": "worker", "role": "worker"}
```

Create a worker. The password must be at least 8 characters:

```
POST /api/v1/staff/users
{"username": "anna", "password": "longpassword"}

201 {"id": 4, "username": "anna", "role": "worker"}
```

Change the role of a user, `worker` or `admin`:

```
PATCH /api/v1/staff/users/4
{"role": "admin"}

200 {"id": 4, "username": "anna", "role": "admin"}
```

Deactivating users and resetting passwords is still done in `/admin/`.

#### Rooms

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/rooms` | Public | Rooms, paginated |
| GET | `/rooms/{token}` | Public | Room for a QR token |
| GET | `/buildings` | Public | Buildings and their floors |
| GET | `/staff/rooms` | Staff | Rooms with ids, paginated |
| GET | `/staff/rooms/{room_id}/qr` | Staff | QR code as PNG |
| POST | `/staff/rooms` | Superuser | Create a room |
| PATCH | `/staff/rooms/{room_id}` | Superuser | Change a room |
| DELETE | `/staff/rooms/{room_id}` | Superuser | Delete a room |

Filters on `GET /rooms` and `GET /staff/rooms` (all optional):

| Param | Example | Description |
|---|---|---|
| `search` | `u2` | Part of the room code or name |
| `building` | `Odense` | Not case sensitive |
| `limit`, `offset` | `20`, `0` | Pagination |

The public list also returns the `qr_token`, so a reporter can find a room
without scanning:

```
GET /api/v1/rooms?search=u20

200 {"items": [{"code": "U20", "name": "Lecture room",
                "building": "Odense", "floor": 1,
                "qr_token": "Ab1..."}], "count": 1}
```

`GET /buildings` is meant for filter dropdowns:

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
| GET | `/map/issues` | Public | Open issues for the public map |
| POST | `/reports/{tracking_token}/photos` | Public | Add a photo |
| GET | `/issues` | Staff | List issues, paginated |
| GET | `/issues/{issue_id}` | Staff | One issue with its history |
| PATCH | `/issues/{issue_id}` | Staff | Change status, assignee etc. |
| POST | `/issues/{issue_id}/claim` | Staff | Take an open issue |
| POST | `/issues/{issue_id}/notes` | Staff | Add an internal note |
| GET | `/events` | Staff | Latest events from all issues, paginated |
| GET | `/issues/{issue_id}/photos/{photo_id}` | Staff | The photo file |

Report an issue:

```
POST /api/v1/rooms/{token}/issues
{
  "category": "it_av",
  "subject": "Projector",
  "description": "Projector is not working",
  "reporter_type": "student",
  "reporter_email": "abc@student.sdu.dk"
}

201 {"id": 12, "status": "open", "created_at": "2026-10-20T10:00:00Z",
     "tracking_token": "Xb3..."}
```

Only `category`, `subject` and `description` are required. `subject` is
max 100 characters and `description` is max 2000 characters.

Track a reported issue. The description and reporter are left out, so
the token only shows what the reporter needs:

```
GET /api/v1/reports/{tracking_token}

200 {
  "id": 12,
  "category": "it_av",
  "subject": "Projector",
  "status": "in_progress",
  "room": {"code": "U20", "name": "Lecture room",
           "building": "Odense", "floor": 1},
  "created_at": "2026-10-20T10:00:00Z",
  "updated_at": "2026-10-20T11:30:00Z"
}
```

Add a photo to a reported issue. Send it as `multipart/form-data` with the
field `file`:

```
POST /api/v1/reports/{tracking_token}/photos
file=<jpg or png>

201 {"id": 5, "created_at": "2026-10-20T10:01:00Z"}
```

At most 3 photos per issue and 10 MB per photo. Only jpg and png are
allowed. The EXIF data (GPS, camera etc.) is removed before saving.

Issues for the public map. Only `open` and `in_progress` issues are
listed, and only with category, subject, status and room. Optional
`?building=`, `?floor=`, `?room=` (room code, not case sensitive) and
`?status=` (`open` or `in_progress`, repeat it for both):

```
GET /api/v1/map/issues

200 [{"category": "it_av", "subject": "Projector", "status": "open",
      "room": {"code": "U20", "name": "Lecture room",
               "building": "Odense", "floor": 1}}]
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

Newest issues come first. Each issue in the list looks like this:

```
{
  "id": 12,
  "category": "it_av",
  "subject": "Projector",
  "description": "Projector is not working",
  "status": "open",
  "room": {"id": 1, "code": "U20", "name": "Lecture room",
           "building": "Odense", "floor": 1},
  "assignee": null,
  "reporter_type": "student",
  "reporter_email": "abc@student.sdu.dk",
  "photos": [{"id": 5, "created_at": "2026-10-20T10:01:00Z"}],
  "created_at": "2026-10-20T10:00:00Z",
  "updated_at": "2026-10-20T10:00:00Z"
}
```

`GET /issues/{issue_id}` returns the same, plus `events`, the history of
the issue, oldest first:

```
"events": [
  {"id": 1, "kind": "reported", "actor": null, "old_value": "",
   "new_value": "", "note": "", "created_at": "2026-10-20T10:00:00Z"},
  {"id": 2, "kind": "status", "actor": {"id": 3, "username": "worker"},
   "old_value": "open", "new_value": "in_progress", "note": "",
   "created_at": "2026-10-20T11:30:00Z"}
]
```

`assignee` events have the old and new username in `old_value` and
`new_value`. `note` events only have `note`.

Update an issue. Only the fields you send are changed:

```
PATCH /api/v1/issues/12
{"status": "rejected", "note": "Spam"}
```

- Set `assignee_id` to `null` to unassign. The assignee must be an active
  staff user.
- Only admins can change `assignee_id`, others get 403.
- `note` is saved in the history. It is required when the status is set to
  `rejected`.

Every change of status or assignee is saved in the history.

Claim an issue. It is assigned to you and set to `in_progress`:

```
POST /api/v1/issues/12/claim

200 <the issue>
```

Gives 409 if the issue is not `open`, or already claimed by someone else.

Add a note that only staff can see:

```
POST /api/v1/issues/12/notes
{"note": "Need a new cable"}

201 {"id": 3, "kind": "note", "actor": {"id": 3, "username": "worker"},
     "old_value": "", "new_value": "", "note": "Need a new cable",
     "created_at": "2026-10-20T12:00:00Z"}
```

Notes are max 2000 characters and cannot be empty.

`GET /issues/{issue_id}/photos/{photo_id}` returns the image file. Like
the QR code it needs the Bearer token, so load it with an object URL.

`GET /events` is the log of the latest actions on all issues, newest
first. Each event looks like the ones in `GET /issues/{issue_id}`, plus
the issue id and the room code:

```
GET /api/v1/events?limit=20

200 {"items": [{"id": 6, "kind": "note",
                "actor": {"id": 3, "username": "worker"},
                "old_value": "", "new_value": "",
                "note": "Need a new cable",
                "created_at": "2026-10-20T12:00:00Z",
                "issue_id": 12, "room": "U20"}], "count": 1}
```

### Values

| Field | Values |
|---|---|
| `category` | `missing_equipment`, `broken_equipment`, `it_av`, `cleaning`, `other` |
| `status` | `open`, `in_progress`, `resolved`, `rejected` |
| `reporter_type` | `student`, `teacher`, `other` |
| `kind` (events) | `reported`, `status`, `assignee`, `note` |

### Errors

Errors return JSON with a `detail` field:

```
{"detail": "Superuser required"}
```

| Code | When |
|---|---|
| 400 | Invalid value, e.g. a field set to `null`, a bad photo, too many photos or rejecting without a note |
| 401 | Missing, invalid or expired token |
| 403 | Logged in but not allowed (superuser endpoints, assigning as non-admin) |
| 404 | Unknown token, room, issue or photo |
| 409 | Duplicate room code or username, deleting a room with issues, or claiming an issue that is not open or already claimed |
| 413 | Photo larger than 10 MB |
| 422 | Request body does not match the schema |
