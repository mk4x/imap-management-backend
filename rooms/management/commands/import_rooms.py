import json
from pathlib import Path

from django.core.management.base import BaseCommand

from rooms.models import Room


class Command(BaseCommand):
    help = "Create or update rooms from a geojson map"

    def add_arguments(self, parser):
        parser.add_argument("path", help="e.g. maps/dust2/map.geojson")

    def handle(self, *args, **options):
        path = Path(options["path"])
        # the folder name is the building, e.g. dust2
        building = path.parent.name
        with open(path, encoding="utf-8") as file:
            features = json.load(file)["features"]

        # the floor of a room is the ordinal of its level
        floors = {}
        for feature in features:
            if feature["feature_type"] == "level":
                floors[feature["id"]] = feature["properties"]["ordinal"]

        # every unit is a room, and its id is the room code, e.g. D3
        codes = set()
        for feature in features:
            if feature["feature_type"] != "unit":
                continue
            # upper case, since Room saves codes in upper case
            code = feature["id"].upper()
            codes.add(code)
            # update_or_create keeps the qr_token, so printed QR codes work
            Room.objects.update_or_create(
                code=code,
                defaults={
                    "name": feature["properties"]["name"]["en"],
                    "building": building,
                    "floor": floors[feature["properties"]["level_id"]],
                },
            )

        self.stdout.write(f"Imported {len(codes)} rooms into {building}")
