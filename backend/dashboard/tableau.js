const $ = id => document.getElementById(id);
let token = localStorage.getItem("token"), role = localStorage.getItem("role");
let compte = null, historiqueTest = [], minuteur = null;
function remplirDemo(email) { $("email").value = email; $("mdp").value = "demo1234"; $("mdp").focus(); return false; }
const SECTEURS = { sante:"🩺 Santé", ecommerce:"📦 E-commerce, livraison", restaurant:"🍽️ Restaurant", immobilier:"🏠 Immobilier",
                   beaute:"💇 Beauté", auto:"🚗 Garage", autre:"🏢 Autre" };
const MODES = { reception:"Répond aux appels", appels:"Appelle des contacts", les_deux:"Les deux" };
const STATUTS = { annule:["annulé",""], a_appeler:["à appeler",""], en_cours:["en cours","bleu"], termine:["appelé","vert"],
                  sans_reponse:["pas de réponse (sera rappelé)","orange"], echec:["abandonné","rouge"] };

async function api(chemin, options = {}) {
  const rep = await fetch(chemin, { ...options,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) } });
  if (rep.status === 401) { deconnexion(); throw new Error("Session expirée"); }
  if (rep.status === 204) return null;
  const donnees = await rep.json().catch(() => ({}));
  if (!rep.ok) throw new Error(typeof donnees.detail === "string" ? donnees.detail : "Erreur " + rep.status);
  return donnees;
}
const echapper = t => String(t ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const dateFr = d => d ? new Date(/Z|[+-]\d\d:\d\d$/.test(d) ? d : d + "Z").toLocaleString("fr-FR", { dateStyle:"short", timeStyle:"short" }) : "";
const duree = s => `${Math.floor(s/60)} min ${String(s%60).padStart(2,"0")}`;
function message(el, texte, ok) { el.textContent = texte; el.className = "msg " + (ok ? "ok" : "ko"); }

// ---------- connexion ----------
$("formConnexion").onsubmit = async e => {
  e.preventDefault();
  try {
    const r = await api("/api/auth/connexion", { method:"POST", body: JSON.stringify({ email:$("email").value, mot_de_passe:$("mdp").value }) });
    token = r.token; role = r.role;
    localStorage.setItem("token", token); localStorage.setItem("role", role);
    demarrer();
  } catch (err) { $("erreurConnexion").textContent = err.message; }
};
function deconnexion() { localStorage.clear(); token = role = null; location.href = "/"; }

// l'admin entre dans l'espace d'un client, puis revient en un clic
async function ouvrirEspace(id) {
  const r = await api(`/api/admin/clients/${id}/ouvrir`, { method:"POST" });
  localStorage.setItem("jetonAdmin", token);
  localStorage.setItem("token", r.token); localStorage.setItem("role", r.role);
  location.href = "/espace";
}
function revenirAdmin() {
  localStorage.setItem("token", localStorage.getItem("jetonAdmin")); localStorage.setItem("role", "admin");
  localStorage.removeItem("jetonAdmin"); location.href = "/espace?admin";
}

function demarrer() {
  $("connexion").classList.add("cache"); $("appli").classList.remove("cache");
  if (role === "admin") { document.body.classList.add("admin"); $("titre").textContent = "Administration"; $("vueAdmin").classList.remove("cache"); chargerClients(); }
  else {
    $("vueClient").classList.remove("cache"); chargerCompte().then(chargerAppels);
    if (localStorage.getItem("jetonAdmin")) $("retourAdmin").classList.remove("cache");
  }
}

// ---------- admin ----------
async function chargerClients() {
  const clients = await api("/api/admin/clients");
  $("listeClients").innerHTML = clients.map(c => `<tr>
    <td>${echapper(c.nom)}</td><td>${echapper(c.email)}</td><td>${echapper(c.numero_telephone || "–")}</td>
    <td><select onchange="modifierClient(${c.id}, {mode:this.value})">${Object.entries(MODES).map(([v, t]) =>
        `<option value="${v}" ${v === c.mode ? "selected" : ""}>${t}</option>`).join("")}</select></td>
    <td><select onchange="modifierClient(${c.id}, {secteur:this.value})">${Object.entries(SECTEURS).map(([v, t]) =>
        `<option value="${v}" ${v === c.secteur ? "selected" : ""}>${t}</option>`).join("")}</select></td>
    <td><input type="checkbox" style="width:auto" ${c.demo_publique ? "checked" : ""}
          title="Visible sur la page de démo : n'importe qui peut l'appeler depuis son navigateur"
          onchange="modifierClient(${c.id}, {demo_publique:this.checked})"></td>
    <td><span class="badge ${c.actif ? "vert" : "rouge"}">${c.actif ? "actif" : "suspendu"}</span></td>
    <td><div style="display:flex;flex-direction:column;gap:4px">
      <button class="petit" style="white-space:nowrap" onclick="ouvrirEspace(${c.id})">Ouvrir son espace →</button>
      <button class="secondaire petit" onclick="modifierClient(${c.id}, {actif:${!c.actif}})">${c.actif ? "Suspendre" : "Réactiver"}</button></div></td>
  </tr>`).join("") || `<tr><td colspan="8" class="resume">Aucun client pour l'instant.</td></tr>`;
}
async function modifierClient(id, champs) {
  try { await api(`/api/admin/clients/${id}`, { method:"PATCH", body: JSON.stringify(champs) }); }
  catch (err) { alert(err.message); }
  chargerClients();
}
$("formClient").onsubmit = async e => {
  e.preventDefault();
  try {
    await api("/api/admin/clients", { method:"POST", body: JSON.stringify({ nom:$("cNom").value, email:$("cEmail").value,
      mot_de_passe:$("cMdp").value, numero_telephone:$("cNumero").value || null, mode:$("cMode").value }) });
    e.target.reset(); message($("msgClient"), "Client créé.", true); chargerClients();
  } catch (err) { message($("msgClient"), err.message, false); }
};

// ---------- client : navigation ----------
document.querySelectorAll(".onglets button").forEach(b => b.onclick = () => {
  document.querySelectorAll(".onglets button").forEach(x => x.classList.toggle("actif", x === b));
  for (const o of ["appels","statistiques","scenario","contacts","rendezvous","connaissances","tester","parametres"])
    $("onglet" + o[0].toUpperCase() + o.slice(1)).classList.toggle("cache", o !== b.dataset.onglet);
  clearInterval(minuteur);
  if (b.dataset.onglet === "appels") { chargerAppels(); minuteur = setInterval(rafraichirDirect, 3000); }
  if (b.dataset.onglet === "contacts") { chargerContacts(); minuteur = setInterval(chargerContacts, 5000); }
  if (b.dataset.onglet === "tester" && !historiqueTest.length) reinitTest();
  if (b.dataset.onglet === "rendezvous") chargerAgenda();
  if (b.dataset.onglet === "connaissances") chargerConnaissances();
  if (b.dataset.onglet === "parametres") chargerParametres();
  if (b.dataset.onglet === "statistiques") chargerStatistiques();
});

async function chargerCompte() {
  compte = await api("/api/moi");
  rafraichirCompteQuestions();
  const recoit = compte.mode !== "appels", appelle = compte.mode !== "reception";
  $("titre").textContent = compte.nom; $("sousTitre").textContent = "· " + MODES[compte.mode];
  document.querySelectorAll(".siRecoit").forEach(el => el.classList.toggle("cache", !recoit));
  document.querySelectorAll(".siAppelle").forEach(el => el.classList.toggle("cache", !appelle));
  document.querySelectorAll(".siLesDeux").forEach(el => el.classList.toggle("cache", compte.mode !== "les_deux"));
  $("typeTest").value = recoit ? "reception" : "sortant";
  $("scenario").value = compte.scenario; $("premierePhrase").value = compte.premiere_phrase;
  $("vocabulaire").value = compte.vocabulaire || "";
  $("nomAssistante").value = compte.nom_assistante || "Sara";
  $("multilingue").checked = !!compte.multilingue;
  $("scenarioSortant").value = compte.scenario_sortant; $("premierePhraseSortante").value = compte.premiere_phrase_sortante;
  afficherCampagne();
  chargerVoix();
}

// ---------- voix ----------
async function chargerVoix() {
  const liste = await api("/api/moi/voix").catch(() => []);
  $("zoneVoix").classList.toggle("cache", !liste.length);
  $("voix").innerHTML = `<option value="">Voix par défaut</option>` + liste.map(v =>
    `<option value="${echapper(v.id)}" ${v.id === compte.voix ? "selected" : ""}>${echapper(v.nom)}</option>`).join("");
}
async function ecouterVoix() {
  const bouton = $("boutonEcouter"); bouton.disabled = true; bouton.textContent = "Chargement…";
  try {
    const texte = compte.mode === "appels" ? $("premierePhraseSortante").value.replaceAll("{nom}", "Karim") : $("premierePhrase").value;
    const rep = await fetch("/api/moi/voix/apercu", { method:"POST",
      headers: { "Content-Type":"application/json", Authorization:"Bearer " + token },
      body: JSON.stringify({ voix: $("voix").value || null, texte }) });
    if (!rep.ok) throw new Error((await rep.json().catch(() => ({}))).detail || "Erreur " + rep.status);
    await new Audio(URL.createObjectURL(await rep.blob())).play();
  } catch (err) { alert(err.message); }
  bouton.disabled = false; bouton.textContent = "▶ Écouter";
}

// ---------- appels ----------
async function chargerAppels() {
  const [stats, appels] = await Promise.all([api("/api/moi/statistiques"), api(`/api/moi/appels?limite=${nbAppels + 1}`)]);
  $("plusAppels").classList.toggle("cache", appels.length <= nbAppels);
  appels.splice(nbAppels);
  $("sJour").textContent = stats.appels_aujourdhui; $("sRecus").textContent = stats.appels_recus;
  $("sEmis").textContent = stats.appels_emis; $("sMinutes").textContent = stats.minutes_totales;
  $("listeAppels").innerHTML = appels.map(a => `<tr class="cliquable" onclick="voirAppel(${a.id})">
    <td><span class="badge ${a.direction === "sortant" ? "bleu" : ""}">${a.direction === "sortant" ? "↗ émis" : "↙ reçu"}</span></td>
    <td>${dateFr(a.debut)}</td><td>${echapper(a.numero_appelant || "Masqué")}</td>
    <td>${a.statut === "en_cours" ? `<span class="en-direct">en direct</span>` : a.statut === "sans_reponse" ? "pas de réponse" : duree(a.duree_secondes)}</td>
    <td class="resume">${a.resultat && RESULTATS[a.resultat] ? `<span class="badge" style="margin-right:6px">${RESULTATS[a.resultat]}</span>` : ""}${echapper(a.resume || "")}</td>
  </tr>`).join("") || `<tr><td colspan="5" class="resume">Aucun appel pour l'instant.</td></tr>`;
}
let appelOuvert = null, signatureAppels = "", nbAppels = 15;
async function rafraichirDirect() {
  // suivi en direct : la liste se met à jour toute seule, et la conversation ouverte aussi si l'appel est en cours
  const appels = await api(`/api/moi/appels?limite=${nbAppels}`).catch(() => null);
  if (!appels) return;
  const sig = appels.map(a => a.id + a.statut).join();
  if (sig !== signatureAppels) chargerAppels();
  const ouvert = appels.find(a => a.id === appelOuvert);
  if (ouvert && (ouvert.statut === "en_cours" || sig !== signatureAppels)) voirAppel(appelOuvert, false);
  signatureAppels = sig;
}
async function voirAppel(id, defiler = true) {
  appelOuvert = id;
  const a = await api(`/api/moi/appels/${id}`);
  $("detailAppel").classList.remove("cache");
  $("detailAppel").querySelector("h2").innerHTML = "Conversation" + (a.statut === "en_cours" ? ` <span class="en-direct">en direct</span>` : "")
    + (a.langue && a.langue !== "fr" ? ` <span class="badge bleu">${{ ar:"darija / arabe", en:"anglais" }[a.langue] || a.langue}</span>` : "");
  $("conversation").innerHTML = a.messages.map(m => `<div class="bulle ${m.role}">${echapper(m.texte)}</div>`).join("")
    || `<p class="resume">${a.statut === "termine" ? (a.resume ? "Résumé : " + echapper(a.resume) + "<br>" : "") + "Transcription non conservée pour cet appel."
                                                    : "Aucune conversation (la personne n'a pas décroché)."}</p>`;
  if (defiler) $("detailAppel").scrollIntoView({ behavior:"smooth", block:"start" });
}

// ---------- scénarios ----------
async function enregistrerScenario() {
  const corps = { vocabulaire: $("vocabulaire").value, voix: $("voix").value,
                  nom_assistante: $("nomAssistante").value.trim() || "Sara", multilingue: $("multilingue").checked };
  if (compte.mode !== "appels") Object.assign(corps, { scenario:$("scenario").value, premiere_phrase:$("premierePhrase").value });
  if (compte.mode !== "reception") Object.assign(corps, { scenario_sortant:$("scenarioSortant").value, premiere_phrase_sortante:$("premierePhraseSortante").value });
  try {
    compte = await api("/api/moi/scenario", { method:"PUT", body: JSON.stringify(corps) });
    message($("msgScenario"), "Enregistré. S'applique dès le prochain appel.", true); reinitTest();
  } catch (err) { message($("msgScenario"), err.message, false); }
}

// ---------- contacts et campagne ----------
function afficherCampagne() {
  const actif = compte.campagne_active;
  $("badgeCampagne").textContent = actif ? "en cours" : "en pause";
  $("badgeCampagne").className = "badge " + (actif ? "vert" : "orange");
  $("boutonCampagne").textContent = actif ? "Mettre en pause" : "Démarrer les appels";
  $("infoCampagne").textContent = actif
    ? `L'IA appelle les contacts « à appeler » un par un, entre ${compte.heure_debut} h et ${compte.heure_fin} h.`
    : "Ajoute des contacts puis démarre : l'IA les appellera un par un.";
  $("heureDebut").value = compte.heure_debut; $("heureFin").value = compte.heure_fin;
}
async function modifierCampagne(champs) {
  try { compte = await api("/api/moi/campagne", { method:"PUT", body: JSON.stringify(champs) }); afficherCampagne(); }
  catch (err) { alert(err.message); }
}
const basculerCampagne = () => modifierCampagne({ active: !compte.campagne_active });
const enregistrerHoraires = () => modifierCampagne({ heure_debut: +$("heureDebut").value, heure_fin: +$("heureFin").value });

async function chargerContacts() {
  const contacts = await api("/api/moi/contacts");
  const restants = contacts.filter(c => ["a_appeler","sans_reponse","en_cours"].includes(c.statut)).length;
  $("compteContacts").textContent = `· ${contacts.length} contacts, ${restants} restants`;
  $("listeContacts").innerHTML = contacts.map(c => {
    let [texte, couleur] = STATUTS[c.statut] || [c.statut, ""];
    if (c.planifie_le && c.statut === "a_appeler") { texte = "rappel prévu le " + dateFr(c.planifie_le); couleur = "bleu"; }
    const [txtIssue, coulIssue] = ISSUES[c.issue] || ["", ""];
    return `<tr><td>${echapper(c.nom || "–")}${c.details ? `<div class="resume" style="font-size:12px;max-width:320px">${echapper(c.details)}</div>` : ""}</td>
      <td>${echapper(c.numero)}</td>
      <td><span class="badge ${couleur}">${texte}</span></td>
      <td>${txtIssue ? `<span class="badge ${coulIssue}">${txtIssue}</span>` : ""}${c.issue_detail ? `<div class="resume" style="font-size:12px">${echapper(c.issue_detail)}</div>` : ""}</td>
      <td>${c.tentatives}</td>
      <td>${c.statut !== "en_cours" ? `<button class="secondaire petit" onclick="actionContact(${c.id}, 'rappeler')">Rappeler</button>
          <button class="secondaire petit danger" onclick="actionContact(${c.id}, 'supprimer')">Supprimer</button>` : ""}</td></tr>`;
  }).join("") || `<tr><td colspan="6" class="resume">Aucun contact.</td></tr>`;
}
async function ajouterContacts() {
  const lignes = $("nouveauxContacts").value.split("\n").map(l => l.trim()).filter(Boolean);
  const contacts = lignes.map(l => {
    const sep = l.includes(";") ? ";" : l.includes("\t") ? "\t" : ",";
    const parties = l.split(sep).map(p => p.trim());
    return parties.length > 1 ? { nom: parties[0], numero: parties[1], details: parties.slice(2).join(sep === "," ? ", " : " ; ") }
                              : { nom: "", numero: parties[0] };
  });
  if (!contacts.length) return;
  try {
    const ajoutes = await api("/api/moi/contacts", { method:"POST", body: JSON.stringify(contacts) });
    $("nouveauxContacts").value = ""; message($("msgContacts"), `${ajoutes.length} contact(s) ajouté(s).`, true); chargerContacts();
  } catch (err) { message($("msgContacts"), err.message, false); }
}
async function actionContact(id, action) {
  try {
    if (action === "supprimer") await api(`/api/moi/contacts/${id}`, { method:"DELETE" });
    else await api(`/api/moi/contacts/${id}/rappeler`, { method:"POST" });
  } catch (err) { alert(err.message); }
  chargerContacts();
}


// ---------- modèles de scénario ----------
const ISSUES = { confirmee:["confirmée","vert"], annulee:["annulée","rouge"], modifiee:["modifiée","orange"],
                 rappeler:["à rappeler","bleu"], interesse:["intéressé","vert"], pas_interesse:["pas intéressé",""] };
const MODELES = {
  recu: {
    "Cabinet médical ou dentaire": ["Cabinet {e}, bonjour ! Je suis {a}, comment puis-je vous aider ?",
`Tu es l'assistante du {e}.
Ton rôle : prendre les rendez-vous, répondre aux questions pratiques et rassurer les patients.
Étapes : 1. Comprendre le motif (contrôle, douleur, urgence…). 2. En cas de douleur forte ou d'urgence, proposer le premier créneau libre.
3. Demander le nom et vérifier le numéro. 4. Réserver puis récapituler.
Règles : tu ne donnes jamais d'avis médical. Si la personne décrit une urgence vitale, dis-lui d'appeler le 15 (SAMU) ou le 150.`],
    "Restaurant": ["{e}, bonjour ! Ici {a}, je vous écoute.",
`Tu es l'assistante du restaurant {e}.
Ton rôle : prendre les réservations de table et répondre aux questions (menu, horaires, accès, allergies).
Pour une réservation : jour, heure, nombre de personnes, nom, et intérieur ou terrasse. Récapitule avant de confirmer.
Pour les groupes de plus de 10 personnes ou un événement privé, prends un message pour le gérant.`],
    "Agence immobilière": ["{e}, bonjour ! Je suis {a}, que puis-je faire pour vous ?",
`Tu es l'assistante de l'agence immobilière {e}.
Ton rôle : qualifier les demandes et fixer des visites.
Pour un acheteur ou locataire : type de bien, quartier, budget, date souhaitée. Pour un vendeur : type de bien, adresse, propose une estimation gratuite.
Fixe une visite ou un rendez-vous d'estimation, puis récapitule.`],
    "Salon de beauté / coiffure": ["{e}, bonjour ! Ici {a}, comment puis-je vous aider ?",
`Tu es l'assistante du salon {e}.
Ton rôle : prendre les rendez-vous (coupe, couleur, soins, onglerie…) et donner les tarifs de la base de connaissances.
Demande la prestation, le jour souhaité et le nom. Propose deux créneaux libres maximum à la fois.`],
    "Garage automobile": ["Garage {e}, bonjour ! {a} à l'appareil.",
`Tu es l'assistante du garage {e}.
Ton rôle : prendre les rendez-vous d'entretien et de réparation.
Demande la marque et le modèle du véhicule, le problème ou l'entretien voulu, puis propose un créneau.
Pour un devis précis, prends un message : un mécanicien rappellera.`],
  },
  emis: {
    "Confirmation de commandes (e-commerce, paiement à la livraison)": ["Bonjour, je suis bien avec {nom} ? Ici {a}, de la boutique {e}, je vous appelle pour votre commande.",
`Tu appelles un client qui a passé une commande en ligne, payable à la livraison. Les détails de la commande sont dans les informations du contact.
Étapes : 1. Vérifie que tu parles à la bonne personne. 2. Rappelle le produit et le prix total.
3. Confirme l'adresse et la ville de livraison, et demande le meilleur moment pour la livraison.
4. Si le client confirme : remercie-le et écris [ISSUE: confirmee].
Si le client veut changer quelque chose (adresse, taille, couleur, date) : note le changement et écris [ISSUE: modifiee | le changement].
Si le client annule : demande poliment pourquoi, ne force pas, et écris [ISSUE: annulee | la raison].
S'il n'est pas disponible : demande quand rappeler et écris [ISSUE: rappeler | le moment].`],
    "Relance de devis ou de prospects": ["Bonjour {nom}, ici {a} de {e}. Je vous appelle au sujet de votre demande, vous avez une minute ?",
`Tu rappelles une personne qui a demandé un devis ou des informations (voir les informations du contact).
But : savoir si elle est toujours intéressée et fixer un rendez-vous avec un conseiller.
Pose au maximum trois questions pour comprendre son besoin et son délai.
Termine par [ISSUE: interesse | besoin et délai] ou [ISSUE: pas_interesse | raison] ou [ISSUE: rappeler | moment].`],
    "Enquête de satisfaction": ["Bonjour {nom}, ici {a} de {e}. Je vous appelle pour avoir votre avis, ça prendra une minute.",
`Tu appelles un client pour connaître sa satisfaction après son achat ou sa visite.
Pose trois questions, une par une : une note de un à cinq, ce qu'il a aimé, ce qu'on peut améliorer.
Remercie-le chaleureusement. Si la note est de un ou deux, excuse-toi et propose qu'un responsable le rappelle : [ISSUE: rappeler | problème].
Sinon écris [ISSUE: confirmee | la note et le commentaire].`],
  },
};
function remplirModeles() {
  document.querySelectorAll("select.modele").forEach(sel => {
    const type = sel.getAttribute("onchange").includes("'recu'") ? "recu" : "emis";
    sel.innerHTML = `<option value="">✨ Partir d'un modèle…</option>` +
      Object.keys(MODELES[type]).map(n => `<option>${echapper(n)}</option>`).join("");
  });
}
function appliquerModele(sel, type) {
  const modele = MODELES[type][sel.value]; sel.value = "";
  if (!modele) return;
  const [ph, sc] = modele.map(t => t.replaceAll("{e}", compte.nom).replaceAll("{a}", $("nomAssistante").value.trim() || "Sara"));
  const [champPh, champSc] = type === "recu" ? ["premierePhrase", "scenario"] : ["premierePhraseSortante", "scenarioSortant"];
  if ($(champSc).value.trim() && !confirm("Remplacer le scénario actuel par ce modèle ?")) return;
  $(champPh).value = ph; $(champSc).value = sc;
  message($("msgScenario"), "Modèle chargé : adapte-le si besoin, puis clique sur « Enregistrer ».", true);
}
remplirModeles();

// ---------- apprendre du site web ----------
$("formSite").onsubmit = async e => {
  e.preventDefault();
  const url = $("urlSite").value.trim();
  if (!url) return;
  $("boutonSite").disabled = true; $("boutonSite").textContent = "Lecture en cours…";
  message($("msgSite"), "L'assistante lit ton site, ça peut prendre jusqu'à une minute…", true);
  try {
    const fiches = await api("/api/moi/connaissances/importer-site", { method:"POST", body: JSON.stringify({ url }) });
    message($("msgSite"), `✅ ${fiches.length} page(s) apprise(s) : ${fiches.map(f => f.titre).slice(0, 5).join(", ")}${fiches.length > 5 ? "…" : ""}`, true);
    chargerConnaissances();
  } catch (err) { message($("msgSite"), err.message, false); }
  $("boutonSite").disabled = false; $("boutonSite").textContent = "Lire le site";
};

// ---------- valeur générée (ROI) ----------
let derniereStats = null;
for (const id of ["roiValeur", "roiHeure", "roiRetour"]) {
  try { const v = localStorage.getItem(id); if (v !== null) $(id).value = v; } catch (e) {}
  $(id).oninput = () => { try { localStorage.setItem(id, $(id).value); } catch (e) {} afficherRoi(); };
}
function afficherRoi() {
  const s = derniereStats; if (!s) return;
  const k = s.indicateurs, valeur = +$("roiValeur").value || 0, heure = +$("roiHeure").value || 0, retour = +$("roiRetour").value || 0;
  const rdv = s.resultats.rdv_pris || 0, annulees = s.issues.annulee || 0;
  const confirmees = (s.issues.confirmee || 0) + (s.issues.modifiee || 0) + (s.issues.interesse || 0);
  const heures = k.minutes_ia / 60 * 1.5;          // un humain passe aussi du temps à noter, rappeler, reporter
  const gagne = Math.round(heures * heure + annulees * retour);
  const ca = Math.round((rdv + confirmees) * valeur);
  const fmt = n => n.toLocaleString("fr-FR");
  $("kpisRoi").innerHTML = [
    [k.hors_horaires, "appels pris quand vous étiez fermé", "sans l'IA : messagerie ou appel perdu"],
    [fmt(Math.round(heures)) + " h", "de téléphone économisées", `${k.minutes_ia} min d'appels + le temps de noter et rappeler`],
    [fmt(ca) + " DH", "de rendez-vous et commandes obtenus", `${rdv + confirmees} × ${fmt(valeur)} DH`],
    [fmt(gagne) + " DH", "de coûts évités", annulees ? `dont ${annulees} colis refusés évités` : "temps de secrétariat"],
  ].map(([v, l, p]) => `<div class="kpi"><b>${v}</b><span>${l}</span><small>${p}</small></div>`).join("");
  $("roiExplication").textContent = `Sur les ${s.jours} derniers jours. Modifie les montants ci-dessus pour les adapter à ton activité : le calcul se met à jour.`;
}

// ---------- statistiques ----------
let periode = 30;
document.querySelectorAll(".periode button").forEach(b => b.onclick = () => {
  periode = +b.dataset.jours;
  document.querySelectorAll(".periode button").forEach(x => x.classList.toggle("actif", x === b));
  chargerStatistiques();
});
const RESULTATS = { rdv_pris:"Rendez-vous pris", information:"Information donnée", message_pris:"Message pris",
                    transfere:"Transféré à l'équipe", annulation:"Annulation", sans_suite:"Sans suite", non_classe:"Non classé" };
const fmtDuree = s => s >= 60 ? `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")}` : `${s} s`;
const jourCourt = d => new Date(d + "T12:00:00").toLocaleDateString("fr-FR", { day:"numeric", month:"short" });

function barres(donnees, { hauteur = 180, series, etiquette, toutesLesN = 1 }) {
  // donnees : [{ label, valeurs:[...] }] ; barres empilées, une seule échelle
  const L = 600, H = hauteur, g = 28, b = 22, n = donnees.length;
  const max = Math.max(1, ...donnees.map(d => d.valeurs.reduce((a, v) => a + v, 0)));
  const pas = Math.pow(10, Math.floor(Math.log10(max))); const haut = Math.max(2, Math.ceil(max / pas) * pas);
  const largeur = (L - g) / n, bw = Math.max(2, Math.min(28, largeur * 0.7));
  let svg = `<svg class="graphe" viewBox="0 0 ${L} ${H + b}" role="img">`;
  for (let i = 0; i <= 2; i++) { const y = H - (H - 8) * i / 2;
    svg += `<line x1="${g}" x2="${L}" y1="${y}" y2="${y}" stroke="var(--grille)"/><text x="${g - 6}" y="${y + 4}" text-anchor="end">${Math.round(haut * i / 2)}</text>`; }
  donnees.forEach((d, i) => {
    const x = g + i * largeur + (largeur - bw) / 2; let y = H;
    d.valeurs.forEach((v, s) => {
      if (!v) return;
      const h = (H - 8) * v / haut; y -= h;
      const ecart = y + h < H ? 2 : 0;
      svg += `<rect class="barre" x="${x}" y="${y}" width="${bw}" height="${Math.max(1, h - ecart)}" rx="${Math.min(4, bw / 2)}" fill="${series[s]}"><title>${etiquette(d, s, v)}</title></rect>`;
    });
    if (i % toutesLesN === 0) svg += `<text x="${x + bw / 2}" y="${H + 15}" text-anchor="middle">${d.label}</text>`;
  });
  return svg + "</svg>";
}

async function chargerStatistiques() {
  const s = await api(`/api/moi/statistiques/detail?jours=${periode}`);
  const k = s.indicateurs;
  $("kpis").innerHTML = [
    [k.appels, "appels", `${k.recus} reçus · ${k.emis} émis`],
    [fmtDuree(k.duree_moyenne), "durée moyenne", ""],
    (() => {
      // boutique ou campagne d'appels : le bon indicateur est le taux de confirmation, pas les rendez-vous
      const tot = Object.values(s.issues).reduce((a, v) => a + v, 0);
      const ok = (s.issues.confirmee || 0) + (s.issues.modifiee || 0) + (s.issues.interesse || 0);
      return tot > (s.resultats.rdv_pris || 0)
        ? [Math.round(100 * ok / tot) + " %", "de réponses positives aux appels émis", `${ok} confirmées sur ${tot}`]
        : [k.taux_rdv + " %", "se terminent par un rendez-vous", `${s.resultats.rdv_pris || 0} rendez-vous pris par l'IA`];
    })(),
    [k.taux_autonomie + " %", "réglés sans aide humaine", ""],
    [k.satisfaction === null ? "–" : k.satisfaction + " %", "interlocuteurs satisfaits", ""],
    [k.questions_ouvertes, "questions à traiter", k.questions_ouvertes ? "voir l'onglet Connaissances" : ""],
  ].map(([v, l, p]) => `<div class="kpi"><b>${v}</b><span>${l}</span>${p ? `<small>${p}</small>` : ""}</div>`).join("");

  $("grapheJours").innerHTML = barres(s.par_jour.map(j => ({ label: jourCourt(j.date), valeurs: [j.recus, j.emis] })), {
    series: ["var(--serie-1)", "var(--serie-2)"], toutesLesN: Math.ceil(s.par_jour.length / 8),
    etiquette: (d, i, v) => `${d.label} : ${v} appel${v > 1 ? "s" : ""} ${i ? "émis" : "reçus"}` });
  $("tableJours").innerHTML = `<table><thead><tr><th>Jour</th><th>Reçus</th><th>Émis</th></tr></thead><tbody>${
    s.par_jour.filter(j => j.recus || j.emis).map(j => `<tr><td>${jourCourt(j.date)}</td><td>${j.recus}</td><td>${j.emis}</td></tr>`).join("")}</tbody></table>`;

  const heures = s.par_heure.map((v, h) => ({ label: h + "h", valeurs: [v] })).slice(7, 22);
  $("grapheHeures").innerHTML = !heures.some(h => h.valeurs[0]) ? `<p class="resume">Pas d'appels reçus sur la période.</p>` : barres(heures, { series: ["var(--serie-1)"], hauteur: 150, toutesLesN: 2,
    etiquette: (d, i, v) => `${d.label} : ${v} appel${v > 1 ? "s" : ""}` });

  const maxM = Math.max(1, ...s.motifs.map(m => m.nombre));
  $("grapheMotifs").innerHTML = s.motifs.length ? s.motifs.map(m => `<div style="display:grid;grid-template-columns:150px 1fr 32px;gap:10px;align-items:center;margin:7px 0;font-size:13px">
      <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${echapper(m.nom)}">${echapper(m.nom)}</span>
      <span style="height:12px;border-radius:0 4px 4px 0;background:var(--serie-1);width:${100 * m.nombre / maxM}%" title="${echapper(m.nom)} : ${m.nombre}"></span>
      <b style="text-align:right">${m.nombre}</b></div>`).join("") : `<p class="resume">Pas encore d'appels analysés.</p>`;

  const total = Object.values(s.sentiments).reduce((a, v) => a + v, 0);
  const SENT = [["negatif", "négatif", "var(--negatif)"], ["neutre", "neutre", "var(--neutre)"], ["positif", "positif", "var(--serie-1)"]];
  $("grapheSentiments").innerHTML = total ? `<div style="display:flex;gap:2px;height:18px;margin:12px 0 8px">${SENT.map(([c, l, col]) =>
      s.sentiments[c] ? `<span title="${l} : ${s.sentiments[c]}" style="flex:${s.sentiments[c]};background:${col};border-radius:4px"></span>` : "").join("")}</div>
    <div class="legende-viz">${SENT.map(([c, l, col]) => `<span><i style="background:${col}"></i>${l} · ${Math.round(100 * s.sentiments[c] / total)} %</span>`).join("")}</div>`
    : `<p class="resume">Pas encore d'appels analysés.</p>`;

  derniereStats = s; afficherRoi();
  const LANG = { fr:["français","var(--serie-1)"], ar:["darija / arabe","var(--serie-2)"], en:["anglais","#00b894"] };
  const totalL = Object.values(s.langues).reduce((a, v) => a + v, 0);
  const ordreL = ["fr", "ar", "en"].filter(l => s.langues[l]);
  $("grapheLangues").innerHTML = totalL ? `<div style="display:flex;gap:2px;height:18px;margin:12px 0 8px">${ordreL.map(l =>
      `<span title="${LANG[l][0]} : ${s.langues[l]}" style="flex:${s.langues[l]};background:${LANG[l][1]};border-radius:4px"></span>`).join("")}</div>
    <div class="legende-viz">${ordreL.map(l => `<span><i style="background:${LANG[l][1]}"></i>${LANG[l][0]} · ${Math.round(100 * s.langues[l] / totalL)} %</span>`).join("")}</div>`
    : `<p class="resume">Pas encore d'appels.</p>`;
  const iss = Object.entries(s.issues).sort((a, b) => b[1] - a[1]);
  $("blocIssues").classList.toggle("cache", !iss.length);
  $("tableIssues").innerHTML = `<table><tbody>${iss.map(([r, n]) =>
    `<tr><td><span class="badge ${(ISSUES[r] || ["", ""])[1]}">${(ISSUES[r] || [r])[0]}</span></td><td style="text-align:right"><b>${n}</b></td></tr>`).join("")}</tbody></table>`;

  const res = Object.entries(s.resultats).sort((a, b) => b[1] - a[1]);
  $("tableResultats").innerHTML = res.length ? `<table><tbody>${res.map(([r, n]) =>
    `<tr><td>${RESULTATS[r] || r}</td><td style="text-align:right"><b>${n}</b></td></tr>`).join("")}</tbody></table>` : "";
}

async function telecharger(url, nom) {
  const rep = await fetch(url, { headers: { Authorization: "Bearer " + token } });
  if (!rep.ok) return alert("Téléchargement impossible (" + rep.status + ")");
  const lien = document.createElement("a");
  lien.href = URL.createObjectURL(await rep.blob()); lien.download = nom; lien.click();
}
const exporter = quoi => telecharger(`/api/moi/export/${quoi}.csv`, `${quoi}.csv`);

// ---------- paramètres ----------
function afficherParametres(p) {
  $("notifActif").checked = p.notif_actif; $("notifEmail").value = p.notif_email; $("numeroTransfert").value = p.numero_transfert;
  $("emailIndispo").classList.toggle("cache", p.email_disponible);
  $("telegramIndispo").classList.toggle("cache", p.telegram_disponible);
  $("telegramLie").classList.toggle("cache", !(p.telegram_disponible && p.telegram_lie));
  $("telegramALier").classList.toggle("cache", !(p.telegram_disponible && !p.telegram_lie));
  $("codeTelegram").textContent = p.code_telegram;
  $("lienBot").textContent = "@" + p.bot_telegram; $("lienBot").href = "https://t.me/" + p.bot_telegram;
}
async function chargerParametres() { afficherParametres(await api("/api/moi/parametres")); }
async function enregistrerParametres() {
  try {
    afficherParametres(await api("/api/moi/parametres", { method:"PUT", body: JSON.stringify({
      notif_actif:$("notifActif").checked, notif_email:$("notifEmail").value, numero_transfert:$("numeroTransfert").value }) }));
    message($("msgParametres"), "Enregistré.", true);
  } catch (err) { message($("msgParametres"), err.message, false); }
}
async function lierTelegram() {
  try { afficherParametres(await api("/api/moi/parametres/telegram/lier", { method:"POST" })); message($("msgParametres"), "Telegram relié !", true); }
  catch (err) { message($("msgParametres"), err.message, false); }
}
async function delierTelegram() { afficherParametres(await api("/api/moi/parametres/telegram", { method:"DELETE" })); }
async function testerNotifications() {
  try { message($("msgParametres"), (await api("/api/moi/parametres/notifications/tester", { method:"POST" })).message, true); }
  catch (err) { message($("msgParametres"), err.message, false); }
}
async function changerMotDePasse() {
  try {
    await api("/api/moi/parametres/mot-de-passe", { method:"POST", body: JSON.stringify({ ancien:$("mdpActuel").value, nouveau:$("mdpNouveau").value }) });
    $("mdpActuel").value = $("mdpNouveau").value = ""; message($("msgMdp"), "Mot de passe changé.", true);
  } catch (err) { message($("msgMdp"), err.message.includes("Field") || err.message.includes("422") ? "Le nouveau mot de passe doit faire au moins 8 caractères." : err.message, false); }
}

// ---------- base de connaissances ----------
const ORIGINES = { manuel:"ajoutée à la main", fichier:"document importé", question:"réponse à une question", demo:"démo" };
let FICHES = [];
async function chargerConnaissances() {
  const [fiches, questions] = await Promise.all([api("/api/moi/connaissances"), api("/api/moi/questions")]);
  FICHES = fiches;
  afficherCompteQuestions(questions.length);
  $("carteQuestions").classList.toggle("cache", !questions.length);
  $("listeQuestions").innerHTML = questions.map(q => `<div style="border-top:1px solid var(--bord);padding:12px 0">
      <b>« ${echapper(q.question)} »</b> <span class="resume">— ${dateFr(q.cree_le)}</span>
      <div class="ligne" style="margin-top:8px">
        <input id="rep${q.id}" placeholder="Ta réponse (l'IA la dira avec ses mots)">
        <button onclick="repondreQuestion(${q.id})">Enregistrer</button>
        <button class="secondaire" onclick="ignorerQuestion(${q.id})">Ignorer</button>
      </div></div>`).join("");
  $("compteFiches").textContent = `· ${fiches.length} fiche${fiches.length > 1 ? "s" : ""}`;
  $("listeFiches").innerHTML = fiches.map(f => `<tr>
    <td><b>${echapper(f.titre)}</b></td>
    <td class="resume">${echapper(f.contenu.slice(0, 140))}${f.contenu.length > 140 ? "…" : ""}</td>
    <td><span class="badge ${f.source === "question" ? "vert" : f.source === "fichier" ? "bleu" : ""}">${ORIGINES[f.source] || f.source}</span></td>
    <td style="white-space:nowrap"><button class="secondaire petit" onclick="modifierFiche(${f.id})">Modifier</button>
        <button class="secondaire petit danger" onclick="supprimerFiche(${f.id})">Supprimer</button></td>
  </tr>`).join("") || `<tr><td colspan="4" class="resume">Aucune fiche pour l'instant.</td></tr>`;
}
function afficherCompteQuestions(n) {
  $("compteQuestions").textContent = n; $("compteQuestions").classList.toggle("cache", !n);
}
async function rafraichirCompteQuestions() {
  try { afficherCompteQuestions((await api("/api/moi/questions")).length); } catch (_) {}
}
async function repondreQuestion(id) {
  const reponse = $("rep" + id).value.trim(); if (!reponse) return;
  try { await api(`/api/moi/questions/${id}/repondre`, { method:"POST", body: JSON.stringify({ reponse }) }); }
  catch (err) { alert(err.message); }
  chargerConnaissances();
}
async function ignorerQuestion(id) { await api(`/api/moi/questions/${id}/ignorer`, { method:"POST" }); chargerConnaissances(); }
function viderFiche() {
  $("ficheId").value = ""; $("ficheTitre").value = ""; $("ficheContenu").value = "";
  $("boutonFiche").textContent = "Ajouter"; $("titreFormFiche").textContent = "➕ Ajouter une information";
  $("annulerEdition").classList.add("cache");
}
function modifierFiche(id) {
  const f = FICHES.find(x => x.id === id); if (!f) return;
  $("ficheId").value = id; $("ficheTitre").value = f.titre; $("ficheContenu").value = f.contenu;
  $("boutonFiche").textContent = "Enregistrer les modifications"; $("titreFormFiche").textContent = "✏️ Modifier une information";
  $("annulerEdition").classList.remove("cache");
  $("ficheTitre").scrollIntoView({ behavior:"smooth", block:"center" });
}
async function enregistrerFiche() {
  const corps = JSON.stringify({ titre: $("ficheTitre").value.trim(), contenu: $("ficheContenu").value.trim() });
  const id = $("ficheId").value;
  try {
    await api(id ? `/api/moi/connaissances/${id}` : "/api/moi/connaissances", { method: id ? "PUT" : "POST", body: corps });
    message($("msgFiche"), id ? "Fiche modifiée." : "Fiche ajoutée : l'IA peut l'utiliser dès maintenant.", true);
    viderFiche(); chargerConnaissances();
  } catch (err) { message($("msgFiche"), err.message.includes("Field") ? "Remplis le titre et le contenu." : err.message, false); }
}
async function supprimerFiche(id) {
  if (!confirm("Supprimer cette fiche ?")) return;
  await api(`/api/moi/connaissances/${id}`, { method:"DELETE" }); chargerConnaissances();
}
async function importerDocument(champ) {
  const fichier = champ.files[0]; if (!fichier) return;
  const donnees = new FormData(); donnees.append("fichier", fichier);
  message($("msgFiche"), "Import en cours…", true);
  try {
    const rep = await fetch("/api/moi/connaissances/importer", { method:"POST", headers:{ Authorization:"Bearer " + token }, body: donnees });
    const r = await rep.json().catch(() => ({}));
    if (!rep.ok) throw new Error(r.detail || "Erreur " + rep.status);
    message($("msgFiche"), `« ${r.titre} » importé : l'IA peut y chercher des réponses.`, true); chargerConnaissances();
  } catch (err) { message($("msgFiche"), err.message, false); }
  champ.value = "";
}
$("formRecherche").onsubmit = async e => {
  e.preventDefault();
  const question = $("questionRecherche").value.trim(); if (!question) return;
  const res = await api("/api/moi/connaissances/chercher", { method:"POST", body: JSON.stringify({ question }) });
  $("resultatsRecherche").innerHTML = res.length ? res.map((r, i) => `<div style="border-left:3px solid var(--accent);padding:6px 12px;margin-top:10px">
      <b>${i + 1}. ${echapper(r.titre)}</b> <span class="resume">pertinence ${r.score}</span>
      <div class="resume" style="white-space:pre-line;margin-top:4px">${echapper(r.passage.startsWith(r.titre + "\n") ? r.passage.slice(r.titre.length + 1) : r.passage)}</div></div>`).join("")
    : `<p class="msg ko">Rien trouvé : l'IA dira qu'elle transmet la question à l'équipe. Ajoute une fiche sur ce sujet.</p>`;
};

// ---------- agenda et rendez-vous ----------
const NOMS_JOURS = ["L","M","M","J","V","S","D"];
async function chargerAgenda() {
  const a = await api("/api/moi/agenda");
  $("agendaActif").checked = a.agenda_actif; $("rappelVeille").checked = a.rappel_veille;
  $("plages").value = a.plages_horaires; $("duree").value = a.rdv_duree; $("googleId").value = a.google_agenda_id;
  const ouverts = a.jours_ouverts.split(",");
  $("jours").innerHTML = NOMS_JOURS.map((j, i) => `<label title="${["lundi","mardi","mercredi","jeudi","vendredi","samedi","dimanche"][i]}"
    style="display:flex;flex-direction:column;align-items:center;margin:0;color:var(--texte);font-size:12px">${j}
    <input type="checkbox" style="width:auto" value="${i + 1}" ${ouverts.includes(String(i + 1)) ? "checked" : ""}></label>`).join("");
  $("prochainsCreneaux").textContent = a.agenda_actif && a.prochains_creneaux.length
    ? "Prochains créneaux libres : " + a.prochains_creneaux.join(" · ") : "";
  document.querySelectorAll(".siPasAppelle").forEach(el => el.classList.toggle("cache", compte.mode !== "reception"));
  $("googleConfigure").classList.toggle("cache", !a.google_configure);
  $("googleNonConfigure").classList.toggle("cache", a.google_configure);
  $("compteService").textContent = a.compte_service;
  $("badgeGoogle").textContent = !a.google_configure ? "non disponible" : a.google_agenda_id ? "connecté" : "à connecter";
  $("badgeGoogle").className = "badge " + (a.google_configure && a.google_agenda_id ? "vert" : "orange");
  chargerRendezVous();
}
async function enregistrerAgenda() {
  const jours = [...document.querySelectorAll("#jours input:checked")].map(x => x.value).join(",");
  try {
    await api("/api/moi/agenda", { method:"PUT", body: JSON.stringify({ agenda_actif:$("agendaActif").checked,
      rappel_veille:$("rappelVeille").checked, plages_horaires:$("plages").value, rdv_duree:+$("duree").value,
      jours_ouverts:jours, google_agenda_id:$("googleId").value }) });
    message($("msgAgenda"), "Enregistré. S'applique dès le prochain appel.", true); chargerAgenda();
  } catch (err) { message($("msgAgenda"), err.message, false); }
}
async function testerGoogle() {
  try { const r = await api("/api/moi/agenda/tester-google", { method:"POST" }); message($("msgGoogle"), r.message, true); }
  catch (err) { message($("msgGoogle"), err.message, false); }
}
const SOURCES = { appel_recu:"le client a appelé", appel_emis:"pendant un appel de l'IA", navigateur:"depuis le site",
                  rappel:"lors du rappel de la veille", demo:"données de démo" };
function badgeRappel(r) {
  if (r.statut === "annule" && r.annule_par !== "client") return `<span class="badge">Annulé par le cabinet</span>`;
  const b = {
    aucun: ["", "Pas de rappel"],
    prevu: ["", "⏳ Rappel prévu", r.rappel_prevu_le ? "le " + dateFr(r.rappel_prevu_le) : ""],
    en_cours: ["bleu", "📲 Rappel en cours"],
    confirme: ["vert", "✅ Confirmé au rappel"],
    joint: ["sarcelle", "📞 Joint au rappel", "voir le résumé dans Appels"],
    sans_reponse: ["orange", "📵 Pas de réponse au rappel"],
    annule: ["rouge", "❌ Annulé par le client"],
    deplace: ["violet", "🔁 Déplacé par le client"],
  }[r.rappel_statut] || ["", r.rappel_statut];
  return `<span class="badge ${b[0]}">${b[1]}</span>${b[2] ? `<span class="sous">${b[2]}</span>` : ""}`;
}
async function chargerRendezVous() {
  const liste = await api("/api/moi/rendez-vous");
  $("listeRdv").innerHTML = liste.map(r => `<tr class="${r.statut === "annule" ? "annule" : ""}">
    <td><b>${dateFr(r.debut)}</b></td>
    <td>${echapper(r.nom || "–")}<span class="sous">${echapper(r.telephone || "")}</span></td>
    <td>${echapper(r.motif || "")}</td>
    <td><span class="badge bleu">📅 Réservé le ${dateFr(r.cree_le)}</span><span class="sous">${SOURCES[r.source] || r.source}</span>
        ${r.google_evenement_id ? '<span class="sous" title="Ajouté à Google Agenda">✓ dans Google Agenda</span>' : ""}</td>
    <td>${badgeRappel(r)}</td>
    <td>${r.statut === "confirme" ? `<button class="secondaire petit danger" onclick="annulerRdv(${r.id})">Annuler</button>` : ""}</td>
  </tr>`).join("") || `<tr><td colspan="6" class="resume">Aucun rendez-vous à venir.</td></tr>`;
}
async function annulerRdv(id) {
  if (!confirm("Annuler ce rendez-vous ?")) return;
  try { await api(`/api/moi/rendez-vous/${id}/annuler`, { method:"POST" }); } catch (err) { alert(err.message); }
  chargerRendezVous();
}

// ---------- appel vocal depuis le navigateur ----------
let appelVocal = null, derniereBulleIA = null;
const ETATS_VOCAL = { connexion:"Connexion…", parle:"L'assistante parle…", ecoute:"À toi, elle t'écoute",
                      reflexion:"Réflexion…", analyse:"Analyse de l'appel…" };
function basculerAppelVocal() {
  if (appelVocal) { appelVocal.raccrocher(); return; }
  historiqueTest = []; $("chatTest").innerHTML = ""; derniereBulleIA = null;
  appelVocal = new AppelIA({
    onEtat: (e) => { $("etatVocal").textContent = "🎙️ " + (ETATS_VOCAL[e] || e); },
    onTexte: (role, texte, suite) => {
      if (role === "ia" && suite && derniereBulleIA) { derniereBulleIA.textContent += " " + texte; return; }
      bulle(role, texte); derniereBulleIA = role === "ia" ? $("chatTest").lastElementChild : null;
    },
    onResume: (texte) => texte && bulle("ia", "📋 Résumé : " + texte),
    onRdv: (ok, texte) => { bulle("ia", (ok ? "📅 " : "⚠️ ") + texte); derniereBulleIA = null; },
    onNote: (texte) => { bulle("ia", "📨 " + texte); derniereBulleIA = null; rafraichirCompteQuestions(); },
    onErreur: (m) => { $("etatVocal").textContent = "⚠️ " + m; },
    onFin: () => {
      appelVocal = null; $("boutonVocal").textContent = "🎙️ Appel vocal";
      if (!$("etatVocal").textContent.startsWith("⚠️")) $("etatVocal").textContent = "📞 Appel terminé — il est enregistré dans l'onglet Appels.";
    },
  });
  $("boutonVocal").textContent = "Raccrocher";
  api("/api/moi/ticket-appel", { method:"POST" }).then(({ ticket }) =>
    appelVocal.demarrer({ clientId: compte.id, type: $("typeTest").value,
                         nom: $("typeTest").value === "sortant" ? "Karim" : "", ticket }))
    .catch((err) => {
      $("etatVocal").textContent = "⚠️ " + (err.name === "NotAllowedError" ? "Autorise le micro pour parler à l'assistante." : err.message);
      appelVocal && appelVocal._terminer();
    });
}

// ---------- testeur ----------
function bulle(role, texte) {
  const d = document.createElement("div"); d.className = "bulle " + role; d.textContent = texte;
  $("chatTest").appendChild(d); $("chatTest").scrollTop = 1e9;
}
function reinitTest() {
  historiqueTest = []; $("chatTest").innerHTML = "";
  if (!compte) return;
  bulle("ia", $("typeTest").value === "sortant"
    ? compte.premiere_phrase_sortante.replaceAll("{nom}", "Karim") : compte.premiere_phrase);
}
$("formTest").onsubmit = async e => {
  e.preventDefault();
  const texte = $("messageTest").value.trim(); if (!texte) return;
  $("messageTest").value = ""; bulle("appelant", texte);
  const bouton = e.target.querySelector("button"); bouton.disabled = true;
  try {
    const r = await api("/api/moi/tester", { method:"POST",
      body: JSON.stringify({ type:$("typeTest").value, historique: historiqueTest, message: texte }) });
    historiqueTest.push({ role:"appelant", texte }, { role:"ia", texte:r.reponse });
    bulle("ia", r.reponse + (r.fin ? "  📞 (fin de l'appel)" : ""));
    if (r.action) bulle("ia", r.action);
  } catch (err) { bulle("ia", "⚠️ " + err.message); }
  bouton.disabled = false;
};

// arrivée depuis l'accueil : on montre la bonne connexion (entreprise ou administration)
const voulu = location.search.includes("admin") ? "admin" : location.search.includes("entreprise") ? "client" : null;
if (voulu && role && role !== voulu && !localStorage.getItem("jetonAdmin")) { localStorage.clear(); token = role = null; }
$("comptesDemo").classList.toggle("cache", voulu === "admin");
$("titreConnexion").textContent = voulu === "admin" ? "Connexion administrateur" : voulu === "client" ? "Connexion espace entreprise" : "Connexion";
if (token) demarrer();
