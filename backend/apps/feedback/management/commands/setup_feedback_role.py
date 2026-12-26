"""Создание роли «Развитие портала» и назначение её Василькову М. В. (SPEC-045 FR-1309)."""
from django.core.management.base import BaseCommand, CommandError

from apps.core.models import Permission, Role, User, UserKind, UserState
from apps.core.services import roles as role_service

ROLE_NAME = "Развитие портала"
PERMISSION = "feedback.manage"
EMAIL_PREFIX = "vasilkov@"


class Command(BaseCommand):
    help = "Идемпотентно создаёт не встроенную роль «Развитие портала» и назначает её Василькову."

    def handle(self, *args, **options):
        if not Permission.objects.filter(code=PERMISSION).exists():
            raise CommandError(f"Нет права {PERMISSION}: примените миграции.")
        actor = next((user for user in User.objects.filter(kind=UserKind.EMPLOYEE, state=UserState.ACTIVE)
                      .order_by("pk") if role_service.is_active_admin(user)), None)
        role = Role.objects.filter(name=ROLE_NAME).first()
        if role is None:
            role = role_service.create_role(ROLE_NAME, [PERMISSION], actor=actor)
            self.stdout.write(f"роль создана: {ROLE_NAME}")
        elif role.is_builtin:
            raise CommandError(f"Роль «{ROLE_NAME}» встроенная — её менять нельзя.")
        else:
            codes = role_service.permission_codes(role)
            if PERMISSION not in codes:
                role_service.update_role(role, role.name, [*codes, PERMISSION], actor=actor)
                self.stdout.write(f"роль дополнена правом {PERMISSION}: {ROLE_NAME}")
            else:
                self.stdout.write(f"роль уже есть: {ROLE_NAME}")

        matches = list(User.objects.filter(kind=UserKind.EMPLOYEE, email__istartswith=EMAIL_PREFIX)
                       .exclude(state=UserState.DISMISSED).order_by("pk"))
        if len(matches) != 1:
            raise CommandError(f"Ожидался один сотрудник с почтой на {EMAIL_PREFIX}, найдено: {len(matches)}.")
        target = matches[0]
        current = list(target.roles.order_by("name"))
        if role in current:
            self.stdout.write(f"роль уже назначена: {target.email} (pk {target.pk})")
            return
        role_service.set_user_roles(target, [*current, role], actor=actor)
        self.stdout.write(f"роль назначена: {target.email} (pk {target.pk}), прежние роли сохранены")
