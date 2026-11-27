from django.shortcuts import render
from django.views.decorators.http import require_GET

from .forms import ApplicationFieldsForm
from .profile_catalog import faculties


PLACEHOLDERS = {
    "title": "Введите название проекта",
    "relevance": "Опишите, почему данная тема важна и актуальна сегодня",
    "problem": "Опишите существующую проблему, которую вы хотите решить",
    "goal": "Сформулируйте цель вашего проекта",
    "tasks": "Перечислите основные задачи, которые необходимо выполнить",
    "result": "Опишите, какой результат вы планируете получить",
}

FIELD_HELP = {
    "relevance": "Степень важности проекта в данный момент и в данной ситуации для решения определённой проблемы, задачи или вопроса",
    "problem": "Конкретная проблема, которую решает проект",
    "goal": "Итог, который предполагается получить в ходе выполнения проекта",
    "tasks": "Действия, которые необходимо выполнить для достижения цели",
    "result": "Образ планируемого результата проекта. Для проектов продолжительностью более года укажите также результат для ближайшего учебного года",
}

SIDEBAR_ITEMS = (
    ("Главная", "home"),
    ("Мои проекты", "projects"),
    ("Витрина проектов", None),
    ("Задания", "tasks"),
    ("Команды", "teams"),
    ("Мероприятия", "events"),
    ("Обучение", "learning"),
    ("Поддержка", "support"),
)

FACULTY_ICONS = {
    "ФИТ": "faculty-it",
    "ФМ": "faculty-engineering",
    "ФЭиУ": "faculty-economics",
    "ТФ": "faculty-transport",
    "ПИ": "faculty-print",
    "ИИДиЖ": "faculty-publishing",
    "ИГиИК": "faculty-graphics",
    "ФУиГХ": "faculty-urbanism",
    "ФХТиБ": "faculty-chemistry",
}


def application_form():
    form = ApplicationFieldsForm()
    for name, field in form.fields.items():
        field.help_text = FIELD_HELP.get(name, "")
        described_by = [f"{name}-count", f"{name}-error", f"{name}-issues"]
        if field.help_text:
            described_by.append(f"{name}-help")
        field.widget.attrs.update({
            "placeholder": PLACEHOLDERS[name],
            "aria-describedby": " ".join(described_by),
        })
    return form


@require_GET
def application_page(request):
    catalog = faculties()
    order = list(FACULTY_ICONS)
    catalog.sort(key=lambda group: order.index(group["code"]) if group["code"] in order else len(order))
    for faculty in catalog:
        faculty["icon"] = FACULTY_ICONS.get(faculty["code"])
    return render(request, "applications/page.html", {
        "form": application_form(),
        "faculties": catalog,
        "sidebar_items": SIDEBAR_ITEMS,
    })
