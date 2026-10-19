To dockerize this, you only need to fix env. 

Run: 

cp .env.example .env

docker compose up --build

docker compose exec api python manage.py createsuperuser


