ROLE_ACCESS = {
    "student": ("public", "student"),
    "professor": ("public", "student", "professor"),
    "admin": ("public", "student", "professor", "admin"),
}


def allowed_access_levels(role: str) -> list[str]:
    if role not in ROLE_ACCESS:
        raise ValueError("Unknown user role.")

    return list(ROLE_ACCESS[role])