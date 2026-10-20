To dockerize this, you only need to fix env. 

Run: 

cp .env.example .env

docker compose up --build

docker compose exec api python manage.py createsuperuser



# For frontend dev 

- API docs: `/api/v1/docs`, schema: `/api/v1/openapi.json`.
- `/issues` and `/staff/rooms` are paginated with `?limit=&offset=`
  (default limit 100). Response shape: `{"items": [...], "count": N}`.
- `GET /staff/rooms/{id}/qr` requires the Bearer token, so an `<img src>`
  can't load it directly. Fetch it with the header and use an object URL
  (`URL.createObjectURL(blob)` in JS,
  `web_sys::Url::create_object_url_with_blob` in Rust/wasm).
- Reporting an issue returns a `tracking_token`. Keep it on the device;
  `GET /reports/{tracking_token}` returns the issue's current status.
