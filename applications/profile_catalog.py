import json
from pathlib import Path


FACULTY_NAMES = {
    "ИГиИК": "Факультет графики и искусства книги имени В.А. Фаворского",
    "ИИДиЖ": "Факультет издательского дела и журналистики",
    "ПИ": "Полиграфический факультет",
    "ТФ": "Транспортный факультет",
    "ФИТ": "Факультет информационных технологий",
    "ФМ": "Факультет машиностроения",
    "ФУиГХ": "Факультет урбанистики и городского хозяйства",
    "ФХТиБ": "Факультет химической технологии и биотехнологии",
    "ФЭиУ": "Факультет экономики и управления",
}

PROFILES = json.loads((Path(__file__).with_name("data") / "profile_catalog.json").read_text(encoding="utf-8"))
PROFILE_IDS = frozenset(profile["id"] for profile in PROFILES)


def faculties():
    groups = {
        code: {"code": code, "name": name, "profiles": []}
        for code, name in FACULTY_NAMES.items()
    }
    for profile in PROFILES:
        groups[profile["faculty"]]["profiles"].append(
            {
                "id": profile["id"],
                "code": profile["code"],
                "name": profile["name"],
                "description": profile["description"],
            }
        )
    return list(groups.values())
