import pytest
from fastapi import HTTPException

from app.api.auth import enforce_tenant, hash_key


def test_hash_deterministico():
    assert hash_key("abc") == hash_key("abc")
    assert hash_key("abc") != hash_key("abd")


def test_admin_escolhe_qualquer_tenant():
    caller = {"tenant": "global", "is_admin": True}
    assert enforce_tenant(caller, "acme") == "acme"


def test_cross_tenant_bloqueado_na_solicitacao():
    caller = {"tenant": "acme", "is_admin": False}
    with pytest.raises(HTTPException) as exc:
        enforce_tenant(caller, "outra-empresa")
    assert exc.value.status_code == 403


def test_recurso_de_outro_tenant_bloqueado():
    caller = {"tenant": "acme", "is_admin": False}
    with pytest.raises(HTTPException) as exc:
        enforce_tenant(caller, None, resource_tenant="contender")
    assert exc.value.status_code == 403


def test_tenant_efetivo_do_chamador():
    caller = {"tenant": "acme", "is_admin": False}
    assert enforce_tenant(caller, None) == "acme"
