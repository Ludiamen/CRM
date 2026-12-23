"""Формы события (PLAN-016, T-16013)."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django import forms

from apps.core.widgets import PortalDateInput

from apps.core.models import User
from apps.org.models import Unit

from .models import Event, Room

MOSCOW = ZoneInfo("Europe/Moscow")


class UnitChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.name


class UnitsChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return obj.name


def _bootstrap(form) -> None:
    for field in form.fields.values():
        widget = field.widget
        if isinstance(widget, forms.CheckboxInput):
            widget.attrs.setdefault("class", "form-check-input")
        elif isinstance(widget, forms.Select):
            widget.attrs.setdefault("class", "form-select")
        else:
            widget.attrs.setdefault("class", "form-control")


class EventForm(forms.Form):
    expected_revision = forms.IntegerField(required=False, widget=forms.HiddenInput())
    kind = forms.ChoiceField(label="Календарь", choices=(
        ("user", "Личный"), ("unit", "Подразделение"), ("company", "Компания")))
    unit = UnitChoiceField(label="Подразделение", queryset=Unit.objects.none(), required=False)
    title = forms.CharField(label="Название", max_length=300)
    description = forms.CharField(label="Описание", max_length=10_000, required=False,
                                  widget=forms.Textarea(attrs={"rows": 4}))
    place = forms.CharField(label="Место", max_length=255, required=False)
    room = forms.ModelChoiceField(label="Переговорная", queryset=Room.objects.none(), required=False)
    date = forms.DateField(label="Дата", widget=PortalDateInput())
    start_time = forms.TimeField(label="Начало", widget=forms.TimeInput(attrs={"type": "time"}), required=False)
    end_time = forms.TimeField(label="Конец", widget=forms.TimeInput(attrs={"type": "time"}), required=False)
    all_day = forms.BooleanField(label="Весь день", required=False)
    recurrence = forms.ChoiceField(label="Повтор", choices=Event.Recurrence.choices, required=False)
    recurrence_until = forms.DateField(label="Повторять до", required=False, widget=PortalDateInput())
    participants = forms.ModelMultipleChoiceField(label="Участники", queryset=User.objects.none(),
                                                  required=False)
    units = UnitsChoiceField(label="Пригласить подразделения", queryset=Unit.objects.none(), required=False)

    def __init__(self, *args, event=None, actor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.event = event
        self.actor = actor
        people = User.objects.filter(state__in=("active", "blocked")).order_by("full_name", "pk")
        if actor is not None:
            people = people.exclude(pk=actor.pk)
        self.fields["participants"].queryset = people
        self.fields["units"].queryset = Unit.objects.order_by("path")
        self.fields["unit"].queryset = Unit.objects.order_by("path")
        self.fields["room"].queryset = Room.objects.filter(archived=False).order_by("name", "pk")
        if event is not None and event.room_id:
            self.fields["room"].queryset = Room.objects.filter(archived=False).order_by("name", "pk") | Room.objects.filter(pk=event.room_id)
        if event is not None:
            self.fields["kind"].initial = event.calendar.kind
            self.fields["kind"].disabled = True
            if event.calendar.owner_unit_id:
                self.fields["unit"].initial = event.calendar.owner_unit
        if event is not None and not self.is_bound:
            local_start = event.start_at.astimezone(MOSCOW)
            local_end = event.end_at.astimezone(MOSCOW)
            self.initial.update({
                "expected_revision": event.revision,
                "title": event.title, "description": event.description, "place": event.place,
                "date": local_start.date(), "start_time": local_start.time(),
                "end_time": local_end.time(), "all_day": event.all_day,
                "recurrence": event.recurrence, "recurrence_until": event.recurrence_until,
                "room": event.room,
                "participants": [row.user for row in event.participants.exclude(status="organizer")],
            })
        _bootstrap(self)

    def clean(self):
        data = super().clean()
        day = data.get("date")
        if not day:
            return data
        if data.get("all_day"):
            start = datetime.combine(day, time(0, 0), tzinfo=MOSCOW)
            end = start + timedelta(days=1)
        else:
            start_time, end_time = data.get("start_time"), data.get("end_time")
            if not start_time or not end_time:
                raise forms.ValidationError("Укажите время начала и окончания или отметьте «Весь день».")
            start = datetime.combine(day, start_time, tzinfo=MOSCOW)
            end = datetime.combine(day, end_time, tzinfo=MOSCOW)
            if end <= start:
                end = datetime.combine(day + timedelta(days=1), end_time, tzinfo=MOSCOW)
        data["start_at"], data["end_at"] = start, end
        data["recurrence_rule"] = data.get("recurrence") or "none"
        return data


class RoomForm(forms.Form):
    """Форма переговорной (PLAN-041, CAP-55)."""
    name = forms.CharField(label="Название", max_length=150)
    capacity = forms.IntegerField(label="Вместимость", min_value=1, max_value=1000)
    place = forms.CharField(label="Место", max_length=255, required=False)
    equipment = forms.CharField(label="Оборудование", max_length=1000, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _bootstrap(self)
