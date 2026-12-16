from rest_framework.permissions import SAFE_METHODS, BasePermission

# Roles allowed to change data through the API. Owners and admins also manage people, sites, the
# organization and the invoice connectors (views that set `write_roles = ADMIN_ROLES`).
# Viewers and kitchen-only members (operator) only read in CookOps; the kitchen works in Traccia.
WRITE_ROLES = frozenset({"owner", "admin", "manager"})
ADMIN_ROLES = frozenset({"owner", "admin"})


class HasValidApiKey(BasePermission):
    """Authenticated session or integration key; writes limited by role.

    The role comes from the membership read at every request (see ApiKeyAuthentication), so a change made
    on the team page applies at once. The integration key and the shared historic access act as owner.
    """

    message = "Authentication credentials were not provided."

    def has_permission(self, request, view):
        if request.method == "OPTIONS":
            return True
        if not request.auth:
            return False
        if request.method in SAFE_METHODS:
            return True
        allowed = getattr(view, "write_roles", WRITE_ROLES)
        if getattr(request.user, "role", "") in allowed:
            return True
        self.message = "Your role does not allow this action."
        self.code = "role_forbidden"
        return False
