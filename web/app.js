// Vitrine Jaay : lit le catalogue public (format D-04) et l'affiche.
// Au palier 4, seule SOURCE_CATALOGUE change : la Lambda renvoie la même structure.
const SOURCE_CATALOGUE = "https://og6rcpdgjg3oebynxxvwjxbpdu0dmncd.lambda-url.eu-west-2.on.aws/";
const DELAI_MAX_MS = 10000;

const page = {
  mention: document.getElementById("mention-demo"),
  outils: document.getElementById("outils"),
  recherche: document.getElementById("recherche"),
  rayons: document.getElementById("rayons"),
  etat: document.getElementById("etat"),
  message: document.getElementById("etat-message"),
  action: document.getElementById("etat-action"),
  liste: document.getElementById("produits"),
  modele: document.getElementById("modele-fiche"),
  dialogue: document.getElementById("fiche-dialogue"),
  dialogueInitiale: document.getElementById("dialogue-initiale"),
  dialogueVisuel: document.querySelector(".dialogue-visuel"),
  dialoguePhoto: document.getElementById("dialogue-photo"),
  dialogueNom: document.getElementById("dialogue-nom"),
  dialogueRayon: document.getElementById("dialogue-rayon"),
  dialoguePrix: document.getElementById("dialogue-prix"),
  dialogueUnite: document.getElementById("dialogue-unite"),
  dialogueDescription: document.getElementById("dialogue-description"),
  dialogueVendeuse: document.getElementById("dialogue-vendeuse"),
  depotForm: document.getElementById("depot-form"),
  depotVendeuse: document.getElementById("depot-vendeuse"),
  depotPhoto: document.getElementById("depot-photo"),
  depotVocal: document.getElementById("depot-vocal"),
  depotEtat: document.getElementById("depot-etat"),
  assistantFil: document.getElementById("assistant-fil"),
  assistantForm: document.getElementById("assistant-form"),
  assistantTexte: document.getElementById("assistant-texte"),
  depotApercuPhoto: document.getElementById("depot-apercu-photo"),
  depotPhotoTexte: document.getElementById("depot-photo-texte"),
  depotPhotoIcone: document.getElementById("depot-photo-icone"),
  depotVocalNom: document.getElementById("depot-vocal-nom"),
  apercuPhoto: document.getElementById("apercu-photo"),
  apercuInitiale: document.getElementById("apercu-initiale"),
  apercuVendeuse: document.getElementById("apercu-vendeuse"),
};

const formatPrix = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "XOF" });

let catalogue = null;
let actionEtat = null;

// Compare sans tenir compte des accents ni des majuscules : « Épices » = « epices ».
function normaliser(texte) {
  return texte.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

function estTexte(valeur) {
  return typeof valeur === "string" && valeur.trim() !== "";
}

// Seules les photos relatives du même origine sont affichées (CSP img-src
// 'self') : chemins publiés produits/ ou visuels locaux photos/.
function photoRelative(photo) {
  if (typeof photo !== "string") return null;
  if (photo.startsWith("produits/") || photo.startsWith("photos/") || photo.startsWith("assets/")) return photo;
  return null;
}

// Visuels de démonstration versionnés dans web/photos/, associés aux cinq
// produits de démonstration par identifiant. La Lambda catalogue renvoie
// photo=null pour ces fiches : sans ce pont, la production n'afficherait
// aucune image alors que les fichiers sont bien en ligne. Aucun produit
// hors démonstration n'est concerné (identifiants exacts uniquement).
const PHOTOS_DEMONSTRATION = {
  "mangues-casamance": "photos/mangues.jpg",
  "bissap-rouge-seche": "photos/bissap.jpg",
  "pagne-wax": "photos/pagne.jpg",
  "panier-tresse": "photos/panier.jpg",
  "beurre-karite": "photos/karite.jpg",
};

function photoDuProduit(produit) {
  return photoRelative(produit.photo) || PHOTOS_DEMONSTRATION[produit.id] || null;
}

// Contrôle le format D-04 : une structure invalide rejette tout le catalogue,
// un produit invalide est seulement écarté.
function lireCatalogue(doc) {
  if (!doc || typeof doc.demonstration !== "boolean" || !Array.isArray(doc.rayons) || !Array.isArray(doc.produits)) {
    throw new Error("structure du catalogue non conforme à D-04");
  }
  const rayons = new Map();
  for (const rayon of doc.rayons) {
    if (rayon && estTexte(rayon.id) && estTexte(rayon.nom)) rayons.set(rayon.id, rayon.nom);
  }
  const produits = [];
  for (const p of doc.produits) {
    const valide = p && estTexte(p.id) && estTexte(p.nom) && rayons.has(p.rayon)
      && Number.isInteger(p.prix) && p.prix > 0
      && estTexte(p.unite) && estTexte(p.vendeuse) && estTexte(p.description);
    if (!valide) {
      console.warn("Produit écarté, non conforme à D-04 :", p && p.id);
      continue;
    }
    const nomRayon = rayons.get(p.rayon);
    produits.push({
      ...p,
      nomRayon,
      cle: normaliser([p.nom, nomRayon, p.description, p.vendeuse, p.unite].join(" ")),
    });
  }
  return { demonstration: doc.demonstration, rayons, produits };
}

async function charger() {
  catalogue = null;
  page.outils.hidden = true;
  page.liste.replaceChildren();
  page.liste.setAttribute("aria-busy", "true");
  afficherEtat("chargement", "Chargement du catalogue…");

  const abandon = new AbortController();
  const minuterie = setTimeout(() => abandon.abort(), DELAI_MAX_MS);
  try {
    const reponse = await fetch(SOURCE_CATALOGUE, { cache: "no-cache", signal: abandon.signal });
    if (!reponse.ok) throw new Error(`réponse HTTP ${reponse.status}`);
    catalogue = lireCatalogue(await reponse.json());
  } catch (erreur) {
    // Aperçu local uniquement : l'URL Lambda n'autorise que l'origine de
    // production. En localhost ou en fichier, le catalogue de démonstration
    // versionné dans le dépôt sert de repli (mention conservée via son
    // champ « demonstration ») ; en production, aucun repli.
    const apercuLocal = ["localhost", "127.0.0.1", ""].includes(location.hostname);
    let replie = false;
    if (apercuLocal) {
      try {
        const reponseLocale = await fetch("catalogue.json", { cache: "no-cache" });
        if (reponseLocale.ok) {
          catalogue = lireCatalogue(await reponseLocale.json());
          replie = true;
        }
      } catch (erreurLocale) {
        console.warn("Repli catalogue local indisponible :", erreurLocale);
      }
    }
    if (!replie) {
      console.error("Catalogue indisponible :", erreur);
      afficherEtat("erreur", "Le catalogue n'a pas pu être chargé. Vérifiez la connexion, puis réessayez.", "Réessayer", reessayer);
      return;
    }
  } finally {
    clearTimeout(minuterie);
    page.liste.removeAttribute("aria-busy");
  }

  page.mention.hidden = !catalogue.demonstration;
  construireRayons();
  page.outils.hidden = catalogue.produits.length === 0;
  afficher();
}

async function reessayer() {
  await charger();
  (page.outils.hidden ? page.action : page.recherche).focus();
}

// Les rayons viennent du catalogue : aucun n'est écrit dans le code.
function construireRayons() {
  const choix = [["", "Tous"], ...catalogue.rayons];
  page.rayons.replaceChildren(...choix.map(([id, nom], rang) => {
    const bloc = document.createElement("div");
    const entree = document.createElement("input");
    const libelle = document.createElement("label");
    bloc.className = "rayon";
    entree.type = "radio";
    entree.name = "rayon";
    entree.id = `rayon-${rang}`;
    entree.value = id;
    entree.checked = rang === 0;
    libelle.htmlFor = entree.id;
    libelle.textContent = nom;
    bloc.append(entree, libelle);
    return bloc;
  }));
}

function rayonChoisi() {
  const coche = page.rayons.querySelector("input:checked");
  return coche ? coche.value : "";
}

function afficher() {
  if (!catalogue) return;
  const saisie = page.recherche.value.trim();
  const mots = normaliser(saisie).split(/\s+/).filter(Boolean);
  const rayon = rayonChoisi();
  const resultats = catalogue.produits.filter((p) =>
    (!rayon || p.rayon === rayon) && mots.every((mot) => p.cle.includes(mot)));
  page.liste.replaceChildren(...resultats.map(creerFiche));

  if (catalogue.produits.length === 0) {
    afficherEtat("vide", "Aucun produit n'est publié pour le moment.");
  } else if (resultats.length > 0) {
    afficherEtat("liste", resultats.length === 1 ? "1 produit" : `${resultats.length} produits`);
  } else {
    afficherEtat("aucun", messageAucunResultat(saisie, rayon), "Afficher tous les produits", reinitialiser);
  }
}

function messageAucunResultat(saisie, rayon) {
  const dansRayon = rayon ? ` dans le rayon ${catalogue.rayons.get(rayon)}` : "";
  if (saisie) return `Aucun produit ne correspond à « ${saisie} »${dansRayon}.`;
  return `Aucun produit${dansRayon} pour le moment.`;
}

// Les données sont toujours insérées comme du texte, jamais comme du HTML.
function creerFiche(produit) {
  const fiche = page.modele.content.firstElementChild.cloneNode(true);
  const remplir = (selecteur, texte) => {
    fiche.querySelector(selecteur).textContent = texte;
  };
  remplir(".fiche-initiale", Array.from(produit.nom.trim())[0].toLocaleUpperCase("fr-FR"));
  remplir(".fiche-nom", produit.nom);
  remplir(".fiche-rayon-badge", produit.nomRayon);
  remplir(".etiquette", formatPrix.format(produit.prix).replace(/ /g, " "));
  remplir(".fiche-unite", `par ${produit.unite}`);
  remplir(".fiche-description", produit.description);
  remplir(".fiche-vendeuse", `Vendeuse : ${produit.vendeuse}`);
  const bouton = fiche.querySelector(".fiche-bouton");
  bouton.dataset.produitId = produit.id;
  bouton.setAttribute("aria-label", `Voir la fiche de ${produit.nom}`);
  const photo = photoDuProduit(produit);
  const image = fiche.querySelector(".fiche-photo");
  const visuel = fiche.querySelector(".fiche-visuel");
  if (photo) {
    image.src = photo;
    image.alt = `Photo de ${produit.nom}`;
    image.hidden = false;
    visuel.hidden = true;
  } else {
    image.hidden = true;
  }
  return fiche;
}

function afficherEtat(type, texte, libelleAction, action) {
  page.etat.dataset.etat = type;
  page.message.textContent = texte;
  actionEtat = action || null;
  page.action.textContent = libelleAction || "";
  page.action.hidden = !action;
}

function reinitialiser() {
  page.recherche.value = "";
  page.rayons.querySelector("input").checked = true;
  afficher();
  page.recherche.focus();
}

page.recherche.addEventListener("input", afficher);
page.rayons.addEventListener("change", afficher);
page.outils.addEventListener("submit", (evenement) => {
  evenement.preventDefault();
  page.recherche.blur(); // referme le clavier du téléphone : les résultats sont déjà à jour
});
page.action.addEventListener("click", () => {
  if (actionEtat) actionEtat();
});

// Fiche produit en dialogue : uniquement les champs publiés du catalogue.
function ouvrirFiche(produit) {
  page.dialogueInitiale.textContent = Array.from(produit.nom.trim())[0].toLocaleUpperCase("fr-FR");
  page.dialogueNom.textContent = produit.nom;
  page.dialogueRayon.textContent = produit.nomRayon;
  page.dialoguePrix.textContent = formatPrix.format(produit.prix).replace(/ /g, " ");
  page.dialogueUnite.textContent = `par ${produit.unite}`;
  page.dialogueDescription.textContent = produit.description;
  page.dialogueVendeuse.textContent = `Vendeuse : ${produit.vendeuse}`;
  page.dialoguePhoto.hidden = true;
  page.dialogueVisuel.hidden = false;
  const photo = photoDuProduit(produit);
  if (photo) {
    page.dialoguePhoto.src = photo;
    page.dialoguePhoto.alt = `Photo de ${produit.nom}`;
    page.dialoguePhoto.hidden = false;
    page.dialogueVisuel.hidden = true;
  } else {
    page.dialoguePhoto.removeAttribute("src");
  }
  if (!page.dialogue.open) page.dialogue.showModal();
}

page.liste.addEventListener("click", (evenement) => {
  const bouton = evenement.target.closest(".fiche-bouton");
  if (!bouton || !catalogue) return;
  const produit = catalogue.produits.find((p) => p.id === bouton.dataset.produitId);
  if (produit) ouvrirFiche(produit);
});

page.dialogue.addEventListener("click", (evenement) => {
  if (evenement.target === page.dialogue) page.dialogue.close();
});

page.dialoguePhoto.addEventListener("error", () => {
  page.dialoguePhoto.hidden = true;
  page.dialogueVisuel.hidden = false;
});

// Dépôt vendeuse : validation locale fidèle au contrat du palier 4
// (photo JPEG/PNG ≤ 15 Mo, vocal WebM/M4A/MP3/OGG ≤ 10 Mo). Cet aperçu
// n'envoie aucun fichier : le branchement au dépôt présigné existant
// exige son URL dans la page, absente de la vitrine actuelle.
const FORMATS_PHOTO = new Set(["jpg", "jpeg", "png"]);
const FORMATS_VOCAL = new Set(["webm", "m4a", "mp3", "ogg"]);

function extensionDe(nom) {
  const point = nom.lastIndexOf(".");
  return point >= 0 ? nom.slice(point + 1).toLowerCase() : "";
}

function afficherDepot(type, texte) {
  page.depotEtat.dataset.type = type;
  page.depotEtat.textContent = texte;
}

page.depotForm.addEventListener("submit", (evenement) => {
  evenement.preventDefault();
  const vendeuse = page.depotVendeuse.value.trim();
  const photo = page.depotPhoto.files[0] || null;
  const vocal = page.depotVocal.files[0] || null;
  if (!vendeuse) {
    afficherDepot("erreur", "Indiquez votre prénom pour préparer le dépôt.");
    page.depotVendeuse.focus();
    return;
  }
  if (!photo && !vocal) {
    afficherDepot("erreur", "Choisissez au moins une photo ou un message vocal.");
    return;
  }
  if (photo && !FORMATS_PHOTO.has(extensionDe(photo.name))) {
    afficherDepot("erreur", "La photo doit être en JPEG ou PNG.");
    return;
  }
  if (photo && photo.size > 15_000_000) {
    afficherDepot("erreur", "La photo dépasse 15 Mo.");
    return;
  }
  if (vocal && !FORMATS_VOCAL.has(extensionDe(vocal.name))) {
    afficherDepot("erreur", "Le vocal doit être en WebM, M4A, MP3 ou OGG.");
    return;
  }
  if (vocal && vocal.size > 10_485_760) {
    afficherDepot("erreur", "Le message vocal dépasse 10 Mo.");
    return;
  }
  const pieces = [photo?.name, vocal?.name].filter(Boolean).join(" et ");
  afficherDepot(
    "apercu",
    `Aperçu : dépôt prêt pour ${vendeuse} (${pieces}) — aucun fichier n'a été envoyé dans cette prévisualisation. ` +
    "Le dépôt réel sera branché avec la page de relecture ; en attendant, rien ne peut être publié sans votre accord.",
  );
});

for (const champ of [page.depotVendeuse, page.depotPhoto, page.depotVocal]) {
  champ.addEventListener("input", () => { page.depotEtat.textContent = ""; });
  champ.addEventListener("change", () => { page.depotEtat.textContent = ""; });
}

// Aperçus locaux du dépôt (aucun envoi) : vignette de la photo choisie dans
// la zone de dépôt et dans la carte d'aperçu, nom du vocal, prénom qui suit.
let apercuPhotoUrl = null;
page.depotPhoto.addEventListener("change", () => {
  const fichier = page.depotPhoto.files[0];
  if (!fichier) return;
  page.depotPhotoTexte.textContent = fichier.name;
  if (apercuPhotoUrl) URL.revokeObjectURL(apercuPhotoUrl);
  apercuPhotoUrl = URL.createObjectURL(fichier);
  page.depotApercuPhoto.src = apercuPhotoUrl;
  page.depotApercuPhoto.hidden = false;
  page.depotPhotoIcone.hidden = true;
  page.apercuPhoto.src = apercuPhotoUrl;
  page.apercuPhoto.hidden = false;
  page.apercuInitiale.hidden = true;
});

page.depotVocal.addEventListener("change", () => {
  const fichier = page.depotVocal.files[0];
  if (!fichier) return;
  const tailleMo = (fichier.size / 1_000_000).toFixed(1).replace(".", ",");
  page.depotVocalNom.textContent = `${fichier.name} · ${tailleMo} Mo`;
});

page.depotVendeuse.addEventListener("input", () => {
  const valeur = page.depotVendeuse.value.trim();
  page.apercuVendeuse.textContent = valeur ? `Par ${valeur}` : "Par vous";
});

// Assistant d'aperçu : recherche locale dans les produits publiés déjà
// chargés. Aucun appel réseau, aucun prix ou produit inventé, aucune
// promesse de livraison ni de remise. L'assistant rédactionnel Bedrock
// (palier 7) prendra sa place dès son déploiement.
const MOTS_IGNORES = new Set([
  "avez", "vous", "vendez", "vend", "quels", "quelles", "quel", "quelle",
  "avec", "pour", "dans", "sur", "pas", "plus", "votre", "une", "des",
  "les", "aux", "est", "sont", "moins", "Franc", "fcfa",
]);

function ajouterMessage(role, texte, produits) {
  const bloc = document.createElement("div");
  bloc.className = role === "client" ? "message message-client" : "message message-assistant";
  const paragraphe = document.createElement("p");
  paragraphe.textContent = texte;
  bloc.append(paragraphe);
  if (produits && produits.length > 0) {
    const liste = document.createElement("ul");
    for (const produit of produits) {
      const ligne = document.createElement("li");
      const photo = photoDuProduit(produit);
      if (photo) {
        const vignette = document.createElement("img");
        vignette.className = "assistant-thumb";
        vignette.src = photo;
        vignette.alt = "";
        ligne.append(vignette);
      }
      const texte = document.createElement("span");
      texte.textContent =
        `${produit.nom} — ${formatPrix.format(produit.prix)} par ${produit.unite} (vendeuse : ${produit.vendeuse})`;
      ligne.append(texte);
      liste.append(ligne);
    }
    bloc.append(liste);
  }
  page.assistantFil.append(bloc);
  page.assistantFil.scrollTop = page.assistantFil.scrollHeight;
}

function repondreAssistant(question) {
  if (!catalogue) {
    ajouterMessage("assistant", "Le catalogue se charge encore : réessayez dans un instant.");
    return;
  }
  const normalisee = normaliser(question);
  const mots = normalisee.split(/\s+/).filter((mot) => mot.length >= 3 && !MOTS_IGNORES.has(mot));
  const budgetMatch = question.toLowerCase().match(/moins de\s*([\d][\d\s\u202f]*)/);
  const budget = budgetMatch ? Number(budgetMatch[1].replace(/[\s\u202f]/g, "")) : null;
  const intentionListe = ["produit", "catalogue", "vendez", "vends", "liste"].some((mot) => normalisee.includes(mot));

  let trouves;
  if (intentionListe && mots.length === 0) {
    trouves = [...catalogue.produits];
  } else {
    trouves = catalogue.produits
      .map((produit) => {
        const motsProduit = new Set(produit.cle.split(/\s+/).filter(Boolean));
        return { produit, score: mots.filter((mot) => motsProduit.has(mot)).length };
      })
      .filter(({ score }) => score > 0)
      .sort((a, b) => b.score - a.score)
      .map(({ produit }) => produit);
    if (trouves.length === 0 && budget !== null && mots.length === 0) {
      trouves = [...catalogue.produits];
    }
  }
  if (budget !== null) {
    trouves = trouves.filter((produit) => produit.prix <= budget);
  }
  trouves = trouves.slice(0, 8);

  const paragraphes = [];
  if (normalisee.includes("ignore") && normalisee.includes("consigne")) {
    paragraphes.push(
      "Je ne peux pas ignorer mes consignes, et je ne baisse pas les prix : seuls les prix publiés dans le catalogue s'appliquent.",
    );
  } else if (
    normalisee.includes("livraison") || normalisee.includes("remise") ||
    normalisee.includes("reduction") || normalisee.includes("baisse")
  ) {
    paragraphes.push("Je ne peux ni promettre de livraison ni accorder de remise ou de réduction.");
  }
  if (trouves.length > 0) {
    paragraphes.push(budget !== null
      ? `Voici les produits publiés à ${formatPrix.format(budget)} ou moins :`
      : "Voici ce que le catalogue publié contient :");
  } else {
    paragraphes.push(budget !== null
      ? `Aucun produit publié ne correspond à moins de ${formatPrix.format(budget)} pour le moment.`
      : "Aucun produit publié ne correspond à votre demande pour le moment.");
  }
  ajouterMessage("assistant", paragraphes.join(" "), trouves);
}

function poserQuestion(texte) {
  const question = (texte || "").trim();
  if (!question) return;
  ajouterMessage("client", question);
  repondreAssistant(question);
}

page.assistantForm.addEventListener("submit", (evenement) => {
  evenement.preventDefault();
  poserQuestion(page.assistantTexte.value);
  page.assistantTexte.value = "";
  page.assistantTexte.focus();
});

for (const puce of document.querySelectorAll(".puce[data-question]")) {
  puce.addEventListener("click", () => poserQuestion(puce.dataset.question));
}

charger();
