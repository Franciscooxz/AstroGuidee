from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.utils import timezone

from .models import Achievement, Card, Category, Lesson, Option, Question, ShopItem
from .services import norm_text

ICON_CHOICES = [
    ("", "— sin icono —"),
    ("sun", "Sol"),
    ("mercury", "Mercurio"),
    ("venus", "Venus"),
    ("earth", "Tierra"),
    ("mars", "Marte"),
    ("jupiter", "Jupiter"),
    ("saturn", "Saturno"),
    ("uranus", "Urano"),
    ("neptune", "Neptuno"),
    ("orbit", "Orbita"),
    ("star", "Estrella"),
    ("galaxy", "Galaxia"),
    ("blackhole", "Agujero negro"),
    ("atom", "Atomo"),
    ("planet", "Planeta"),
    ("cards", "Tarjetas"),
    ("quiz", "Quiz"),
    ("progress", "Progreso"),
    ("rocket", "Cohete"),
    ("coin", "Moneda"),
    ("flame", "Llama"),
]


class StyledForm(forms.ModelForm):
    """Aplica la clase .field a todos los widgets del panel."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            w = field.widget
            css = w.attrs.get("class", "")
            if isinstance(w, forms.CheckboxInput):
                w.attrs["class"] = (css + " check").strip()
            else:
                w.attrs["class"] = (css + " field").strip()
            if isinstance(w, forms.Textarea):
                w.attrs.setdefault("rows", 4)

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if isinstance(image, UploadedFile):
            if image.size > 5 * 1024 * 1024:
                raise forms.ValidationError("La imagen no debe superar 5 MB.")
            decoded = getattr(image, "image", None)
            if decoded and max(decoded.size) > 4096:
                raise forms.ValidationError("La imagen no debe superar 4096 píxeles por lado.")
        return image


class UnitForm(StyledForm):
    class Meta:
        model = Category
        fields = [
            "name",
            "subtitle",
            "description",
            "icon",
            "accent",
            "order",
            "difficulty",
            "stage",
            "status",
            "is_active",
        ]
        widgets = {"icon": forms.Select(choices=ICON_CHOICES)}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.fields["status"].initial = "draft"

    def clean(self):
        data = super().clean()
        if data.get("status") == "published":
            lessons = list(self.instance.lessons.filter(is_active=True)) if self.instance.pk else []
            if not lessons:
                self.add_error("status", "Añade lecciones antes de publicar la unidad.")
            for lesson in lessons:
                if (
                    not all(
                        [lesson.objective, lesson.summary, lesson.references, lesson.source_checked]
                    )
                    or lesson.review_state == "unverified"
                ):
                    self.add_error(
                        "status", f"Revisa objetivos, fuentes y fecha de {lesson.title}."
                    )
                for question in lesson.questions.filter(is_active=True).prefetch_related("options"):
                    options = list(question.options.all())
                    correct = sum(o.is_correct for o in options)
                    if (
                        not question.explanation
                        or (question.qtype == "text" and (not options or correct != len(options)))
                        or (question.qtype != "text" and (len(options) < 2 or correct != 1))
                    ):
                        self.add_error(
                            "status", f"Corrige las preguntas de {lesson.title} antes de publicar."
                        )
        return data


class LessonForm(StyledForm):
    class Meta:
        model = Lesson
        fields = [
            "category",
            "title",
            "subtitle",
            "objective",
            "prerequisites",
            "summary",
            "connections",
            "references",
            "source_checked",
            "review_state",
            "duration_min",
            "icon",
            "order",
            "is_active",
        ]
        widgets = {"icon": forms.Select(choices=ICON_CHOICES)}

    def clean(self):
        data = super().clean()
        checked = data.get("source_checked")
        if checked and checked > timezone.localdate():
            self.add_error("source_checked", "La comprobación no puede tener una fecha futura.")
        if data.get("review_state") in {"sources_checked", "expert_reviewed"}:
            for field in ("objective", "summary", "references", "source_checked"):
                if not data.get(field):
                    self.add_error(field, "Completa este campo para indicar que fue revisada.")
        return data


class CardForm(StyledForm):
    class Meta:
        model = Card
        fields = [
            "lesson",
            "title",
            "subtitle",
            "summary",
            "content",
            "fun_fact",
            "icon",
            "image",
            "image_credit",
            "order",
            "is_active",
        ]
        widgets = {"icon": forms.Select(choices=ICON_CHOICES)}


class QuestionForm(StyledForm):
    class Meta:
        model = Question
        fields = ["lesson", "text", "qtype", "explanation", "image", "order", "is_active"]


class OptionForm(StyledForm):
    class Meta:
        model = Option
        fields = ["text", "is_correct", "order"]


class ValidatedOptions(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        rows = [
            form.cleaned_data
            for form in self.forms
            if form.cleaned_data
            and not form.cleaned_data.get("DELETE")
            and form.cleaned_data.get("text")
        ]
        correct = sum(bool(row.get("is_correct")) for row in rows)
        labels = [norm_text(row["text"]) for row in rows]
        if len(labels) != len(set(labels)):
            raise forms.ValidationError("No repitas opciones o respuestas equivalentes.")
        if self.instance.qtype == "text":
            if not rows or correct != len(rows):
                raise forms.ValidationError(
                    "Escribe al menos una respuesta aceptada y marca todas como correctas."
                )
        elif len(rows) < 2 or correct != 1:
            raise forms.ValidationError(
                "Una pregunta de selección necesita al menos dos opciones y exactamente una correcta."
            )
        if self.instance.qtype == "truefalse" and set(labels) != {"verdadero", "falso"}:
            raise forms.ValidationError("Verdadero/falso requiere exactamente esas dos opciones.")


OptionFormSet = inlineformset_factory(
    Question,
    Option,
    form=OptionForm,
    formset=ValidatedOptions,
    extra=4,
    can_delete=True,
    min_num=1,
    validate_min=True,
)


class ShopItemForm(StyledForm):
    class Meta:
        model = ShopItem
        fields = ["name", "key", "description", "icon", "price", "effect", "order", "is_active"]
        widgets = {"icon": forms.Select(choices=ICON_CHOICES)}


class AchievementForm(StyledForm):
    class Meta:
        model = Achievement
        fields = [
            "name",
            "key",
            "description",
            "icon",
            "condition_type",
            "threshold",
            "order",
            "is_active",
        ]
        widgets = {"icon": forms.Select(choices=ICON_CHOICES)}
