
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Tuple


ROWS = 15
COLS = 29  # A..Z, AA, AB, AC
ZONE_SIZE = 3
MAX_ZONE_LEVEL = 27


def col_to_index(col: str) -> int:
    col = col.strip().upper()
    if not col or not col.isalpha():
        raise ValueError("Columna inválida")

    value = 0
    for ch in col:
        value = value * 26 + (ord(ch) - ord("A") + 1)
    idx = value - 1

    if idx < 0 or idx >= COLS:
        raise ValueError(f"Columna fuera de rango: {col}")
    return idx


def index_to_col(idx: int) -> str:
    if idx < 0:
        raise ValueError("Índice inválido")

    result = ""
    idx += 1
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        result = chr(ord("A") + rem) + result
    return result


def parse_cell(tokens: List[str], start: int = 0) -> Tuple[int, int, int]:
    if start >= len(tokens):
        raise ValueError("Falta coordenada")

    token = tokens[start].strip().upper()

    letters = ""
    digits = ""
    for ch in token:
        if ch.isalpha():
            if digits:
                raise ValueError("Coordenada inválida")
            letters += ch
        elif ch.isdigit():
            digits += ch
        else:
            raise ValueError("Coordenada inválida")

    if letters and digits:
        col = col_to_index(letters)
        row = int(digits) - 1
        next_pos = start + 1
    else:
        if start + 1 >= len(tokens):
            raise ValueError("Falta fila")
        col = col_to_index(tokens[start])
        if not tokens[start + 1].isdigit():
            raise ValueError("Fila inválida")
        row = int(tokens[start + 1]) - 1
        next_pos = start + 2

    if row < 0 or row >= ROWS:
        raise ValueError(f"Fila fuera de rango: {row + 1}")

    return row, col, next_pos


@dataclass
class Zone:
    kind: str
    row: int
    col: int
    level: int = 0
    last_delta: int = 0

    def cells(self) -> List[Tuple[int, int]]:
        return [
            (r, c)
            for r in range(self.row, self.row + ZONE_SIZE)
            for c in range(self.col, self.col + ZONE_SIZE)
        ]


@dataclass
class RoadCell:
    row: int
    col: int
    orientation: str
    traffic: int = 0
    last_delta: int = 0


class City:
    def __init__(self) -> None:
        self.zones: List[Zone] = []
        self.roads: Dict[str, RoadCell] = {}

    @staticmethod
    def key(row: int, col: int) -> str:
        return f"{row},{col}"

    def in_bounds(self, row: int, col: int) -> bool:
        return 0 <= row < ROWS and 0 <= col < COLS

    def zone_at(self, row: int, col: int) -> Optional[Zone]:
        for z in self.zones:
            if z.row <= row < z.row + ZONE_SIZE and z.col <= col < z.col + ZONE_SIZE:
                return z
        return None

    def road_at(self, row: int, col: int) -> Optional[RoadCell]:
        return self.roads.get(self.key(row, col))

    def occupied(self, row: int, col: int) -> bool:
        return self.zone_at(row, col) is not None or self.road_at(row, col) is not None

    def add_zone(self, kind: str, row: int, col: int) -> None:
        kind = kind.lower()
        if kind not in ("r", "c", "i"):
            raise ValueError("Tipo de zona inválido")

        if row + ZONE_SIZE > ROWS or col + ZONE_SIZE > COLS:
            raise ValueError("La zona se sale de la cuadrícula")

        for r in range(row, row + ZONE_SIZE):
            for c in range(col, col + ZONE_SIZE):
                if self.occupied(r, c):
                    raise ValueError("No se puede colocar la zona: hay celdas ocupadas")

        self.zones.append(Zone(kind=kind, row=row, col=col, level=0))

    def add_road(self, row: int, col: int, end: str) -> None:
        end = end.strip().upper()

        if end.isalpha():
            end_col = col_to_index(end)
            start_col, final_col = sorted([col, end_col])
            cells = [(row, c) for c in range(start_col, final_col + 1)]
            orientation = "h"
        elif end.isdigit():
            end_row = int(end) - 1
            if end_row < 0 or end_row >= ROWS:
                raise ValueError("Fila final fuera de rango")
            start_row, final_row = sorted([row, end_row])
            cells = [(r, col) for r in range(start_row, final_row + 1)]
            orientation = "v"
        else:
            raise ValueError("Fin de arteria inválido")

        for r, c in cells:
            if self.zone_at(r, c) is not None:
                raise ValueError("No se puede colocar la arteria: cruza una zona")

        for r, c in cells:
            key = self.key(r, c)
            existing = self.roads.get(key)
            if existing is None:
                self.roads[key] = RoadCell(row=r, col=c, orientation=orientation)
            else:
                if existing.orientation != orientation:
                    existing.orientation = "x"

    def adjacent_positions(self, row: int, col: int) -> List[Tuple[int, int]]:
        candidates = [(row - 1, col), (row + 1, col), (row, col - 1), (row, col + 1)]
        return [(r, c) for r, c in candidates if self.in_bounds(r, c)]

    def adjacent_road_cells_to_zone(self, zone: Zone) -> List[RoadCell]:
        found: Dict[str, RoadCell] = {}
        for r, c in zone.cells():
            for ar, ac in self.adjacent_positions(r, c):
                road = self.road_at(ar, ac)
                if road is not None:
                    found[self.key(ar, ac)] = road
        return list(found.values())

    def adjacent_zones_to_road(self, road: RoadCell) -> List[Zone]:
        found: Dict[int, Zone] = {}
        for r, c in self.adjacent_positions(road.row, road.col):
            z = self.zone_at(r, c)
            if z is not None:
                found[id(z)] = z
        return list(found.values())

    def zones_within_distance(self, zone: Zone, kind: Optional[str] = None, max_dist: int = 10) -> List[Zone]:
        result = []
        for other in self.zones:
            if other is zone:
                continue
            if kind is not None and other.kind != kind:
                continue

            if self.zone_distance(zone, other) <= max_dist:
                result.append(other)
        return result

    def zone_distance(self, a: Zone, b: Zone) -> int:
        min_dist = 10**9
        for ar, ac in a.cells():
            for br, bc in b.cells():
                min_dist = min(min_dist, abs(ar - br) + abs(ac - bc))
        return min_dist

    def calculate_road_traffic(self) -> None:
        for road in self.roads.values():
            old = road.traffic
            total = 0.0
            for zone in self.adjacent_zones_to_road(road):
                total += math.sqrt(zone.level)

            road.traffic = int(total)
            if road.traffic > old:
                road.last_delta = 1
            elif road.traffic < old:
                road.last_delta = -1
            else:
                road.last_delta = 0

    def evaluate_zone_votes(self, zone: Zone) -> int:
        growth_votes = 0
        shrink_votes = 0

        adjacent_roads = self.adjacent_road_cells_to_zone(zone)
        residential = self.zones_within_distance(zone, "r", 10)
        commercial = self.zones_within_distance(zone, "c", 10)
        industrial = self.zones_within_distance(zone, "i", 10)

        if zone.kind == "r":
            growth_votes += len(adjacent_roads)
            growth_votes += sum(1 for z in industrial if z.level < 18)
            growth_votes += sum(1 for z in commercial if z.level > math.sqrt(zone.level))

            shrink_votes += 2 * sum(1 for road in adjacent_roads if road.traffic > 5)
            if len(industrial) >= 11:
                shrink_votes += 2 * (len(industrial) - 10)
            shrink_votes += 2 * sum(1 for z in commercial if z.last_delta < 0)

        elif zone.kind == "c":
            growth_votes += sum(1 for road in adjacent_roads if road.traffic > 5)
            growth_votes += len(residential)
            growth_votes += sum(1 for z in industrial if z.level > math.sqrt(zone.level))

            shrink_votes += 2 * sum(1 for road in adjacent_roads if road.last_delta < 0)
            shrink_votes += 2 * sum(1 for z in residential if z.last_delta < 0)
            shrink_votes += 2 * sum(1 for z in industrial if z.last_delta < 0)

        elif zone.kind == "i":
            growth_votes += len(adjacent_roads)
            growth_votes += len(residential)
            growth_votes += sum(1 for z in commercial if z.level > math.sqrt(zone.level))

            shrink_votes += 2 * sum(1 for z in residential if z.last_delta < 0)
            shrink_votes += 2 * sum(1 for z in commercial if z.last_delta < 0)
            shrink_votes += 2 * sum(1 for z in industrial if z.last_delta < 0)

        return growth_votes - shrink_votes

    def tick(self) -> None:
        self.calculate_road_traffic()

        changes: Dict[int, int] = {}
        for zone in self.zones:
            votes = self.evaluate_zone_votes(zone)
            if votes > 0 and zone.level < MAX_ZONE_LEVEL:
                changes[id(zone)] = 1
            elif votes < 0 and zone.level > 0:
                changes[id(zone)] = -1
            else:
                changes[id(zone)] = 0

        for zone in self.zones:
            delta = changes[id(zone)]
            zone.level = max(0, min(MAX_ZONE_LEVEL, zone.level + delta))
            zone.last_delta = delta

        self.calculate_road_traffic()

    def zone_char_grid(self, zone: Zone) -> List[List[str]]:
        chars = [zone.kind.upper() if i < zone.level else zone.kind.lower()
                 for i in range(MAX_ZONE_LEVEL)]

        lines = []
        k = 0
        for _ in range(3):
            line = []
            for _ in range(9):
                line.append(chars[k])
                k += 1
            lines.append(line)
        return lines

    def render_cell(self, row: int, col: int) -> str:
        road = self.road_at(row, col)
        if road is None:
            return "   "

        if road.orientation == "v":
            if road.traffic > 1:
                return f"|{min(road.traffic, 9)}|"
            return "| |"

        if road.orientation == "h":
            if road.traffic > 1:
                digit = str(min(road.traffic, 9))
                return digit * 3
            return "==="

        if road.traffic > 1:
            return f":{min(road.traffic, 9)}:"
        return ":+:"

    def render(self) -> str:
        canvas = [["   " for _ in range(COLS)] for _ in range(ROWS)]

        for road in self.roads.values():
            canvas[road.row][road.col] = self.render_cell(road.row, road.col)

        for zone in self.zones:
            zgrid = self.zone_char_grid(zone)
            for rr in range(3):
                for cc in range(3):
                    piece = "".join(zgrid[rr][cc * 3:cc * 3 + 3])
                    canvas[zone.row + rr][zone.col + cc] = piece

        header = "    " + "".join(f"{index_to_col(c):>3}" for c in range(COLS))
        sep = "   +" + "---" * COLS

        lines = [header, sep]
        for r in range(ROWS):
            lines.append(f"{r + 1:>2} |" + "".join(canvas[r]))

        return "\n".join(lines)

    def to_dict(self) -> dict:
        return {
            "zones": [asdict(z) for z in self.zones],
            "roads": [asdict(r) for r in self.roads.values()],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "City":
        city = cls()

        for item in data.get("zones", []):
            city.zones.append(
                Zone(
                    kind=item["kind"],
                    row=int(item["row"]),
                    col=int(item["col"]),
                    level=int(item.get("level", 0)),
                    last_delta=int(item.get("last_delta", 0)),
                )
            )

        for item in data.get("roads", []):
            road = RoadCell(
                row=int(item["row"]),
                col=int(item["col"]),
                orientation=item["orientation"],
                traffic=int(item.get("traffic", 0)),
                last_delta=int(item.get("last_delta", 0)),
            )
            city.roads[city.key(road.row, road.col)] = road

        return city

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls, path: str) -> "City":
        with open(path, "r", encoding="utf-8") as f:
            return cls.from_dict(json.load(f))


def print_help() -> None:
    print("Comandos:")
    print("  r C4              crear zona residencial")
    print("  c G4              crear zona comercial")
    print("  i P4              crear zona industrial")
    print("  a C7 P            crear arteria horizontal de C7 a P7")
    print("  a F4 9            crear arteria vertical de F4 a F9")
    print("  guardar ciudad.txt")
    print("  cargar ciudad.txt")
    print("  salir")
    print("  Enter vacío       avanzar un tick")
    print()


def handle_command(city: City, command: str) -> Optional[City]:
    tokens = command.strip().split()
    if not tokens:
        city.tick()
        return city

    cmd = tokens[0].lower()

    if cmd in ("r", "c", "i"):
        row, col, next_pos = parse_cell(tokens, 1)
        if next_pos != len(tokens):
            raise ValueError("Sobran argumentos en el comando de zona")
        city.add_zone(cmd, row, col)
        return city

    if cmd == "a":
        row, col, next_pos = parse_cell(tokens, 1)
        if next_pos >= len(tokens):
            raise ValueError("Falta fin de arteria")
        if next_pos + 1 != len(tokens):
            raise ValueError("Sobran argumentos en el comando de arteria")
        city.add_road(row, col, tokens[next_pos])
        return city

    if cmd == "guardar":
        if len(tokens) != 2:
            raise ValueError("Uso: guardar <ruta_archivo>")
        city.save(tokens[1])
        print(f"Ciudad guardada en {tokens[1]}")
        return city

    if cmd == "cargar":
        if len(tokens) != 2:
            raise ValueError("Uso: cargar <ruta_archivo>")
        loaded = City.load(tokens[1])
        print(f"Ciudad cargada desde {tokens[1]}")
        return loaded

    if cmd == "ayuda":
        print_help()
        return city

    if cmd == "salir":
        return None

    raise ValueError("Comando desconocido. Escribe 'ayuda' para ver opciones.")


def main() -> None:
    city = City()

    print("SimCity simplificado - Tarea 5")
    print("Puedes empezar en blanco o escribir: cargar ciudad_ejemplo.txt.txt")
    print("Escribe 'ayuda' para ver comandos.")
    print()

    while True:
        print(city.render())
        try:
            command = input("> ")
            result = handle_command(city, command)
            if result is None:
                print("Saliendo...")
                break
            city = result
            os.system("cls" if os.name == "nt" else "clear")
        except KeyboardInterrupt:
            print("\nSaliendo...")
            break
        except Exception as exc:
            print(f"ERROR: {exc}")


if __name__ == "__main__":
    main()
