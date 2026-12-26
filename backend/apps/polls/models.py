"""Модели опросов (SPEC-029, FR-1123).

Опрос → вопросы → варианты; попытка голосования (`PollBallot`) отделена от
выбранных вариантов (`PollVote`), чтобы одна попытка на опрос и несколько
вариантов в вопросе уживались в одной схеме.
"""
from django.db import models
from django.db.models import Q

from apps.core.models._util import now


class Poll(models.Model):
    """Опрос: название, автор, режим анонимности, необязательный срок."""

    class Anonymity(models.TextChoices):
        NAMED = "named", "именованный"
        ANONYMOUS = "anonymous", "анонимный"

    author = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    title = models.CharField(max_length=200)
    anonymity = models.CharField(max_length=16, choices=Anonymity.choices)
    ends_at = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        ordering = ("-created_at", "-pk")
        indexes = [models.Index(fields=["ends_at", "-created_at"], name="polls_poll_list_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(anonymity__in=["named", "anonymous"]), name="polls_anonymity_chk"),
        ]


class PollQuestion(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="questions")
    text = models.CharField(max_length=300)
    multiple = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=100)

    class Meta:
        default_permissions = ()
        ordering = ("order", "pk")
        indexes = [models.Index(fields=["poll", "order"], name="polls_question_order_idx")]


class PollOption(models.Model):
    question = models.ForeignKey(PollQuestion, on_delete=models.CASCADE, related_name="options")
    text = models.CharField(max_length=200)
    feedback_item = models.ForeignKey("feedback.FeedbackItem", null=True, blank=True,
                                      on_delete=models.SET_NULL, related_name="poll_options")
    order = models.PositiveIntegerField(default=100)

    class Meta:
        default_permissions = ()
        ordering = ("order", "pk")
        indexes = [models.Index(fields=["question", "order"], name="polls_option_order_idx"),
                   models.Index(fields=["feedback_item"], name="polls_option_feedback_idx")]


class PollBallot(models.Model):
    """Одна попытка сотрудника на опрос (SPEC-029, FR-1128)."""

    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="ballots")
    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["poll", "user"], name="polls_ballot_poll_user")]


class PollVote(models.Model):
    """Выбранный вариант в попытке; одна пара «вопрос, вариант» на попытку."""

    ballot = models.ForeignKey(PollBallot, on_delete=models.CASCADE, related_name="votes")
    question = models.ForeignKey(PollQuestion, on_delete=models.CASCADE, related_name="+")
    option = models.ForeignKey(PollOption, on_delete=models.CASCADE, related_name="+")

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["ballot", "question", "option"], name="polls_vote_ballot_q_opt")]
        indexes = [models.Index(fields=["question", "option"], name="polls_vote_option_idx"),
                   models.Index(fields=["question"], name="polls_vote_question_idx")]