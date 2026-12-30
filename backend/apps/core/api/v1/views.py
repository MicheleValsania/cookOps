from datetime import date
from decimal import Decimal
import re
import secrets
import unicodedata
import uuid

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404
from django.utils.text import slugify
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.v1.serializers import (
    ServiceMenuEntrySerializer,
    ServiceMenuEntrySyncSerializer,
    SiteSerializer,
    SiteWriteSerializer,
)
from apps.core.models import Organization, OrganizationMembership, ServiceMenuEntry, Site
from apps.core import org_settings
from apps.core.services import outbound_email
from apps.core.api.permissions import ADMIN_ROLES
from apps.core.api.tenancy import get_tenant_site, organization_id_for
from apps.core.services.order_proposal import build_order_proposal, parse_need_lines
from apps.core.services.service_order_list import FichesUnavailable, PlannedDish, build_service_order_list
from apps.integration.models import RecipeSnapshot
from apps.core.api.client_ip import attempt_cache_key
from apps.core.api.tokens import access_token_ttl, issue_access_token, legacy_login_passwords

PERMANENT_SERVICE_DATE = date(1900, 1, 1)
SCHEDULE_PERMANENT = "permanent"
SCHEDULE_DATE_SPECIFIC = "date_specific"
SCHEDULE_RECURRING_WEEKLY = "recurring_weekly"
SUPPORTED_SCHEDULE_MODES = {
    SCHEDULE_PERMANENT,
    SCHEDULE_DATE_SPECIFIC,
    SCHEDULE_RECURRING_WEEKLY,
}


class HealthView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        return Response({"status": "ok", "service": "cookops", "version": "v1"})


class LegacyLoginView(APIView):
    authentication_classes = []
    permission_classes = []

    def post(self, request):
        attempt_key = attempt_cache_key("cookops-login", request)
        attempts = int(cache.get(attempt_key, 0) or 0)
        if attempts >= 5:
            return Response(
                {"detail": "Too many login attempts. Try again later."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        payload = request.data or {}
        email = str(payload.get("email") or "").strip().lower()
        password = str(payload.get("password") or "")
        remember = str(payload.get("remember") or "").lower() in {"1", "true", "yes", "on"}
        membership = None
        if email:
            user = get_user_model().objects.filter(email__iexact=email, is_active=True).first()
            if user and user.check_password(password):
                membership = (
                    OrganizationMembership.objects.select_related("organization")
                    .filter(user=user, is_active=True, organization__is_active=True)
                    .order_by("created_at")
                    .first()
                )
        else:
            matched = bool(password) and settings.COOKOPS_LEGACY_LOGIN_ENABLED and any(
                secrets.compare_digest(password.encode("utf-8"), accepted.encode("utf-8"))
                for accepted in legacy_login_passwords()
            )
            if matched:
                organization = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)

        if (email and not membership) or (not email and not matched):
            cache.set(attempt_key, attempts + 1, timeout=15 * 60)
            return Response({"detail": "Invalid credentials."}, status=status.HTTP_401_UNAUTHORIZED)

        cache.delete(attempt_key)
        if membership:
            organization = membership.organization
            user = membership.user
            role = membership.role
            kind = "personal"
        else:
            user = None
            role = "owner"
            kind = "legacy"
        token = issue_access_token(
            organization_id=organization.id,
            user_id=getattr(user, "id", None),
            role=role,
            kind=kind,
            remember=remember,
            # Personal sessions follow the user's password hash, shared ones the shared password.
            credential=user.password if user else password,
        )
        return Response(
            {
                "token": token,
                "expires_in": access_token_ttl(remember),
                "remember": remember,
                "organization": {
                    "id": str(organization.id),
                    "name": organization.name,
                    "slug": organization.slug,
                },
                "user": (
                    {"id": user.id, "email": user.email, "name": user.get_full_name(), "role": role}
                    if user
                    else None
                ),
            }
        )


class AuthOptionsView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        return Response(
            {
                "registration_enabled": settings.COOKOPS_REGISTRATION_ENABLED,
                "legacy_login_enabled": settings.COOKOPS_LEGACY_LOGIN_ENABLED,
                # Password reset by e-mail; otherwise an owner or admin creates the link from the team page.
                "email_enabled": outbound_email.is_enabled(),
            }
        )


class RegisterView(APIView):
    authentication_classes = []
    permission_classes = []

    def post(self, request):
        if not settings.COOKOPS_REGISTRATION_ENABLED:
            return Response({"code": "registration_disabled"}, status=status.HTTP_403_FORBIDDEN)

        attempt_key = attempt_cache_key("cookops-register", request)
        attempts = int(cache.get(attempt_key, 0) or 0)
        if attempts >= 5:
            return Response({"code": "rate_limited"}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        payload = request.data or {}
        invite_code = str(payload.get("invite_code") or "").strip()
        if not secrets.compare_digest(
            invite_code.encode("utf-8"),
            settings.COOKOPS_REGISTRATION_INVITE_CODE.encode("utf-8"),
        ):
            cache.set(attempt_key, attempts + 1, timeout=15 * 60)
            return Response({"code": "invalid_invite"}, status=status.HTTP_403_FORBIDDEN)

        email = str(payload.get("email") or "").strip().lower()
        password = str(payload.get("password") or "")
        display_name = str(payload.get("display_name") or "").strip()
        organization_name = str(payload.get("organization_name") or "").strip()
        try:
            validate_email(email)
        except DjangoValidationError:
            return Response({"code": "invalid_registration"}, status=status.HTTP_400_BAD_REQUEST)
        if len(password) < 12 or len(display_name) < 2 or len(organization_name) < 2:
            return Response({"code": "invalid_registration"}, status=status.HTTP_400_BAD_REQUEST)

        User = get_user_model()
        if User.objects.filter(username__iexact=email).exists() or User.objects.filter(email__iexact=email).exists():
            return Response({"code": "account_exists"}, status=status.HTTP_409_CONFLICT)

        name_parts = display_name.split(maxsplit=1)
        slug_base = slugify(organization_name)[:100] or "organization"
        try:
            with transaction.atomic():
                organization = Organization.objects.create(
                    name=organization_name,
                    slug=f"{slug_base}-{uuid.uuid4().hex[:6]}",
                )
                user = User.objects.create_user(
                    username=email,
                    email=email,
                    password=password,
                    first_name=name_parts[0],
                    last_name=name_parts[1] if len(name_parts) > 1 else "",
                )
                membership = OrganizationMembership.objects.create(
                    organization=organization,
                    user=user,
                    role=OrganizationMembership.Role.OWNER,
                )
        except IntegrityError:
            return Response({"code": "account_exists"}, status=status.HTTP_409_CONFLICT)

        cache.delete(attempt_key)
        token = issue_access_token(
            organization_id=organization.id,
            user_id=user.id,
            role=membership.role,
            kind="personal",
        )
        return Response(
            {
                "token": token,
                "expires_in": settings.COOKOPS_SESSION_TTL_SECONDS,
                "organization": {
                    "id": str(organization.id),
                    "name": organization.name,
                    "slug": organization.slug,
                },
                "user": {
                    "id": user.id,
                    "email": user.email,
                    "name": user.get_full_name(),
                    "role": membership.role,
                },
            },
            status=status.HTTP_201_CREATED,
        )


class AuthStatusView(APIView):
    def get(self, request):
        return Response(
            {
                "authenticated": True,
                "organization": {
                    "id": str(request.user.organization_id),
                    "name": request.user.organization.name,
                    "slug": request.user.organization.slug,
                },
                "role": request.user.role,
                "kind": request.user.kind,
                "device": (
                    {"id": str(request.user.device.id), "label": request.user.device.label}
                    if getattr(request.user, "device", None)
                    else None
                ),
                "user": (
                    {
                        "id": request.user.user.id,
                        "email": request.user.user.email,
                        "name": request.user.user.get_full_name(),
                    }
                    if request.user.user
                    else None
                ),
            }
        )


class SiteListView(APIView):
    write_roles = ADMIN_ROLES

    def get(self, request):
        include_inactive = request.query_params.get("include_inactive") in {"1", "true", "True"}
        queryset = Site.objects.filter(organization_id=request.user.organization_id)
        if not include_inactive:
            queryset = queryset.filter(is_active=True)
        queryset = queryset.order_by("name")
        return Response(SiteSerializer(queryset, many=True).data)

    def post(self, request):
        serializer = SiteWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        site = serializer.save(organization_id=request.user.organization_id)
        return Response(SiteSerializer(site).data, status=status.HTTP_201_CREATED)


# The phrase is shown in the user's language; any supported language is accepted, ignoring case and accents.
SITE_DELETE_CONFIRMATIONS = {"ELIMINA DEFINITIVAMENTE", "SUPPRIMER DEFINITIVEMENT", "DELETE PERMANENTLY"}


def _normalize_confirmation(value) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(text.upper().split())


class SiteDetailView(APIView):
    write_roles = ADMIN_ROLES

    def patch(self, request, site_id):
        site = get_object_or_404(Site, id=site_id, organization_id=request.user.organization_id)
        serializer = SiteWriteSerializer(site, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(SiteSerializer(site).data)

    def delete(self, request, site_id):
        site = get_object_or_404(Site, id=site_id, organization_id=request.user.organization_id)
        confirmation = _normalize_confirmation((request.data or {}).get("confirm_text", ""))
        if confirmation not in SITE_DELETE_CONFIRMATIONS:
            return Response(
                {
                    "code": "invalid_confirmation",
                    "detail": "Invalid confirmation. Type the phrase shown in the dialog to delete the site.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            with transaction.atomic():
                site.delete()
        except ProtectedError as exc:
            # Invoices, receipts, documents, lots, sales... must be kept: the site can only be deactivated.
            blocking = {}
            for obj in exc.protected_objects:
                label = obj._meta.label_lower
                blocking[label] = blocking.get(label, 0) + 1
            return Response(
                {
                    "code": "site_has_records",
                    "detail": "This site has records that must be kept; deactivate it instead.",
                    "blocking": blocking,
                },
                status=status.HTTP_409_CONFLICT,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ServiceMenuEntrySyncView(APIView):
    @staticmethod
    def _resolve_recipe_category_for_entry(entry: ServiceMenuEntry) -> str:
        if entry.fiche_product_id:
            snap = (
                RecipeSnapshot.objects.filter(
                    organization_id=entry.site.organization_id,
                    fiche_product_id=entry.fiche_product_id,
                )
                .order_by("-source_updated_at", "-created_at")
                .first()
            )
            if snap and snap.category:
                return str(snap.category).strip()
        title = (entry.title or "").strip()
        if not title:
            return ""
        snapshots = RecipeSnapshot.objects.filter(organization_id=entry.site.organization_id)
        snap = snapshots.filter(title__iexact=title).order_by("-source_updated_at", "-created_at").first()
        if snap and snap.category:
            return str(snap.category).strip()
        snap = snapshots.filter(title__icontains=title).order_by("-source_updated_at", "-created_at").first()
        if snap and snap.category:
            return str(snap.category).strip()
        return ""

    @classmethod
    def _enrich_entries_recipe_category(cls, entries: list[ServiceMenuEntry]):
        for entry in entries:
            metadata = entry.metadata if isinstance(entry.metadata, dict) else {}
            if metadata.get("item_kind") == "product":
                continue
            current = str(metadata.get("recipe_category") or "").strip()
            if current:
                continue
            resolved = cls._resolve_recipe_category_for_entry(entry)
            if not resolved:
                continue
            try:
                resolved = ServiceIngredientsView._canonicalize_category(resolved)
            except NameError:
                pass
            next_meta = dict(metadata)
            next_meta["recipe_category"] = resolved
            entry.metadata = next_meta

    @staticmethod
    def _parse_iso_date(raw_value):
        if not raw_value:
            return None
        if isinstance(raw_value, date):
            return raw_value
        try:
            return date.fromisoformat(str(raw_value))
        except ValueError:
            return None

    @staticmethod
    def _normalize_weekdays(raw_value):
        if raw_value is None:
            return []
        if isinstance(raw_value, (int, str)):
            raw_items = [raw_value]
        elif isinstance(raw_value, list):
            raw_items = raw_value
        else:
            return []

        aliases = {
            "mon": 0,
            "monday": 0,
            "lun": 0,
            "lunedì": 0,
            "lunedi": 0,
            "tue": 1,
            "tuesday": 1,
            "mar": 1,
            "martedì": 1,
            "martedi": 1,
            "wed": 2,
            "wednesday": 2,
            "mer": 2,
            "mercoledì": 2,
            "mercoledi": 2,
            "thu": 3,
            "thursday": 3,
            "gio": 3,
            "giovedì": 3,
            "giovedi": 3,
            "fri": 4,
            "friday": 4,
            "ven": 4,
            "venerdì": 4,
            "venerdi": 4,
            "sat": 5,
            "saturday": 5,
            "sab": 5,
            "sun": 6,
            "sunday": 6,
            "dom": 6,
            "domenica": 6,
        }

        normalized = set()
        for item in raw_items:
            if isinstance(item, int):
                if 0 <= item <= 6:
                    normalized.add(item)
                elif 1 <= item <= 7:
                    normalized.add(item - 1)
                continue
            raw = str(item).strip().lower()
            if raw.isdigit():
                value = int(raw)
                if 0 <= value <= 6:
                    normalized.add(value)
                elif 1 <= value <= 7:
                    normalized.add(value - 1)
                continue
            mapped = aliases.get(raw)
            if mapped is not None:
                normalized.add(mapped)
        return sorted(normalized)

    @classmethod
    def _resolve_schedule_mode(cls, entry: ServiceMenuEntry):
        metadata = entry.metadata if isinstance(entry.metadata, dict) else {}
        schedule_mode = str(metadata.get("schedule_mode") or "").strip().lower()
        if schedule_mode in SUPPORTED_SCHEDULE_MODES:
            return schedule_mode
        if entry.service_date == PERMANENT_SERVICE_DATE:
            return SCHEDULE_PERMANENT
        if entry.space_key.startswith("carta"):
            return SCHEDULE_PERMANENT
        return SCHEDULE_DATE_SPECIFIC

    @classmethod
    def _is_entry_applicable_for_date(cls, entry: ServiceMenuEntry, target_date: date):
        metadata = entry.metadata if isinstance(entry.metadata, dict) else {}
        schedule_mode = cls._resolve_schedule_mode(entry)
        valid_from = cls._parse_iso_date(metadata.get("valid_from"))
        valid_to = cls._parse_iso_date(metadata.get("valid_to"))

        if valid_from and target_date < valid_from:
            return False
        if valid_to and target_date > valid_to:
            return False

        if schedule_mode == SCHEDULE_RECURRING_WEEKLY:
            weekdays = cls._normalize_weekdays(metadata.get("weekdays"))
            if weekdays and target_date.weekday() not in weekdays:
                return False
            return True
        if schedule_mode == SCHEDULE_PERMANENT:
            return True
        return entry.service_date == target_date

    @classmethod
    def _get_effective_entries(cls, site_id, target_date: date):
        dated_entries = list(
            ServiceMenuEntry.objects.filter(site_id=site_id, service_date=target_date, is_active=True).order_by(
                "space_key", "sort_order", "title"
            )
        )
        permanent_entries = list(
            ServiceMenuEntry.objects.filter(site_id=site_id, service_date=PERMANENT_SERVICE_DATE, is_active=True).order_by(
                "space_key", "sort_order", "title"
            )
        )
        legacy_card_entries: list[ServiceMenuEntry] = []
        if not permanent_entries:
            latest_legacy_date = (
                ServiceMenuEntry.objects.filter(site_id=site_id, is_active=True, space_key__startswith="carta")
                .exclude(service_date=PERMANENT_SERVICE_DATE)
                .order_by("-service_date")
                .values_list("service_date", flat=True)
                .first()
            )
            if latest_legacy_date:
                legacy_card_entries = list(
                    ServiceMenuEntry.objects.filter(
                        site_id=site_id,
                        service_date=latest_legacy_date,
                        is_active=True,
                        space_key__startswith="carta",
                    ).order_by("space_key", "sort_order", "title")
                )

        deduped: dict[tuple[str, str, str, str], ServiceMenuEntry] = {}
        for entry in permanent_entries + legacy_card_entries + dated_entries:
            if cls._is_entry_applicable_for_date(entry, target_date):
                key = (
                    (entry.space_key or "").strip().lower(),
                    (entry.section or "").strip().lower(),
                    (entry.title or "").strip().lower(),
                    str(entry.fiche_product_id or "").strip().lower(),
                )
                # Iteration order keeps dated entries last, so they override permanent/legacy duplicates.
                deduped[key] = entry
        return list(deduped.values())

    def get(self, request):
        site_id = request.query_params.get("site")
        service_date = request.query_params.get("date")
        if not site_id or not service_date:
            return Response({"detail": "Query params 'site' and 'date' are required."}, status=status.HTTP_400_BAD_REQUEST)

        parsed_service_date = self._parse_iso_date(service_date)
        if not parsed_service_date:
            return Response({"detail": "Query param 'date' must be YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)

        get_object_or_404(Site, id=site_id, organization_id=request.user.organization_id)
        effective_entries = self._get_effective_entries(site_id, parsed_service_date)
        self._enrich_entries_recipe_category(effective_entries)
        return Response({"count": len(effective_entries), "entries": ServiceMenuEntrySerializer(effective_entries, many=True).data})

    @transaction.atomic
    def post(self, request):
        serializer = ServiceMenuEntrySyncSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        site = get_object_or_404(
            Site,
            id=serializer.validated_data["site_id"],
            organization_id=request.user.organization_id,
        )
        service_date = serializer.validated_data["service_date"]
        entries = serializer.validated_data["entries"]

        permanent_entries_payload = []
        dated_entries_payload = []
        for item in entries:
            metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
            schedule_mode = str(metadata.get("schedule_mode") or "").strip().lower()
            if schedule_mode not in SUPPORTED_SCHEDULE_MODES:
                schedule_mode = SCHEDULE_PERMANENT if item.get("space_key", "").startswith("carta") else SCHEDULE_DATE_SPECIFIC
                metadata = {**metadata, "schedule_mode": schedule_mode}
                item = {**item, "metadata": metadata}

            if schedule_mode in {SCHEDULE_PERMANENT, SCHEDULE_RECURRING_WEEKLY}:
                permanent_entries_payload.append(item)
            else:
                dated_entries_payload.append(item)

        ServiceMenuEntry.objects.filter(site=site, service_date=PERMANENT_SERVICE_DATE).delete()
        ServiceMenuEntry.objects.filter(site=site, service_date=service_date).delete()

        permanent_instances = [
            ServiceMenuEntry(
                site=site,
                service_date=PERMANENT_SERVICE_DATE,
                space_key=item["space_key"],
                section=item.get("section") or None,
                title=item["title"],
                fiche_product_id=item.get("fiche_product_id"),
                expected_qty=item.get("expected_qty") or Decimal("0"),
                sort_order=item.get("sort_order", 0),
                is_active=item.get("is_active", True),
                metadata=item.get("metadata") or {},
            )
            for item in permanent_entries_payload
        ]
        dated_instances = [
            ServiceMenuEntry(
                site=site,
                service_date=service_date,
                space_key=item["space_key"],
                section=item.get("section") or None,
                title=item["title"],
                fiche_product_id=item.get("fiche_product_id"),
                expected_qty=item.get("expected_qty") or Decimal("0"),
                sort_order=item.get("sort_order", 0),
                is_active=item.get("is_active", True),
                metadata=item.get("metadata") or {},
            )
            for item in dated_entries_payload
        ]

        if permanent_instances:
            ServiceMenuEntry.objects.bulk_create(permanent_instances)
        if dated_instances:
            ServiceMenuEntry.objects.bulk_create(dated_instances)

        effective_entries = self._get_effective_entries(site.id, service_date)
        self._enrich_entries_recipe_category(effective_entries)
        return Response(
            {
                "site": str(site.id),
                "service_date": service_date,
                "count": len(effective_entries),
                "entries": ServiceMenuEntrySerializer(effective_entries, many=True).data,
            },
            status=status.HTTP_201_CREATED,
        )


class ServiceIngredientsView(APIView):
    CATEGORY_CANONICAL_MAP = {
        "entree": "Entrees",
        "entrees": "Entrees",
        "antipasti": "Entrees",
        "starter": "Entrees",
        "starters": "Entrees",
        "pates": "Pates et risotto",
        "pasta": "Pates et risotto",
        "pastas": "Pates et risotto",
        "risotto": "Pates et risotto",
        "risotti": "Pates et risotto",
        "pates et risotto": "Pates et risotto",
        "pates risotto": "Pates et risotto",
        "pizza": "Pizzas",
        "pizzas": "Pizzas",
        "dessert": "Desserts",
        "desserts": "Desserts",
        "dolci": "Desserts",
        "sauce": "Sauces",
        "sauces": "Sauces",
        "special": "Speciali",
        "specials": "Speciali",
        "speciale": "Speciali",
        "speciali": "Speciali",
        "fuori menu": "Fuori menu",
        "hors carte": "Fuori menu",
        "burger": "Burger",
        "burgers": "Burger",
    }

    @staticmethod
    def _resolve_snapshot_for_entry(entry: ServiceMenuEntry):
        if entry.fiche_product_id:
            snapshot = (
                RecipeSnapshot.objects.filter(
                    organization_id=entry.site.organization_id,
                    fiche_product_id=entry.fiche_product_id,
                )
                .order_by("-source_updated_at", "-created_at")
                .first()
            )
            if snapshot:
                return snapshot

        title = (entry.title or "").strip()
        if not title:
            return None
        snapshots = RecipeSnapshot.objects.filter(organization_id=entry.site.organization_id)
        snapshot = snapshots.filter(title__iexact=title).order_by("-source_updated_at", "-created_at").first()
        if snapshot:
            return snapshot
        return snapshots.filter(title__icontains=title).order_by("-source_updated_at", "-created_at").first()

    @staticmethod
    def _parse_iso_date(raw_value):
        if not raw_value:
            return None
        if isinstance(raw_value, date):
            return raw_value
        try:
            return date.fromisoformat(str(raw_value))
        except ValueError:
            return None

    @classmethod
    def _is_entry_valid_for_service_date(cls, entry: ServiceMenuEntry, service_date: date):
        return ServiceMenuEntrySyncView._is_entry_applicable_for_date(entry, service_date)

    @staticmethod
    def _clean_key(value: str) -> str:
        return (value or "").strip().lower()

    @staticmethod
    def _normalize_text(value: str) -> str:
        cleaned = unicodedata.normalize("NFKD", value or "")
        cleaned = "".join(ch for ch in cleaned if not unicodedata.combining(ch))
        cleaned = cleaned.lower()
        cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
        return re.sub(r"\s+", " ", cleaned).strip()

    @staticmethod
    def _extract_snapshot_category(snapshot) -> str:
        payload = snapshot.payload if isinstance(snapshot.payload, dict) else {}
        recipe_part = payload.get("recipe") if isinstance(payload.get("recipe"), dict) else {}
        data_part = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        candidates = [
            payload.get("category"),
            payload.get("section"),
            payload.get("menu_category"),
            payload.get("family"),
            payload.get("rubrique"),
            recipe_part.get("category"),
            data_part.get("category"),
        ]
        for item in candidates:
            value = str(item or "").strip()
            if value:
                return value
        return ""

    @classmethod
    def _canonicalize_category(cls, raw_value: str | None) -> str:
        text = str(raw_value or "").strip()
        if not text:
            return ""
        normalized = cls._normalize_text(text)
        return cls.CATEGORY_CANONICAL_MAP.get(normalized, text)

    def get(self, request):
        site_id = request.query_params.get("site")
        service_date = request.query_params.get("date")
        view_mode = request.query_params.get("view", "supplier")

        if not site_id or not service_date:
            return Response({"detail": "Query params 'site' and 'date' are required."}, status=status.HTTP_400_BAD_REQUEST)

        parsed_service_date = self._parse_iso_date(service_date)
        if not parsed_service_date:
            return Response({"detail": "Query param 'date' must be YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)

        get_object_or_404(Site, id=site_id, organization_id=request.user.organization_id)
        entries = ServiceMenuEntrySyncView._get_effective_entries(site_id, parsed_service_date)
        if not entries:
            return Response({"view": view_mode, "rows": [], "warnings": ["Nessuna voce menu attiva per data/sede selezionata."]})

        warnings: list[str] = []
        dishes: list[PlannedDish] = []
        for entry in entries:
            if not self._is_entry_valid_for_service_date(entry, parsed_service_date):
                continue
            snapshot = self._resolve_snapshot_for_entry(entry)
            # The fiche found (by id, else by title) wins over an id that no longer exists in Fiches.
            fiche_id = (snapshot.fiche_product_id if snapshot else None) or entry.fiche_product_id
            if not fiche_id:
                warnings.append(f"'{entry.title}': nessuna fiche trovata (uuid/titolo).")
                continue
            planned_portions = entry.expected_qty or Decimal("0")
            if planned_portions <= 0:
                warnings.append(f"'{entry.title}': porzioni previste non indicate (> 0).")
                continue
            recipe_portions = snapshot.portions if snapshot and snapshot.portions and snapshot.portions > 0 else None
            category = self._canonicalize_category(self._extract_snapshot_category(snapshot)) if snapshot else ""
            dishes.append(
                PlannedDish(
                    key=str(entry.id),
                    fiche_id=str(fiche_id),
                    portions=planned_portions,
                    row={
                        "space": entry.space_key,
                        "section": entry.section,
                        "recipe_category": category or entry.section,
                        "title": entry.title,
                        "expected_qty": str(planned_portions),
                        "recipe_portions": str(recipe_portions) if recipe_portions else None,
                    },
                )
            )

        try:
            result = build_service_order_list(request.user.organization_id, dishes)
        except FichesUnavailable as exc:
            return Response(
                {"detail": f"Lista non disponibile: {exc}", "warnings": warnings},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        payload = {
            "view": "recipe" if view_mode == "recipe" else "supplier",
            "rows": result.rows if view_mode == "recipe" else result.supplier_rows,
            "warnings": warnings + result.warnings,
            "source": result.source,
            "computed_at": result.computed_at,
        }
        return Response(payload)


class ServiceOrderProposalView(APIView):
    """Stock and pack sizes next to the purchase needs of the Comande page; the chef decides the order."""

    def post(self, request):
        stock_site_id = str(request.data.get("stock_site") or "").strip()
        if not stock_site_id:
            return Response({"detail": "stock_site obbligatorio."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            uuid.UUID(stock_site_id)
        except ValueError:
            return Response({"detail": "stock_site non valido."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            lines = parse_need_lines(request.data.get("lines"))
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        stock_site = get_tenant_site(request, id=stock_site_id)
        return Response(build_order_proposal(organization_id_for(request), stock_site, lines))


class SetupStatusView(APIView):
    """GET the «Mise en route» steps of the organization and of a site (?site=), computed from the data."""

    def get(self, request):
        from apps.core.setup_status import setup_status

        organization = get_object_or_404(Organization, pk=organization_id_for(request))
        site_id = (request.query_params.get("site") or "").strip()
        site = Site.objects.filter(organization=organization, pk=site_id).first() if site_id else None
        if site is None:
            return Response({"detail": "site is required (a site of the organization)."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(setup_status(organization, site))


class OrganizationSettingsView(APIView):
    # Organization options (e.g. "subtract the stock" in orders) are set by owners and admins.
    write_roles = ADMIN_ROLES

    """GET / PATCH the working preferences of the current organization (allowed keys only)."""

    def _organization(self, request):
        return get_object_or_404(Organization, pk=organization_id_for(request))

    def get(self, request):
        return Response(org_settings.read(self._organization(request)))

    def patch(self, request):
        try:
            return Response(org_settings.update(self._organization(request), request.data))
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

