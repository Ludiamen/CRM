"""T-33002: `User.kind`, право `collabs.use`, модуль и запреты гостю (FR-1189, FR-1200)."""
import pytest
from django.db import IntegrityError, transaction

from apps.core.models import LinkPurpose, OneTimeLink, User, UserKind, UserState
from apps.core.services import links, permissions, roles
from tests import factories, support
from tests.support import model

pytestmark = pytest.mark.django_db


def _guest(**extra):
    return support.make_employee(totp=False, kind=UserKind.GUEST, **extra)


def test_user_kind_defaults_to_employee_and_is_constrained():
    """FR-1189: вид по умолчанию сотрудник; ограничение и индекс из PLAN-033 на месте."""
    user = factories.make_user()
    assert user.kind == UserKind.EMPLOYEE
    assert {c.name for c in User._meta.constraints} >= {"core_user_kind_chk"}
    assert {i.name for i in User._meta.indexes} >= {"core_user_kind_idx"}
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(email=factories.new_email(), full_name="Неизвестный", kind="boss")


def test_collabs_use_permission_and_module_row():
    """FR-1200: право `collabs.use` (37-е) у администратора; строка модуля `collabs` с префиксом."""
    Permission, Role, PortalModule = (model("core.Permission"), model("core.Role"),
                                      model("core.PortalModule"))
    assert Permission.objects.count() == 37
    permission = Permission.objects.get(code="collabs.use")
    assert permission.title == "Создавать коллабы и приглашать гостей"
    admin = Role.objects.get(name=support.ADMIN_ROLE, is_builtin=True)
    assert permission in admin.permissions.all()
    module = PortalModule.objects.get(code="collabs")
    assert (module.title, module.order, module.is_system, module.enabled) == ("Коллабы", 5, False, True)
    assert module.url_prefixes == ["/collab/"]


def test_guest_has_no_roles_or_permissions_and_roles_cannot_be_assigned():
    """FR-1189: гость без ролей и прав; `set_user_roles` гостя отклоняет."""
    guest = _guest()
    admin_role = support.role_by_name(support.ADMIN_ROLE)
    guest.roles.add(admin_role)  # прямой обход, чтобы проверить вычисление прав
    guest.refresh_from_db()
    assert permissions.role_ids(guest) == frozenset()
    assert permissions.permissions_of(guest) == frozenset()
    assert permissions.has_permission(guest, "accounts.manage") is False
    guest_pks = {user.pk for user in permissions.users_with("accounts.manage")}
    assert guest.pk not in guest_pks
    with pytest.raises(roles.RoleError):
        roles.set_user_roles(guest, [admin_role], actor=guest)
    assert list(guest.roles.all()) == [admin_role], "неудачная попытка не меняет роли"


def test_password_reset_only_for_employees(monkeypatch):
    """FR-1189: восстановление пароля выдаётся и обменивается только сотруднику."""
    sent = []
    monkeypatch.setattr(links.mail, "send", lambda *args, **kwargs: sent.append(args))
    employee = support.make_employee(totp=False)
    guest = _guest()
    links.request_password_reset(guest.email, ip="198.51.100.201")
    assert not OneTimeLink.objects.filter(user=guest, purpose=LinkPurpose.RESET).exists()
    links.request_password_reset(employee.email, ip="198.51.100.202")
    assert OneTimeLink.objects.filter(user=employee, purpose=LinkPurpose.RESET).exists()
    assert sent and sent[0][1] == employee.email

    _link, code = factories.make_link(guest, purpose="reset")
    assert links.exchange(code, "reset") is None
    _employee_link, employee_code = factories.make_link(employee, purpose="reset")
    assert links.exchange(employee_code, "reset") is not None


def test_display_name_signs_guest_and_employee():
    """FR-1199: гость подписан «Гость», сотрудник — своим ФИО."""
    guest = _guest(full_name="Внешний Подрядчик")
    employee = support.make_employee(full_name="Иванов Иван", totp=False)
    assert guest.display_name == "Гость"
    assert employee.display_name == "Иванов Иван"
    assert guest.is_guest and not employee.is_guest