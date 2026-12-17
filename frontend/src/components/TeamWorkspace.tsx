import { useCallback, useEffect, useState, type FormEvent } from "react";
import { apiFetch } from "../api/client";
import { readApiError } from "../api/errors";
import type { NoticeTone } from "../notice";

type Translate = (key: string, vars?: Record<string, string | number>) => string;

type Role = "owner" | "admin" | "manager" | "operator" | "viewer";
type Member = {
  id: string;
  name: string;
  first_name: string;
  last_name: string;
  email: string | null;
  role: Role;
  is_active: boolean;
  kitchen_only: boolean;
  has_pin: boolean;
  last_login: string | null;
  is_you: boolean;
};
type KitchenPhone = { id: string; label: string; site_name: string | null; created_by: string | null; created_at: string; last_used_at: string | null };
type Invitation = { id: string; email: string; name: string; role: Role; expires_at: string; invited_by: string | null };
type Team = {
  members: Member[];
  invitations: Invitation[];
  email_enabled: boolean;
  your_role: Role;
  shared_session: boolean;
};
// A secret shown once (invitation link, password link or PIN): it is never stored by the page.
type Revealed = { kind: "invite" | "reset" | "pin"; name: string; value: string; emailSent?: boolean };

const WEB_ROLES: Role[] = ["owner", "admin", "manager", "viewer"];
const KNOWN_CODES = [
  "invalid_email",
  "invalid_role",
  "owner_only",
  "already_member",
  "invalid_name",
  "cannot_change_self",
  "needs_email",
  "last_owner",
  "inactive_member",
];

type Props = {
  t: Translate;
  lang: string;
  notify: (tone: NoticeTone, text: string) => void;
};

export default function TeamWorkspace({ t, lang, notify }: Props) {
  const [team, setTeam] = useState<Team | null>(null);
  const [phones, setPhones] = useState<KitchenPhone[]>([]);
  const [loadError, setLoadError] = useState("");
  const [inviteFirst, setInviteFirst] = useState("");
  const [inviteLast, setInviteLast] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<Role>("manager");
  const [operatorFirst, setOperatorFirst] = useState("");
  const [operatorLast, setOperatorLast] = useState("");
  const [renaming, setRenaming] = useState<{ id: string; first: string; last: string } | null>(null);
  const [revealed, setRevealed] = useState<Revealed | null>(null);
  const [busy, setBusy] = useState(false);

  const failure = async (opKey: string, response: Response) => {
    const body = await response.clone().json().catch(() => null) as { code?: string } | null;
    const code = body?.code && KNOWN_CODES.includes(body.code) ? body.code : "";
    notify("error", t("notice.opFailed", { op: t(opKey), detail: code ? t(`team.error.${code}`) : await readApiError(response) }).trim());
  };

  // `t` and `notify` change at every render of App: loading depends on nothing, so it runs once.
  const load = useCallback(async () => {
    try {
      const response = await apiFetch("/team/");
      if (response.status === 403) {
        setLoadError(t("team.forbidden"));
        return;
      }
      if (!response.ok) {
        setLoadError(await readApiError(response));
        return;
      }
      setLoadError("");
      setTeam(await response.json() as Team);
      const phonesResponse = await apiFetch("/kitchen/devices/");
      if (phonesResponse.ok) setPhones(((await phonesResponse.json()) as { results: KitchenPhone[] }).results);
    } catch {
      setLoadError(t("team.offline"));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const call = async (opKey: string, path: string, init: RequestInit): Promise<Record<string, unknown> | null> => {
    setBusy(true);
    try {
      const response = await apiFetch(path, init);
      if (!response.ok) {
        await failure(opKey, response);
        return null;
      }
      return response.status === 204 ? {} : await response.json() as Record<string, unknown>;
    } catch {
      notify("error", t("notice.opFailed", { op: t(opKey), detail: t("team.offline") }));
      return null;
    } finally {
      setBusy(false);
    }
  };

  const invite = async (event: FormEvent) => {
    event.preventDefault();
    const body = await call("team.op.invite", "/team/invitations/", {
      method: "POST",
      body: JSON.stringify({ first_name: inviteFirst.trim(), last_name: inviteLast.trim(), email: inviteEmail.trim(), role: inviteRole, lang }),
    });
    if (!body) return;
    const invitedName = `${inviteFirst.trim()} ${inviteLast.trim()}`.trim();
    setRevealed({ kind: "invite", name: invitedName || inviteEmail.trim(), value: String(body.link), emailSent: body.email_sent === true });
    setInviteFirst("");
    setInviteLast("");
    setInviteEmail("");
    await load();
  };

  const addOperator = async (event: FormEvent) => {
    event.preventDefault();
    const body = await call("team.op.addOperator", "/team/operators/", {
      method: "POST",
      body: JSON.stringify({ first_name: operatorFirst.trim(), last_name: operatorLast.trim() }),
    });
    if (!body) return;
    setRevealed({ kind: "pin", name: `${operatorFirst.trim()} ${operatorLast.trim()}`.trim(), value: String(body.pin) });
    setOperatorFirst("");
    setOperatorLast("");
    await load();
  };

  const newPin = async (member: Member) => {
    if (member.has_pin && !window.confirm(t("team.confirmNewPin", { name: member.name }))) return;
    const body = await call("team.op.pin", `/team/members/${member.id}/pin`, { method: "POST" });
    if (!body) return;
    setRevealed({ kind: "pin", name: member.name, value: String(body.pin) });
    await load();
  };

  const resetLink = async (member: Member) => {
    const body = await call("team.op.resetLink", `/team/members/${member.id}/reset-link`, {
      method: "POST",
      body: JSON.stringify({ lang }),
    });
    if (!body) return;
    setRevealed({ kind: "reset", name: member.name, value: String(body.link), emailSent: body.email_sent === true });
  };

  const update = async (member: Member, change: Partial<Pick<Member, "role" | "is_active">>) => {
    if (change.is_active === false && !window.confirm(t("team.confirmDeactivate", { name: member.name }))) return;
    const body = await call("team.op.update", `/team/members/${member.id}/`, { method: "PATCH", body: JSON.stringify(change) });
    if (!body) return;
    notify("ok", t("team.saved"));
    await load();
  };

  const saveName = async (event: FormEvent) => {
    event.preventDefault();
    if (!renaming) return;
    const body = await call("team.op.update", `/team/members/${renaming.id}/`, {
      method: "PATCH",
      body: JSON.stringify({ first_name: renaming.first.trim(), last_name: renaming.last.trim() }),
    });
    if (!body) return;
    setRenaming(null);
    notify("ok", t("team.saved"));
    await load();
  };

  const removePhone = async (phone: KitchenPhone) => {
    if (!window.confirm(t("team.confirmPhoneRemove", { label: phone.label }))) return;
    if (await call("team.op.phoneRemove", `/kitchen/devices/${phone.id}/`, { method: "DELETE" })) await load();
  };

  const revoke = async (invitation: Invitation) => {
    if (!window.confirm(t("team.confirmRevoke", { email: invitation.email }))) return;
    if (await call("team.op.revoke", `/team/invitations/${invitation.id}/`, { method: "DELETE" })) await load();
  };

  const copy = async (value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      notify("ok", t("team.copied"));
    } catch {
      notify("warn", t("team.copyFailed"));
    }
  };

  if (loadError) return <section className="panel team-page"><h2>{t("team.title")}</h2><p className="team-warning">{loadError}</p></section>;
  if (!team) return <section className="panel team-page"><h2>{t("team.title")}</h2><p className="muted">{t("team.loading")}</p></section>;

  const isOwner = team.your_role === "owner";
  const editable = (member: Member) => !member.is_you && (member.role !== "owner" || isOwner);
  const roleChoices = (member: Member): Role[] => (member.kitchen_only ? (["operator"] as Role[]) : [...WEB_ROLES, "operator" as Role]).filter((role) => role !== "owner" || isOwner);
  const formatDate = (value: string | null) => (value ? new Date(value).toLocaleDateString(lang) : "");

  return (
    <section className="panel team-page">
      <h2>{t("team.title")}</h2>
      <p className="muted">{t("team.intro")}</p>
      {team.shared_session ? <p className="team-warning">{t("team.sharedSession")}</p> : null}

      {revealed ? (
        <div className="team-reveal" role="status">
          <strong>{t(`team.reveal.${revealed.kind}.title`, { name: revealed.name })}</strong>
          {revealed.kind === "pin" ? <p className="team-pin">{revealed.value}</p> : (
            <div className="team-link-row">
              <input readOnly value={revealed.value} onFocus={(event) => event.target.select()} />
              <button type="button" onClick={() => void copy(revealed.value)}>{t("team.copy")}</button>
            </div>
          )}
          <p>{t(`team.reveal.${revealed.kind}.help`)}{revealed.emailSent ? ` ${t("team.reveal.emailSent")}` : ""}</p>
          <button type="button" className="secondary-btn" onClick={() => setRevealed(null)}>{t("team.reveal.done")}</button>
        </div>
      ) : null}

      <div className="team-forms">
        <form className="team-card" onSubmit={invite}>
          <h3>{t("team.inviteTitle")}</h3>
          <p className="muted">{t("team.inviteHelp")}</p>
          <div className="team-name-pair">
            <label>{t("team.firstName")}<input value={inviteFirst} onChange={(event) => setInviteFirst(event.target.value)} autoComplete="off" /></label>
            <label>{t("team.lastName")}<input value={inviteLast} onChange={(event) => setInviteLast(event.target.value)} autoComplete="off" /></label>
          </div>
          <label>{t("team.email")}<input type="email" value={inviteEmail} onChange={(event) => setInviteEmail(event.target.value)} required autoComplete="off" /></label>
          <label>{t("team.role")}
            <select value={inviteRole} onChange={(event) => setInviteRole(event.target.value as Role)}>
              {WEB_ROLES.filter((role) => role !== "owner" || isOwner).map((role) => <option key={role} value={role}>{t(`team.role.${role}`)}</option>)}
            </select>
            <small>{t(`team.roleHelp.${inviteRole}`)}</small>
          </label>
          <button type="submit" disabled={busy}>{t("team.inviteSubmit")}</button>
        </form>
        <form className="team-card" onSubmit={addOperator}>
          <h3>{t("team.operatorTitle")}</h3>
          <p className="muted">{t("team.operatorHelp")}</p>
          <div className="team-name-pair">
            <label>{t("team.firstName")}<input value={operatorFirst} onChange={(event) => setOperatorFirst(event.target.value)} required minLength={2} autoComplete="off" /></label>
            <label>{t("team.lastName")}<input value={operatorLast} onChange={(event) => setOperatorLast(event.target.value)} autoComplete="off" /></label>
          </div>
          <button type="submit" disabled={busy}>{t("team.operatorSubmit")}</button>
        </form>
      </div>

      <h3>{t("team.membersTitle", { count: team.members.filter((member) => member.is_active).length })}</h3>
      <div className="team-table-wrap">
        <table className="team-table">
          <thead>
            <tr><th>{t("team.name")}</th><th>{t("team.access")}</th><th>{t("team.role")}</th><th>{t("team.status")}</th><th /></tr>
          </thead>
          <tbody>
            {team.members.map((member) => (
              <tr key={member.id} className={member.is_active ? "" : "team-row--inactive"}>
                <td>
                  {renaming?.id === member.id ? (
                    <form className="team-rename" onSubmit={saveName}>
                      <input value={renaming.first} onChange={(event) => setRenaming({ ...renaming, first: event.target.value })} aria-label={t("team.firstName")} placeholder={t("team.firstName")} required />
                      <input value={renaming.last} onChange={(event) => setRenaming({ ...renaming, last: event.target.value })} aria-label={t("team.lastName")} placeholder={t("team.lastName")} />
                      <button type="submit" disabled={busy}>{t("team.saveName")}</button>
                      <button type="button" className="secondary-btn" onClick={() => setRenaming(null)}>{t("team.cancel")}</button>
                    </form>
                  ) : (
                    <>
                      <strong>{member.name || "—"}</strong>
                      {member.is_you ? <span className="team-you">{t("team.you")}</span> : null}
                      {member.is_you || editable(member) ? (
                        <button type="button" className="link-btn team-rename-btn" onClick={() => setRenaming({ id: member.id, first: member.first_name, last: member.last_name })}>{t("team.rename")}</button>
                      ) : null}
                    </>
                  )}
                </td>
                <td>{member.kitchen_only ? t("team.accessKitchen") : member.email}{member.has_pin ? <small className="team-sub">{t("team.hasPin")}</small> : null}</td>
                <td>
                  {editable(member) && member.is_active ? (
                    <select value={member.role} disabled={busy} onChange={(event) => void update(member, { role: event.target.value as Role })} aria-label={t("team.role")}>
                      {roleChoices(member).map((role) => <option key={role} value={role}>{t(`team.role.${role}`)}</option>)}
                    </select>
                  ) : t(`team.role.${member.role}`)}
                </td>
                <td>{member.is_active ? t("team.active") : t("team.inactive")}{member.last_login ? <small className="team-sub">{t("team.lastLogin", { date: formatDate(member.last_login) })}</small> : null}</td>
                <td className="team-actions">
                  {editable(member) && member.is_active ? (
                    <>
                      <button type="button" className="secondary-btn" disabled={busy} onClick={() => void newPin(member)}>{member.has_pin ? t("team.newPin") : t("team.givePin")}</button>
                      {!member.kitchen_only ? <button type="button" className="secondary-btn" disabled={busy} onClick={() => void resetLink(member)}>{t("team.resetLink")}</button> : null}
                      <button type="button" className="warning-btn" disabled={busy} onClick={() => void update(member, { is_active: false })}>{t("team.deactivate")}</button>
                    </>
                  ) : null}
                  {editable(member) && !member.is_active ? (
                    <button type="button" className="success-btn" disabled={busy} onClick={() => void update(member, { is_active: true })}>{t("team.reactivate")}</button>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3>{t("team.phonesTitle")}</h3>
      <p className="muted">{t("team.phonesHelp")}</p>
      {phones.length ? (
        <ul className="team-pending">
          {phones.map((phone) => (
            <li key={phone.id}>
              <span><strong>{phone.label}</strong>{phone.site_name && phone.site_name !== phone.label ? ` · ${phone.site_name}` : ""}</span>
              <small>
                {t("team.phonePaired", { name: phone.created_by || "—", date: formatDate(phone.created_at) })}
                {phone.last_used_at ? ` · ${t("team.phoneLastUse", { date: formatDate(phone.last_used_at) })}` : ""}
              </small>
              <button type="button" className="secondary-btn" disabled={busy} onClick={() => void removePhone(phone)}>{t("team.phoneRemove")}</button>
            </li>
          ))}
        </ul>
      ) : <p className="muted">{t("team.phonesEmpty")}</p>}

      {team.invitations.length ? (
        <>
          <h3>{t("team.pendingTitle")}</h3>
          <ul className="team-pending">
            {team.invitations.map((invitation) => (
              <li key={invitation.id}>
                <span><strong>{invitation.name || invitation.email}</strong> · {invitation.email} · {t(`team.role.${invitation.role}`)}</span>
                <small>{t("team.expires", { date: formatDate(invitation.expires_at) })}{invitation.invited_by ? ` · ${t("team.invitedBy", { name: invitation.invited_by })}` : ""}</small>
                <button type="button" className="secondary-btn" disabled={busy} onClick={() => void revoke(invitation)}>{t("team.revoke")}</button>
              </li>
            ))}
          </ul>
          <p className="muted">{t("team.pendingHelp")}</p>
        </>
      ) : null}
    </section>
  );
}
