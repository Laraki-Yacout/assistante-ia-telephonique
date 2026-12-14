const $ = (id) => document.getElementById(id);
const echapper = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));
const COULEURS = ["linear-gradient(135deg,#f97316,#e4572e)", "linear-gradient(135deg,#6366f1,#4338ca)",
                  "linear-gradient(135deg,#14b8a6,#0f766e)", "linear-gradient(135deg,#ec4899,#be185d)"];
const CLIENTS = {};
let appel = null, sons = null, minuteur = null, depart = 0, bulleIA = null, enAttente = null, attenteAppel = null;

function visage(c, el) {
  el.style.background = COULEURS[c.id % COULEURS.length];
  el.innerHTML = `${echapper((c.nom_assistante || "A")[0].toUpperCase())}<span class="casque">🎧</span>`;
}

async function charger() {
  const clients = await fetch("/api/demo/clients").then((r) => r.json()).catch(() => []);
  clients.forEach((c) => { CLIENTS[c.id] = c; });
  if (clients.length) {
    const prenoms = clients.map((c) => c.nom_assistante);
    $("intro").textContent = `${prenoms.length > 1 ? prenoms.slice(0, -1).join(", ") + " et " + prenoms.at(-1) + " sont des assistantes"
      : prenoms[0] + " est une assistante"} IA. Elles décrochent, vous écoutent, comprennent ce que vous voulez et s'en occupent : `
      + "un rendez-vous, une réservation, une commande, une question. Choisissez une catégorie, jouez le rôle indiqué "
      + "et appelez-les avec votre micro.";
  }
  TOUS = clients;
  afficherClients("tous");
}

// Chaque catégorie explique au visiteur quel rôle jouer et quoi dire, pour qu'il comprenne tout de suite.
const SECTEURS = {
  sante: { titre: "🩺 Santé", sous: "Cabinets médicaux et dentaires : rendez-vous, urgences, questions pratiques",
    recu: ["Vous êtes un patient qui appelle le cabinet.",
           ["J'ai mal à une dent depuis hier, je peux venir aujourd'hui ?", "C'est combien un détartrage ?", "Où est-ce que je peux me garer ?"]],
    emis: ["Vous avez rendez-vous demain : elle vous appelle pour le confirmer.",
           ["Oui, je confirme.", "Demain je ne peux pas, plutôt jeudi."]],
    darija: "عندي ضرسة كتضرني، واش نقدر نجي اليوم؟" },
  ecommerce: { titre: "📦 E-commerce et livraison", sous: "Boutiques en ligne avec paiement à la livraison : confirmation des commandes, suivi des colis",
    recu: ["Vous êtes un client de la boutique.",
           ["Où en est ma commande ?", "La livraison à Fès prend combien de temps ?", "Je peux échanger un article ?"]],
    emis: ["Vous avez commandé un sac en cuir à 349 DH : elle vous appelle pour confirmer avant d'envoyer le colis.",
           ["Oui, je confirme.", "Livrez-moi plutôt samedi matin.", "Finalement j'annule, j'ai trouvé moins cher."]],
    darija: "إيه أكيد، ولكن جيبوه ليا غدا من بعد الخمسة" },
  restaurant: { titre: "🍽️ Restaurants", sous: "Réservations de tables, menu, horaires",
    recu: ["Vous voulez réserver une table.",
           ["Une table pour quatre samedi soir, en terrasse.", "Vous avez un menu végétarien ?", "Vous êtes ouverts lundi midi ?"]],
    emis: ["Vous avez réservé une table : elle vous appelle pour confirmer.", ["Oui, on sera bien là.", "On sera six au lieu de quatre."]],
    darija: "بغيت نحجز طابلة لربعة ديال الناس السبت فالليل" },
  immobilier: { titre: "🏠 Immobilier", sous: "Agences : qualification des acheteurs, prise de visites",
    recu: ["Vous cherchez un appartement.", ["Je cherche un F3 à Casablanca.", "Mon budget est de deux millions.", "Je peux visiter samedi ?"]],
    emis: ["Vous avez laissé vos coordonnées sur le site d'une agence : elle vous rappelle.",
           ["Oui, je cherche un appartement pour ma famille.", "Mon budget est d'environ deux millions.", "Samedi matin pour une visite, c'est possible ?"]],
    darija: "كنقلب على شقة فيها جوج بيوت فالدار البيضاء" },
  beaute: { titre: "💇 Beauté et bien-être", sous: "Salons de coiffure, instituts, spas : rendez-vous et tarifs",
    recu: ["Vous voulez prendre rendez-vous au salon.", ["Je voudrais une coupe et un brushing samedi.", "C'est combien une couleur ?"]],
    emis: ["Vous avez rendez-vous demain : elle vous appelle pour confirmer.", ["Oui, je confirme.", "Je dois décaler à la semaine prochaine."]] },
  auto: { titre: "🚗 Garages", sous: "Entretien, réparations, rendez-vous à l'atelier",
    recu: ["Votre voiture a besoin d'un entretien.", ["Je voudrais faire la vidange de ma Clio.", "Vous avez de la place cette semaine ?"]],
    emis: ["Votre voiture est au garage : elle vous appelle.", ["Elle est prête ?", "Je passe la récupérer ce soir."]] },
  autre: { titre: "🏢 Autres entreprises", sous: "",
    recu: ["Vous êtes un client qui appelle l'entreprise.", ["Vous êtes ouverts à quelle heure ?", "Je voudrais prendre rendez-vous."]],
    emis: ["Vous êtes un client de l'entreprise : elle vous appelle.", ["Oui, c'est moi.", "Rappelez-moi plus tard."]] },
};
let TOUS = [];

function scene(titre, [role, essais], darija) {
  return `<div class="scene"><b>${titre}</b><strong>🎭 ${echapper(role)}</strong>
    <small>Par exemple, dites :</small>
    <div class="essais">${essais.map((e) => `<span>« ${echapper(e)} »</span>`).join("")}</div>
    ${darija ? `<small>Ou en darija :</small><div class="essais"><span class="darija" dir="rtl">${echapper(darija)}</span></div>` : ""}</div>`;
}

function carte(c) {
  const p = echapper(c.nom_assistante);
  const recoit = c.mode !== "appels", appelle = c.mode !== "reception";
  const sect = SECTEURS[c.secteur] || SECTEURS.autre;
  const darija = c.multilingue ? sect.darija : null;
  return `<div class="carte large">
    <div class="gauche">
      <div class="personne"><div class="visage" id="v${c.id}"></div>
        <div><h2>${p}</h2><div class="role">Assistante · ${echapper(c.nom)}</div></div></div>
      ${c.multilingue ? `<p class="langues">🌍 Français, darija ou anglais</p>` : ""}
      <div class="boutons">
        ${recoit ? `<button class="principal" onclick="appeler(${c.id})">📞 Appeler ${p}</button>` : ""}
        ${appelle ? `<button class="${recoit ? "secondaire" : "principal"}" onclick="etreAppele(${c.id})">📲 Être appelé par ${p}</button>` : ""}
      </div>
    </div>
    <div class="scenes">
      ${recoit ? scene(`📞 Vous l'appelez`, sect.recu, darija) : ""}
      ${appelle ? scene(`📲 Elle vous appelle`, sect.emis, recoit ? null : darija) : ""}
    </div></div>`;
}

function afficherClients(filtre) {
  const ordre = Object.keys(SECTEURS);
  const presents = ordre.filter((k) => TOUS.some((c) => (SECTEURS[c.secteur] ? c.secteur : "autre") === k));
  $("filtres").innerHTML = presents.length > 1 ? [["tous", "Toutes les catégories"], ...presents.map((k) => [k, SECTEURS[k].titre])]
    .map(([k, t]) => `<button class="${k === filtre ? "actif" : ""}" onclick="afficherClients('${k}')">${t}</button>`).join("") : "";
  if (!TOUS.length) { $("grille").innerHTML = `<div class="vide">Aucune assistante n'est disponible pour le moment.</div>`; return; }
  $("grille").innerHTML = presents.filter((k) => filtre === "tous" || k === filtre).map((k) => {
    const liste = TOUS.filter((c) => (SECTEURS[c.secteur] ? c.secteur : "autre") === k);
    return `<section class="secteur"><div class="secteur-titre"><h3>${SECTEURS[k].titre}</h3><span>${echapper(SECTEURS[k].sous)}</span></div>
      <div class="grille">${liste.map(carte).join("")}</div></section>`;
  }).join("");
  TOUS.forEach((c) => { const el = $("v" + c.id); if (el) { visage(c, el); el.insertAdjacentHTML("beforeend", '<span class="enligne"></span>'); } });
}


// ---------- sons de téléphone ----------
function creerSons() {
  const ctx = new AudioContext();
  let actif = null;
  const bip = (freqs, debut, duree, volume = 0.08) => freqs.forEach((f) => {
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.frequency.value = f; g.gain.value = 0;
    g.gain.setValueAtTime(0, debut); g.gain.linearRampToValueAtTime(volume, debut + 0.02);
    g.gain.setValueAtTime(volume, debut + duree - 0.03); g.gain.linearRampToValueAtTime(0, debut + duree);
    o.connect(g).connect(ctx.destination); o.start(debut); o.stop(debut + duree + 0.05);
  });
  return {
    tonalite(nb) {                       // « ça sonne » quand vous appelez
      const t = ctx.currentTime + 0.1;
      for (let i = 0; i < nb; i++) bip([440], t + i * 2.2, 1.4);
      return (nb * 2.2 - 0.6) * 1000;
    },
    sonnerie() {                         // sonnerie de votre téléphone quand elle vous appelle
      const jouer = () => { const t = ctx.currentTime + 0.05;
        [0, 0.18, 0.36, 0.54].forEach((d, i) => bip([i % 2 ? 880 : 660], t + d, 0.15, 0.06)); };
      jouer(); actif = setInterval(jouer, 2000);
    },
    stop() { clearInterval(actif); },
    fermer() { clearInterval(actif); ctx.close(); },
  };
}

// ---------- écran d'appel ----------
function ouvrir(c, statut, classe, sens = "recu") {
  // rappel du rôle à jouer, visible pendant tout l'appel
  const sect = SECTEURS[c.secteur] || SECTEURS.autre, [role, essais] = sect[sens];
  $("transcription").innerHTML = `<div class="aide-role"><b>🎭 Votre rôle :</b> ${echapper(role)}<br>
    <b>Idée :</b> « ${echapper(essais[0])} »</div>`; bulleIA = null;
  visage(c, $("visageAppel"));
  $("nomAppel").textContent = c.nom_assistante; $("entrepriseAppel").textContent = c.nom;
  $("chrono").textContent = ""; clearInterval(minuteur);
  etat(classe, statut);
  ["boutonsEntrant", "boutonsAppel", "boutonsFin"].forEach((id) => $(id).classList.add("cache"));
  $("voile").classList.remove("cache");
}
function etat(classe, texte) { $("fenetre").className = "appel " + (classe || ""); if (texte !== undefined) $("statut").textContent = texte; }

function retirerPoints() { const p = $("transcription").querySelector(".attente"); if (p) p.remove(); }
function ajouter(html) { retirerPoints(); $("transcription").insertAdjacentHTML("beforeend", html); $("transcription").scrollTop = 1e9; }

function message(c, role, texte, suite) {
  if (role === "ia" && suite && bulleIA) { bulleIA.textContent += " " + texte; $("transcription").scrollTop = 1e9; return; }
  const qui = role === "ia" ? echapper(c.nom_assistante) : "Vous";
  ajouter(`<div class="ligne-msg ${role === "ia" ? "ia" : "vous"}"><span class="qui">${qui}</span><div class="msg">${echapper(texte)}</div></div>`);
  bulleIA = role === "ia" ? $("transcription").lastElementChild.querySelector(".msg") : null;
}

function demarrerChrono() {
  depart = Date.now(); clearInterval(minuteur);
  minuteur = setInterval(() => { const s = Math.floor((Date.now() - depart) / 1000);
    $("chrono").textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`; }, 500);
}

async function connecter(c, type) {
  const p = c.nom_assistante;
  $("boutonsEntrant").classList.add("cache"); $("boutonsAppel").classList.remove("cache");
  appel = new AppelIA({
    onEtat: (e) => {
      if (e === "parle") { if (!depart) demarrerChrono(); etat("parle", `${p} vous parle…`); }
      else if (e === "ecoute") { retirerPoints(); etat("ecoute", `${p} vous écoute`); }
      else if (e === "reflexion") {
        etat("", `${p} réfléchit…`);
        ajouter(`<div class="ligne-msg ia attente"><span class="qui">${echapper(p)}</span><div class="points"><span></span><span></span><span></span></div></div>`);
      }
      else if (e === "analyse") etat("", `${p} prend note pour ${c.nom}…`);
    },
    onTexte: (role, texte, suite) => message(c, role, texte, suite),
    onNote: (texte) => { ajouter(`<div class="rdv" style="background:#eef2ff;color:#3730a3">📨 ${echapper(texte)}</div>`); bulleIA = null; },
    onRdv: (ok, texte) => { ajouter(`<div class="rdv ${ok ? "ok" : "ko"}">${ok ? "📅 " : "⚠️ "}${echapper(texte)}</div>`); bulleIA = null; },
    onResume: (texte) => texte && ajouter(`<div class="resume"><b>📝 Ce que ${echapper(p)} a transmis à ${echapper(c.nom)}</b>${echapper(texte)}</div>`),
    onErreur: (m) => { etat("", "⚠️ " + m); },
    onFin: () => {
      clearInterval(minuteur); retirerPoints();
      if (!$("statut").textContent.startsWith("⚠️")) etat("", `${p} a raccroché · merci pour votre appel`);
      $("boutonsAppel").classList.add("cache"); $("boutonsFin").classList.remove("cache");
      if (sons) { sons.fermer(); sons = null; }
    },
  });
  depart = 0;
  try {
    await appel.demarrer({ clientId: c.id, type, nom: $("prenom").value.trim(), casque: $("casque").checked });
  } catch (err) {
    etat("", "⚠️ " + (err.name === "NotAllowedError" ? `Autorisez le micro pour parler à ${p}.` : err.message));
    appel._terminer();
  }
}

async function appeler(id) {                // vous appelez l'assistante : ça sonne, elle décroche
  const c = CLIENTS[id];
  sons = creerSons();
  ouvrir(c, "Ça sonne…", "sonne");
  $("boutonsAppel").classList.remove("cache");
  const duree = sons.tonalite(2);
  attenteAppel = setTimeout(() => { if (!$("voile").classList.contains("cache")) { etat("", `${c.nom_assistante} décroche…`); connecter(c, "reception"); } }, duree);
}

function etreAppele(id) {                    // l'assistante vous appelle : votre téléphone sonne
  const c = CLIENTS[id];
  sons = creerSons();
  ouvrir(c, `${c.nom_assistante} vous appelle…`, "sonne", "emis");
  $("boutonsEntrant").classList.remove("cache");
  sons.sonnerie();
  enAttente = { c, minuterie: setTimeout(refuser, 25000) };
}

function decrocher() {
  if (!enAttente) return;
  clearTimeout(enAttente.minuterie); sons.stop();
  const { c } = enAttente; enAttente = null;
  etat("", "Connexion…");
  connecter(c, "sortant");
}

function refuser() {
  if (enAttente) { clearTimeout(enAttente.minuterie); enAttente = null; }
  if (sons) { sons.fermer(); sons = null; }
  $("voile").classList.add("cache");
}

function raccrocher() {
  clearTimeout(attenteAppel);
  if (appel && !appel.termine) appel.raccrocher();
  else { if (sons) { sons.fermer(); sons = null; } $("voile").classList.add("cache"); }
}

function fermer() { $("voile").classList.add("cache"); appel = null; }

charger();
