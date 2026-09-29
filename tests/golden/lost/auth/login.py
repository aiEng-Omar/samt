"""Login. The login function was here once; it was folded into
check_password during a refactor, and PROJECT_STATE.md still says it is done."""


def check_password(user: str, password: str) -> bool:
    return bool(user) and len(password) >= 8
