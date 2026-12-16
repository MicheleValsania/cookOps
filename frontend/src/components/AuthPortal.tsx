import { useEffect, useState, type FormEvent } from "react";
import type { Lang } from "../i18n";
import {
  acceptInvitation,
  getAuthOptions,
  getInvitation,
  loginWithAccount,
  loginWithLegacyPassword,
  registerOrganization,
  requestPasswordReset,
  resetPassword,
  type AuthFailureReason,
  type InvitationInfo,
} from "../api/client";

type Mode = "landing" | "login" | "register" | "legacy" | "forgot" | "invite" | "reset";

type Copy = {
  eyebrow: string;
  title: string;
  intro: string;
  login: string;
  register: string;
  features: Array<{ number: string; title: string; text: string }>;
  promise: string;
  loginTitle: string;
  loginText: string;
  registerTitle: string;
  registerText: string;
  legacyTitle: string;
  legacyText: string;
  email: string;
  password: string;
  name: string;
  firstName: string;
  lastName: string;
  organization: string;
  invite: string;
  passwordHint: string;
  submitLogin: string;
  submitRegister: string;
  submitLegacy: string;
  legacyLink: string;
  back: string;
  forgotLink: string;
  forgotTitle: string;
  forgotText: string;
  submitForgot: string;
  forgotSentEmail: string;
  forgotNoEmail: string;
  inviteTitle: string;
  inviteText: string;
  inviteExisting: string;
  inviteRole: string;
  submitInvite: string;
  resetTitle: string;
  resetText: string;
  newPassword: string;
  confirmPassword: string;
  submitReset: string;
  resetDone: string;
  passwordMismatch: string;
  linkInvalid: string;
  roles: Record<string, string>;
  errors: Record<AuthFailureReason, string>;
};

const copy: Record<Lang, Copy> = {
  it: {
    eyebrow: "Il ristorante, come un unico sistema",
    title: "Dati operativi che accompagnano ogni servizio.",
    intro: "CookOps collega acquisti, stock, inventari, tracciabilità e HACCP in uno spazio protetto per ogni organizzazione.",
    login: "Accedi",
    register: "Crea il tuo spazio",
    features: [
      { number: "01", title: "Stock leggibile", text: "Prodotti, fornitori e inventari restano nello stesso flusso." },
      { number: "02", title: "Operazioni coordinate", text: "Documenti, controlli e attività quotidiane parlano tra loro." },
      { number: "03", title: "Dati separati", text: "Ogni organizzazione lavora nel proprio perimetro protetto." },
    ],
    promise: "Costruito sul lavoro reale, non su un processo teorico.",
    loginTitle: "Bentornato",
    loginText: "Accedi con il tuo account personale CookOps.",
    registerTitle: "Crea la tua organizzazione",
    registerText: "Durante la fase pilota, la creazione di nuovi spazi è disponibile su invito.",
    legacyTitle: "Storico ChefSide",
    legacyText: "Usa la password esistente per accedere ai dati operativi del campeggio.",
    email: "Email professionale",
    password: "Password",
    name: "Nome e cognome",
    firstName: "Nome",
    lastName: "Cognome",
    organization: "Nome dell'organizzazione",
    invite: "Codice d'invito",
    passwordHint: "Almeno 12 caratteri.",
    submitLogin: "Entra nel tuo spazio",
    submitRegister: "Crea organizzazione",
    submitLegacy: "Accedi allo storico",
    legacyLink: "Accesso storico ChefSide",
    back: "Torna alla presentazione",
    forgotLink: "Password dimenticata?",
    forgotTitle: "Nuova password",
    forgotText: "Scrivi l'email del tuo account: ti mandiamo un link per sceglierne una nuova.",
    submitForgot: "Invia il link",
    forgotSentEmail: "Se esiste un account con questa email, il link è appena partito. Controlla anche lo spam.",
    forgotNoEmail: "L'invio di email non è attivo: chiedi al responsabile un link dalla pagina Équipe.",
    inviteTitle: "Benvenuto nella squadra",
    inviteText: "{organization} ti invita su CookOps. Scegli la tua password per entrare.",
    inviteExisting: "Hai già un account CookOps con questa email: usa la tua password attuale.",
    inviteRole: "Ruolo:",
    submitInvite: "Entra in CookOps",
    resetTitle: "Scegli una nuova password",
    resetText: "Almeno 12 caratteri. Il link vale una sola volta.",
    newPassword: "Nuova password",
    confirmPassword: "Ripeti la password",
    submitReset: "Salva la password",
    resetDone: "Password salvata: ora puoi accedere.",
    passwordMismatch: "Le due password non sono uguali.",
    linkInvalid: "Questo link non è più valido (già usato o scaduto). Chiedi al responsabile un nuovo link.",
    roles: { owner: "Titolare", admin: "Amministratore", manager: "Responsabile", viewer: "Consultazione", operator: "Brigata" },
    errors: {
      invalid_credentials: "Email o password non corrette.",
      invalid_invite: "Il codice d'invito non è valido.",
      invalid_invitation: "Questo invito non è più valido (già usato, annullato o scaduto).",
      invalid_registration: "Controlla i dati e usa una password di almeno 12 caratteri.",
      account_exists: "Esiste già un account con questa email.",
      registration_disabled: "Le iscrizioni non sono ancora aperte.",
      rate_limited: "Troppi tentativi. Attendi qualche minuto.",
      offline: "Il server non è raggiungibile. Riprova tra poco.",
      server_error: "Errore del server durante l'accesso (non è la password). Riprova tra poco; se continua, controlla i log del backend.",
      invalid_response: "La risposta del server non è valida.",
    },
  },
  fr: {
    eyebrow: "Le restaurant comme un seul système",
    title: "Des données opérationnelles qui suivent chaque service.",
    intro: "CookOps relie achats, stocks, inventaires, traçabilité et HACCP dans un espace protégé pour chaque organisation.",
    login: "Se connecter",
    register: "Créer votre espace",
    features: [
      { number: "01", title: "Un stock lisible", text: "Produits, fournisseurs et inventaires restent dans le même flux." },
      { number: "02", title: "Des opérations coordonnées", text: "Documents, contrôles et tâches quotidiennes communiquent." },
      { number: "03", title: "Des données séparées", text: "Chaque organisation travaille dans son propre périmètre protégé." },
    ],
    promise: "Construit à partir du travail réel, pas d'un processus théorique.",
    loginTitle: "Heureux de vous revoir",
    loginText: "Connectez-vous avec votre compte personnel CookOps.",
    registerTitle: "Créer votre organisation",
    registerText: "Pendant la phase pilote, la création d'espaces est disponible sur invitation.",
    legacyTitle: "Historique ChefSide",
    legacyText: "Utilisez le mot de passe existant pour accéder aux données du camping.",
    email: "E-mail professionnel",
    password: "Mot de passe",
    name: "Nom et prénom",
    firstName: "Prénom",
    lastName: "Nom",
    organization: "Nom de l'organisation",
    invite: "Code d'invitation",
    passwordHint: "12 caractères minimum.",
    submitLogin: "Entrer dans votre espace",
    submitRegister: "Créer l'organisation",
    submitLegacy: "Accéder à l'historique",
    legacyLink: "Accès historique ChefSide",
    back: "Retour à la présentation",
    forgotLink: "Mot de passe oublié ?",
    forgotTitle: "Nouveau mot de passe",
    forgotText: "Saisissez l'e-mail de votre compte : nous vous envoyons un lien pour en choisir un nouveau.",
    submitForgot: "Envoyer le lien",
    forgotSentEmail: "Si un compte existe avec cet e-mail, le lien vient de partir. Pensez à regarder dans les spams.",
    forgotNoEmail: "L'envoi d'e-mails n'est pas activé : demandez un lien à votre responsable depuis la page Équipe.",
    inviteTitle: "Bienvenue dans l'équipe",
    inviteText: "{organization} vous invite sur CookOps. Choisissez votre mot de passe pour entrer.",
    inviteExisting: "Vous avez déjà un compte CookOps avec cet e-mail : utilisez votre mot de passe actuel.",
    inviteRole: "Rôle :",
    submitInvite: "Entrer dans CookOps",
    resetTitle: "Choisissez un nouveau mot de passe",
    resetText: "12 caractères minimum. Le lien ne sert qu'une fois.",
    newPassword: "Nouveau mot de passe",
    confirmPassword: "Répétez le mot de passe",
    submitReset: "Enregistrer le mot de passe",
    resetDone: "Mot de passe enregistré : vous pouvez vous connecter.",
    passwordMismatch: "Les deux mots de passe ne sont pas identiques.",
    linkInvalid: "Ce lien n'est plus valable (déjà utilisé ou expiré). Demandez un nouveau lien à votre responsable.",
    roles: { owner: "Propriétaire", admin: "Administrateur", manager: "Responsable", viewer: "Consultation", operator: "Brigade" },
    errors: {
      invalid_credentials: "E-mail ou mot de passe incorrect.",
      invalid_invite: "Le code d'invitation n'est pas valide.",
      invalid_invitation: "Cette invitation n'est plus valable (déjà utilisée, annulée ou expirée).",
      invalid_registration: "Vérifiez les données et utilisez un mot de passe d'au moins 12 caractères.",
      account_exists: "Un compte existe déjà avec cet e-mail.",
      registration_disabled: "Les inscriptions ne sont pas encore ouvertes.",
      rate_limited: "Trop de tentatives. Attendez quelques minutes.",
      offline: "Le serveur est inaccessible. Réessayez dans un instant.",
      server_error: "Erreur du serveur pendant la connexion (ce n'est pas le mot de passe). Réessayez ; si cela continue, vérifiez les journaux du backend.",
      invalid_response: "La réponse du serveur n'est pas valide.",
    },
  },
  en: {
    eyebrow: "The restaurant as one connected system",
    title: "Operational data that follows every service.",
    intro: "CookOps connects purchasing, stock, inventory, traceability and HACCP inside a protected workspace for each organisation.",
    login: "Sign in",
    register: "Create your workspace",
    features: [
      { number: "01", title: "Readable stock", text: "Products, suppliers and inventory stay in one continuous flow." },
      { number: "02", title: "Coordinated operations", text: "Documents, controls and daily tasks communicate." },
      { number: "03", title: "Separated data", text: "Each organisation works inside its own protected boundary." },
    ],
    promise: "Built around real work, not a theoretical process.",
    loginTitle: "Welcome back",
    loginText: "Sign in with your personal CookOps account.",
    registerTitle: "Create your organisation",
    registerText: "During the pilot phase, new workspaces are available by invitation.",
    legacyTitle: "ChefSide history",
    legacyText: "Use the existing password to access the campsite's operational data.",
    email: "Work email",
    password: "Password",
    name: "Full name",
    firstName: "First name",
    lastName: "Last name",
    organization: "Organisation name",
    invite: "Invitation code",
    passwordHint: "At least 12 characters.",
    submitLogin: "Enter your workspace",
    submitRegister: "Create organisation",
    submitLegacy: "Access historic workspace",
    legacyLink: "Historic ChefSide access",
    back: "Back to overview",
    forgotLink: "Forgot your password?",
    forgotTitle: "New password",
    forgotText: "Enter your account e-mail: we will send you a link to choose a new one.",
    submitForgot: "Send the link",
    forgotSentEmail: "If an account exists with this e-mail, the link is on its way. Check your spam folder too.",
    forgotNoEmail: "E-mail sending is not active: ask your manager for a link from the Team page.",
    inviteTitle: "Welcome to the team",
    inviteText: "{organization} invites you to CookOps. Choose your password to get in.",
    inviteExisting: "You already have a CookOps account with this e-mail: use your current password.",
    inviteRole: "Role:",
    submitInvite: "Enter CookOps",
    resetTitle: "Choose a new password",
    resetText: "At least 12 characters. The link works once.",
    newPassword: "New password",
    confirmPassword: "Repeat the password",
    submitReset: "Save the password",
    resetDone: "Password saved: you can sign in now.",
    passwordMismatch: "The two passwords do not match.",
    linkInvalid: "This link is no longer valid (already used or expired). Ask your manager for a new one.",
    roles: { owner: "Owner", admin: "Administrator", manager: "Manager", viewer: "Read only", operator: "Kitchen team" },
    errors: {
      invalid_credentials: "Incorrect email or password.",
      invalid_invite: "The invitation code is not valid.",
      invalid_invitation: "This invitation is no longer valid (already used, cancelled or expired).",
      invalid_registration: "Check the details and use a password of at least 12 characters.",
      account_exists: "An account already exists for this email.",
      registration_disabled: "Registration is not open yet.",
      rate_limited: "Too many attempts. Please wait a few minutes.",
      offline: "The server is unavailable. Please try again shortly.",
      server_error: "Server error while signing in (not the password). Try again; if it persists, check the backend logs.",
      invalid_response: "The server response is invalid.",
    },
  },
};

type Props = {
  lang: Lang;
  onLangChange: (lang: Lang) => void;
  onAuthenticated: () => void;
  authLink?: AuthLink | null;
};

export type AuthLink = { kind: "invite" | "reset"; token: string };

let takenAuthLink: AuthLink | null | undefined;

/** Invitation and password-reset links open the app with ?invite=… or ?reset=…; the token leaves the address bar at once.
 * Read once per page load (React may call state initializers twice). */
export function takeAuthLinkFromUrl(): AuthLink | null {
  if (takenAuthLink !== undefined) return takenAuthLink;
  const params = new URLSearchParams(window.location.search);
  const invite = params.get("invite");
  const reset = params.get("reset");
  const link: AuthLink | null = invite ? { kind: "invite", token: invite } : reset ? { kind: "reset", token: reset } : null;
  if (link) window.history.replaceState(null, "", window.location.pathname);
  takenAuthLink = link;
  return link;
}

export default function AuthPortal({ lang, onLangChange, onAuthenticated, authLink = null }: Props) {
  const [mode, setMode] = useState<Mode>(authLink ? authLink.kind : "landing");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [passwordAgain, setPasswordAgain] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [organizationName, setOrganizationName] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [registrationEnabled, setRegistrationEnabled] = useState(false);
  const [legacyLoginEnabled, setLegacyLoginEnabled] = useState(true);
  const [invitation, setInvitation] = useState<InvitationInfo | null>(null);
  const [linkInvalid, setLinkInvalid] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const c = copy[lang];

  useEffect(() => {
    getAuthOptions().then((options) => {
      setRegistrationEnabled(options.registrationEnabled);
      setLegacyLoginEnabled(options.legacyLoginEnabled);
    });
  }, []);

  useEffect(() => {
    if (authLink?.kind !== "invite") return;
    getInvitation(authLink.token).then((result) => {
      if (result.ok) {
        setInvitation(result.value);
        setEmail(result.value.email);
        setFirstName(result.value.firstName);
        setLastName(result.value.lastName);
      } else if (result.reason === "invalid_link") {
        setLinkInvalid(true);
      } else {
        setError(result.reason === "rate_limited" || result.reason === "offline" ? c.errors[result.reason] : c.errors.server_error);
      }
    });
    // The link is read once, when the page opens.
  }, [authLink]);

  const open = (nextMode: Mode) => {
    setMode(nextMode);
    setError("");
    setInfo("");
    setPassword("");
    setPasswordAgain("");
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");
    setInfo("");
    if (mode === "reset" && password !== passwordAgain) {
      setError(c.passwordMismatch);
      return;
    }
    setBusy(true);
    if (mode === "forgot") {
      const outcome = await requestPasswordReset(email, lang);
      setBusy(false);
      if (outcome.ok) setInfo(outcome.value.emailEnabled ? c.forgotSentEmail : c.forgotNoEmail);
      else setError(outcome.reason === "rate_limited" || outcome.reason === "offline" ? c.errors[outcome.reason] : c.errors.server_error);
      return;
    }
    if (mode === "reset") {
      const outcome = await resetPassword(authLink?.token ?? "", password);
      setBusy(false);
      if (outcome.ok) {
        open("login");
        setEmail(outcome.value.email);
        setInfo(c.resetDone);
      } else if (outcome.reason === "invalid_link") {
        setLinkInvalid(true);
      } else {
        setError(outcome.reason === "invalid_password" ? c.errors.invalid_registration : c.errors[outcome.reason]);
      }
      return;
    }
    const result = mode === "register"
      ? await registerOrganization({ email, password, displayName, organizationName, inviteCode })
      : mode === "invite"
        ? await acceptInvitation(authLink?.token ?? "", firstName, lastName, password)
        : mode === "legacy"
          ? await loginWithLegacyPassword(password)
          : await loginWithAccount(email, password);
    setBusy(false);
    if (result.ok) {
      onAuthenticated();
      return;
    }
    if (result.reason === "invalid_invitation") setLinkInvalid(true);
    setError(c.errors[result.reason]);
  };

  const heading: Record<Mode, { index: string; title: string; text: string }> = {
    landing: { index: "", title: "", text: "" },
    login: { index: "01", title: c.loginTitle, text: c.loginText },
    register: { index: "02", title: c.registerTitle, text: c.registerText },
    legacy: { index: "03", title: c.legacyTitle, text: c.legacyText },
    forgot: { index: "01", title: c.forgotTitle, text: c.forgotText },
    invite: { index: "01", title: c.inviteTitle, text: c.inviteText.replace("{organization}", invitation?.organization || "CookOps") },
    reset: { index: "01", title: c.resetTitle, text: c.resetText },
  };
  const submitLabel: Record<Mode, string> = {
    landing: "",
    login: c.submitLogin,
    register: c.submitRegister,
    legacy: c.submitLegacy,
    forgot: c.submitForgot,
    invite: c.submitInvite,
    reset: c.submitReset,
  };
  const needsNewPassword = mode === "register" || mode === "reset" || (mode === "invite" && !invitation?.accountExists);
  const showEmail = mode === "login" || mode === "register" || mode === "forgot" || mode === "invite";
  const waitingInvitation = mode === "invite" && !invitation && !linkInvalid;

  return (
    <main className="auth-portal">
      <header className="auth-nav">
        <button className="auth-brand" type="button" onClick={() => open("landing")}>
          <img src="/chefside-logo.svg" alt="Chef Side" />
          <span>CookOps</span>
        </button>
        <div className="auth-nav-actions">
          <select value={lang} onChange={(event) => onLangChange(event.target.value as Lang)} aria-label="Language">
            <option value="it">IT</option><option value="fr">FR</option><option value="en">EN</option>
          </select>
          {mode === "landing" ? <button type="button" onClick={() => open("login")}>{c.login}</button> : null}
        </div>
      </header>

      {mode === "landing" ? (
        <>
          <section className="auth-hero">
            <div className="auth-hero-copy">
              <p className="auth-eyebrow"><span />{c.eyebrow}</p>
              <h1>{c.title}</h1>
              <p className="auth-intro">{c.intro}</p>
              <div className="auth-actions">
                <button className="auth-primary" type="button" onClick={() => open("login")}>{c.login}</button>
                {registrationEnabled ? <button className="auth-secondary" type="button" onClick={() => open("register")}>{c.register}</button> : null}
              </div>
            </div>
            <div className="auth-map" aria-hidden="true">
              <div className="auth-map-core">OPS</div>
              <span className="auth-node auth-node--stock">STOCK</span>
              <span className="auth-node auth-node--haccp">HACCP</span>
              <span className="auth-node auth-node--cost">COST</span>
              <span className="auth-node auth-node--trace">TRACE</span>
            </div>
          </section>
          <section className="auth-features">
            {c.features.map((feature) => <article key={feature.number}><span>{feature.number}</span><h2>{feature.title}</h2><p>{feature.text}</p></article>)}
          </section>
          <p className="auth-promise">{c.promise}</p>
        </>
      ) : (
        <section className="auth-form-layout">
          <div className="auth-form-copy">
            <button className="auth-back" type="button" onClick={() => open("landing")}>← {c.back}</button>
            <span className="auth-index">{heading[mode].index}</span>
            <h1>{heading[mode].title}</h1>
            <p>{heading[mode].text}</p>
          </div>
          {linkInvalid ? (
            <div className="auth-form">
              <p className="auth-error" role="alert">{mode === "invite" ? c.errors.invalid_invitation : c.linkInvalid}</p>
              <button className="auth-primary" type="button" onClick={() => { setLinkInvalid(false); open("login"); }}>{c.login}</button>
            </div>
          ) : (
          <form className="auth-form" onSubmit={submit}>
            {mode === "invite" && invitation ? <p className="auth-info">{c.inviteRole} <strong>{c.roles[invitation.role] ?? invitation.role}</strong></p> : null}
            {mode === "register" ? (
              <label>{c.name}<input value={displayName} onChange={(event) => setDisplayName(event.target.value)} autoComplete="name" required /></label>
            ) : null}
            {mode === "invite" && !invitation?.accountExists ? <>
              <label>{c.firstName}<input value={firstName} onChange={(event) => setFirstName(event.target.value)} autoComplete="given-name" required /></label>
              <label>{c.lastName}<input value={lastName} onChange={(event) => setLastName(event.target.value)} autoComplete="family-name" required /></label>
            </> : null}
            {mode === "register" ? (
              <label>{c.organization}<input value={organizationName} onChange={(event) => setOrganizationName(event.target.value)} autoComplete="organization" required /></label>
            ) : null}
            {showEmail ? (
              <label>{c.email}<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="email" required readOnly={mode === "invite"} /></label>
            ) : null}
            {mode === "invite" && invitation?.accountExists ? <p className="auth-info">{c.inviteExisting}</p> : null}
            {mode !== "forgot" ? (
              <label>
                {mode === "reset" ? c.newPassword : c.password}
                <input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete={needsNewPassword ? "new-password" : "current-password"} minLength={needsNewPassword ? 12 : undefined} required />
                {needsNewPassword ? <small>{c.passwordHint}</small> : null}
              </label>
            ) : null}
            {mode === "reset" ? (
              <label>{c.confirmPassword}<input type="password" value={passwordAgain} onChange={(event) => setPasswordAgain(event.target.value)} autoComplete="new-password" minLength={12} required /></label>
            ) : null}
            {mode === "register" ? <label>{c.invite}<input value={inviteCode} onChange={(event) => setInviteCode(event.target.value)} required /></label> : null}
            {info ? <p className="auth-info" role="status">{info}</p> : null}
            {error ? <p className="auth-error" role="alert">{error}</p> : null}
            <button className="auth-primary" type="submit" disabled={busy || waitingInvitation}>{busy || waitingInvitation ? "…" : submitLabel[mode]}</button>
            {mode === "login" ? <button className="auth-legacy-link" type="button" onClick={() => open("forgot")}>{c.forgotLink}</button> : null}
            {mode === "login" && legacyLoginEnabled ? <button className="auth-legacy-link" type="button" onClick={() => open("legacy")}>{c.legacyLink}</button> : null}
          </form>
          )}
        </section>
      )}
      <footer className="auth-footer"><span>chefside.fr</span><span>CookOps · private pilot</span></footer>
    </main>
  );
}
