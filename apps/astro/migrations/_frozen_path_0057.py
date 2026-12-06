"""Cargador histórico congelado; no importar código mutable de la aplicación."""

def _write_question(Question, Option, lesson, index, spec):
    question, _ = Question.objects.update_or_create(
        lesson=lesson,
        order=index,
        defaults={
            "text": spec["text"],
            "qtype": "truefalse" if spec["kind"] == "tf" else spec["kind"],
            "explanation": spec["explanation"],
            "is_active": True,
        },
    )
    question.options.all().delete()
    if spec["kind"] == "tf":
        answer = spec["payload"]
        Option.objects.create(
            question=question, text="Verdadero", is_correct=answer is True, order=1
        )
        Option.objects.create(question=question, text="Falso", is_correct=answer is False, order=2)
    elif spec["kind"] == "text":
        for n, word in enumerate(spec["payload"], start=1):
            Option.objects.create(question=question, text=word, is_correct=True, order=n)
    else:
        for n, (label, ok) in enumerate(spec["payload"], start=1):
            Option.objects.create(question=question, text=label, is_correct=ok, order=n)
    return question


def load_learning_path(apps=None, schema_editor=None):
    """Crea o actualiza la ruta. No borra lecciones antiguas ni su progreso."""
    if apps is None:
        from django.apps import apps as django_apps

        apps = django_apps
    from pathlib import Path
    import json
    from datetime import date
    payload = json.loads(Path(__file__).with_name("_path_0057.json").read_text(encoding="utf-8"))
    STAGES, DRAFTS, CHECKED = payload["stages"], payload["drafts"], date.fromisoformat(payload["checked"])

    Stage = apps.get_model("astro", "Stage")
    Category = apps.get_model("astro", "Category")
    Lesson = apps.get_model("astro", "Lesson")
    Card = apps.get_model("astro", "Card")
    Question = apps.get_model("astro", "Question")
    Option = apps.get_model("astro", "Option")

    stages = {}
    for code, order, name, summary in STAGES:
        stage, _ = Stage.objects.update_or_create(
            code=code, defaults={"name": name, "order": order, "summary": summary}
        )
        stages[code] = stage

    for unit in payload["units"]:
        category, _ = Category.objects.update_or_create(
            code=unit["code"],
            defaults={
                "name": unit["name"],
                "slug": unit["slug"],
                "stage": stages[unit["stage"]],
                "subtitle": unit["subtitle"],
                "description": unit["description"],
                "icon": unit["icon"],
                "order": unit["order"],
                "difficulty": unit["difficulty"],
                "status": "published",
                "is_active": True,
                "accent": "#7c4dff",
            },
        )
        for index, item in enumerate(unit["lessons"], start=1):
            lesson, _ = Lesson.objects.update_or_create(
                slug=item["slug"],
                defaults={
                    "category": category,
                    "title": item["title"],
                    "subtitle": item["subtitle"],
                    "objective": item["objective"],
                    "prerequisites": item["prerequisites"],
                    "summary": item["summary"],
                    "connections": item["connections"],
                    "references": item["references"],
                    "source_checked": CHECKED,
                    "review_state": "sources_checked",
                    "duration_min": item["minutes"],
                    "icon": item["icon"],
                    "order": index,
                    "is_active": True,
                },
            )
            for n, card in enumerate(item["cards"], start=1):
                Card.objects.update_or_create(
                    lesson=lesson,
                    order=n,
                    defaults={
                        "category": category,
                        "title": card["title"],
                        "slug": f"{lesson.slug}-c{n}",
                        "subtitle": card["subtitle"],
                        "summary": card["summary"],
                        "fun_fact": card["fact"],
                        "icon": card["icon"] or "orbit",
                        "is_active": True,
                    },
                )
            Card.objects.filter(lesson=lesson, order__gt=len(item["cards"])).update(is_active=False)
            for n, spec in enumerate(item["questions"], start=1):
                _write_question(Question, Option, lesson, n, spec)
            Question.objects.filter(lesson=lesson, order__gt=len(item["questions"])).update(
                is_active=False
            )

    for order, stage_code, code, name, icon, description in DRAFTS:
        Category.objects.update_or_create(
            code=code,
            defaults={
                "name": name,
                "slug": code,
                "stage": stages[stage_code],
                "subtitle": "Próximamente",
                "description": description,
                "icon": icon,
                "order": order,
                "difficulty": 3 if order < 17 else 4,
                "status": "draft",
                "is_active": False,
                "accent": "#7c4dff",
            },
        )

    Category.objects.filter(code__isnull=True).update(is_active=False, status="archived")
    problems = validate_learning_path(apps)
    if problems:
        raise RuntimeError("Ruta inválida:\n" + "\n".join(problems))


def validate_learning_path(apps=None):
    """Devuelve una lista de problemas. Vacía si la estructura cierra."""
    if apps is None:
        from django.apps import apps as django_apps

        apps = django_apps
    Stage = apps.get_model("astro", "Stage")
    Category = apps.get_model("astro", "Category")
    Lesson = apps.get_model("astro", "Lesson")
    problems = []
    if Stage.objects.count() != 6:
        problems.append("Se esperaban 6 etapas.")
    units = list(Category.objects.exclude(code__isnull=True).order_by("order"))
    codes = [unit.code for unit in units]
    if codes != [f"u{n:02d}" for n in range(1, 25)]:
        problems.append("Las 24 unidades no están en orden.")
    published = [unit for unit in units if unit.status == "published"]
    drafts = [unit for unit in units if unit.status == "draft"]
    if [unit.order for unit in published] != list(range(1, 25)):
        problems.append("Las publicadas no son las unidades 1 a 24.")
    if drafts:
        problems.append("Quedan unidades en borrador.")
    for unit in drafts:
        if unit.is_active:
            problems.append(f"{unit.code} está en borrador y sigue activa.")
        if unit.lessons.filter(is_active=True).exists():
            problems.append(f"{unit.code} tiene lecciones publicadas.")
    for unit in published:
        if not unit.is_active:
            problems.append(f"{unit.code} publicada está inactiva.")
        lessons = list(unit.lessons.filter(is_active=True).order_by("order"))
        if not 4 <= len(lessons) <= 6:
            problems.append(f"{unit.code} tiene {len(lessons)} lecciones.")
        for lesson in lessons:
            if lesson.review_state == "expert_reviewed":
                problems.append(f"{lesson.slug} figura como revisión experta.")
            if lesson.review_state != "sources_checked" or not lesson.source_checked:
                problems.append(f"{lesson.slug} sin comprobación de fuentes.")
            if (
                not lesson.objective
                or not lesson.summary
                or "http" not in (lesson.references or "")
            ):
                problems.append(f"{lesson.slug} incompleta.")
            if lesson.cards.filter(is_active=True).count() < 2:
                problems.append(f"{lesson.slug} sin tarjetas.")
            questions = lesson.questions.filter(is_active=True)
            if questions.count() < 3:
                problems.append(f"{lesson.slug} sin ejercicios.")
            for question in questions:
                if not question.explanation:
                    problems.append(f"Pregunta sin explicación en {lesson.slug}.")
                correct = question.options.filter(is_correct=True).count()
                if question.qtype == "text" and correct < 1:
                    problems.append(f"Respuesta escrita sin aceptadas en {lesson.slug}.")
                if question.qtype != "text" and correct != 1:
                    problems.append(f"La pregunta de {lesson.slug} no tiene una sola correcta.")
    first = (
        Lesson.objects.filter(is_active=True, category__is_active=True)
        .order_by("category__order", "order")
        .first()
    )
    if first is None or first.slug != "u01-escalas":
        problems.append("La primera lección activa no es u01-escalas.")
    return problems
