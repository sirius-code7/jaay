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
    console.error("Catalogue indisponible :", erreur);
    afficherEtat("erreur", "Le catalogue n'a pas pu être chargé. Vérifiez la connexion, puis réessayez.", "Réessayer", reessayer);
    return;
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
  remplir(".fiche-rayon", produit.nomRayon);
  remplir(".etiquette", formatPrix.format(produit.prix).replace(/ /g, " "));
  remplir(".fiche-unite", `par ${produit.unite}`);
  remplir(".fiche-description", produit.description);
  remplir(".fiche-vendeuse", `Vendeuse : ${produit.vendeuse}`);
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

charger();
