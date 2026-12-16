from django.urls import path

from apps.core.api.v1.kitchen_views import (
    KitchenDeviceDetailView,
    KitchenDeviceListView,
    KitchenIdentifyView,
    KitchenPeopleView,
)
from apps.core.api.v1.team_views import (
    InvitationAcceptView,
    InvitationPublicView,
    PasswordForgotView,
    PasswordResetView,
    TeamInvitationDetailView,
    TeamInvitationListView,
    TeamMemberDetailView,
    TeamMemberPinView,
    TeamMemberResetLinkView,
    TeamOperatorView,
    TeamView,
)
from apps.core.api.v1.views import (
    AuthStatusView,
    AuthOptionsView,
    HealthView,
    LegacyLoginView,
    OrganizationSettingsView,
    RegisterView,
    ServiceIngredientsView,
    ServiceOrderProposalView,
    ServiceMenuEntrySyncView,
    SiteDetailView,
    SiteListView,
)


urlpatterns = [
    path("health", HealthView.as_view(), name="health"),
    path("auth/login", LegacyLoginView.as_view(), name="auth-login"),
    path("auth/options", AuthOptionsView.as_view(), name="auth-options"),
    path("auth/register", RegisterView.as_view(), name="auth-register"),
    path("auth/status", AuthStatusView.as_view(), name="auth-status"),
    path("auth/invitations/accept", InvitationAcceptView.as_view(), name="auth-invitation-accept"),
    path("auth/invitations/<str:token>", InvitationPublicView.as_view(), name="auth-invitation"),
    path("auth/password/forgot", PasswordForgotView.as_view(), name="auth-password-forgot"),
    path("auth/password/reset", PasswordResetView.as_view(), name="auth-password-reset"),
    path("team/", TeamView.as_view(), name="team"),
    path("kitchen/devices/", KitchenDeviceListView.as_view(), name="kitchen-devices"),
    path("kitchen/devices/<uuid:device_id>/", KitchenDeviceDetailView.as_view(), name="kitchen-device"),
    path("kitchen/people", KitchenPeopleView.as_view(), name="kitchen-people"),
    path("kitchen/identify", KitchenIdentifyView.as_view(), name="kitchen-identify"),
    path("team/invitations/", TeamInvitationListView.as_view(), name="team-invitations"),
    path("team/invitations/<uuid:invitation_id>/", TeamInvitationDetailView.as_view(), name="team-invitation"),
    path("team/operators/", TeamOperatorView.as_view(), name="team-operators"),
    path("team/members/<uuid:member_id>/", TeamMemberDetailView.as_view(), name="team-member"),
    path("team/members/<uuid:member_id>/pin", TeamMemberPinView.as_view(), name="team-member-pin"),
    path("team/members/<uuid:member_id>/reset-link", TeamMemberResetLinkView.as_view(), name="team-member-reset-link"),
    path("organization/settings", OrganizationSettingsView.as_view(), name="organization-settings"),
    path("sites/", SiteListView.as_view(), name="site-list"),
    path("sites/<uuid:site_id>/", SiteDetailView.as_view(), name="site-detail"),
    path("servizio/menu-entries/sync", ServiceMenuEntrySyncView.as_view(), name="service-menu-entry-sync"),
    path("servizio/ingredients", ServiceIngredientsView.as_view(), name="service-ingredients"),
    path("servizio/order-proposal", ServiceOrderProposalView.as_view(), name="service-order-proposal"),
]
