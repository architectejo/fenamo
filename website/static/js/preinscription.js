/* Pré-enregistrement (S-14) : images réduites dans le navigateur (canvas, ~300 Ko), envoi avec progression. */
(function () {
'use strict';
var doc = document, fenetre = window, TAILLE_VISEE = 307200, QUALITES = [.8, .7, .6, .5];

function un(sel, racine) { return (racine || doc).querySelector(sel); }
function tous(sel, racine) { return [].slice.call((racine || doc).querySelectorAll(sel)); }
var cache;
function textes() { try { return cache || (cache = JSON.parse(un('#preins-formulaire').dataset.textes)); } catch (e) { return {}; } }
function formaterTaille(octets) { var t = textes(); return octets < 1048576 ? Math.round(octets / 1024) + ' ' + t.ko : (octets / 1048576).toFixed(1).replace('.', ',') + ' ' + t.mo; }
function icone(nom) { return '<svg class="ic" aria-hidden="true"><use href="' + un('use').getAttribute('href').split('#')[0] + '#i-' + nom + '"></use></svg>'; }
function reduireImage(fichier, coteMax) {
 return new Promise(function (reussi, echoue) {
  var adresse = URL.createObjectURL(fichier), image = new Image(), essais = 0, echelle;
  image.onerror = function () { URL.revokeObjectURL(adresse); echoue(); };
  image.onload = function () {
   URL.revokeObjectURL(adresse); echelle = Math.min(1, coteMax / Math.max(image.width, image.height));
   (function essayer() {
    var toile = doc.createElement('canvas'), dessin;
    toile.width = Math.round(image.width * echelle) || 1; toile.height = Math.round(image.height * echelle) || 1;
    dessin = toile.getContext('2d'); dessin.fillStyle = '#fff'; dessin.fillRect(0, 0, toile.width, toile.height); dessin.drawImage(image, 0, 0, toile.width, toile.height);
    toile.toBlob(function (blob) { if (!blob) { echoue(); } else if (blob.size <= TAILLE_VISEE || essais > 10) { reussi(blob); } else { if (++essais % 4 === 0) { echelle *= .8; } essayer(); } }, 'image/jpeg', QUALITES[essais % 4]);
   })();
  };
  image.src = adresse;
 });
}
function liberer(zone) { if (zone.apercuUrl) { URL.revokeObjectURL(zone.apercuUrl); } zone.apercuUrl = zone.blobReduit = null; zone.version = (zone.version || 0) + 1; zone.occupee = 0; }
function afficherCarte(zone, classe, fichier, message, nomIcone, tailles, actions) {
 var carte = doc.createElement('div'), cible = un('[data-etat]', zone);
 carte.className = 'compression compression--' + classe; carte.setAttribute('aria-live', 'polite');
 carte.innerHTML = '<span class="compression-apercu' + (zone.dataset.ajout === 'photo' ? '' : ' compression-apercu--piece') + '" aria-hidden="true">' + (zone.apercuUrl ? '<img alt="" src="' + zone.apercuUrl + '">' : icone('image')) +
  '</span><div><span class="compression-nom"></span><span class="compression-etat">' + icone(nomIcone) + '<span></span></span><p class="compression-tailles">' + tailles + '</p></div><div class="compression-actions"></div>';
 un('.compression-nom', carte).textContent = fichier.name.slice(0, 80); un('.compression-etat span', carte).textContent = message;
 actions.forEach(function (action) { var bouton = doc.createElement('button'); bouton.type = 'button'; bouton.className = 'bouton' + (action[2] ? ' bouton--discret' : ''); bouton.textContent = action[0]; bouton.onclick = action[1]; un('.compression-actions', carte).appendChild(bouton); });
 cible.innerHTML = ''; cible.appendChild(carte); un('[data-depot]', zone).classList.add('lecteur');
}
function retirer(zone) { liberer(zone); un('[data-etat]', zone).innerHTML = ''; un('[data-depot]', zone).classList.remove('lecteur'); un('input', zone).value = ''; majTotal(); }
function majTotal() {
 var total = 0, occupee = 0, envoi = un('[data-envoi]'), affichage = un('[data-total]');
 tous('[data-ajout]').forEach(function (zone) { total += zone.blobReduit ? zone.blobReduit.size : 0; occupee = occupee || zone.occupee; });
 affichage.hidden = !total; affichage.textContent = total ? textes().total.replace('%s', formaterTaille(total)) : '';
 if (!envoi.hasAttribute('aria-busy')) { envoi.disabled = !!occupee; }
}
function choisirFichier(champ) {
 var zone = champ.closest('[data-ajout]'), fichier = champ.files[0], t = textes(), version, avant,
  rouvrir = function () { champ.click(); }, effacer = function () { retirer(zone); },
  erreur = function (message) { afficherCarte(zone, 'erreur', fichier, message, 'triangle-alert', '', [[t.autre, rouvrir]]); };
 if (!fichier) { return; }
 liberer(zone); version = zone.version; avant = '<span>' + t.avant + ' <b>' + formaterTaille(fichier.size) + '</b></span>';
 if (!/^image\/(jpeg|png)$/.test(fichier.type)) { erreur(t.format); return; }
 zone.occupee = 1; afficherCarte(zone, 'en-cours', fichier, t.enCours, 'loader-circle', avant, [[t.annuler, effacer, 1]]); majTotal();
 reduireImage(fichier, zone.dataset.ajout === 'photo' ? 1280 : 1600).then(function (blob) {
  if (zone.version !== version) { return; }
  zone.occupee = 0; zone.blobReduit = blob; zone.apercuUrl = URL.createObjectURL(blob);
  afficherCarte(zone, 'fait', fichier, t.fait, 'circle-check', avant + '<span>' + t.apres + ' <b>' + formaterTaille(blob.size) + '</b></span>', [[t.remplacer, rouvrir], [t.retirer, effacer, 1]]); majTotal();
 }, function () {
  if (zone.version !== version) { return; }
  zone.occupee = 0;
  if (fichier.size <= 2097152) { zone.blobReduit = fichier; afficherCarte(zone, 'brut', fichier, t.brut, 'triangle-alert', avant, [[t.retirer, effacer, 1]]); } else { erreur(t.lourd); }
  majTotal();
 });
}
function remplacerZone(html) {
 var modele = doc.createElement('template'), zone = doc.getElementById('preins-zone'), anciennes = tous('[data-ajout]', zone), impression, focus;
 modele.innerHTML = html; impression = un('#preins-impression', modele.content);
 if (impression) { impression.remove(); doc.getElementById('preins-impression').replaceWith(impression); }
 zone.replaceChildren(modele.content);
 tous('[data-ajout]', zone).forEach(function (nouvelle, rang) { if (anciennes[rang] && !un('[data-err]', nouvelle)) { nouvelle.replaceWith(anciennes[rang]); anciennes[rang] = 0; } });
 anciennes.forEach(function (ancienne) { if (ancienne) { liberer(ancienne); } });
 if (fenetre.htmx) { htmx.process(zone); }
 focus = un('[data-focus-apres]', zone); if (focus) { focus.focus(); focus.scrollIntoView({ block: 'center' }); }
 if (un('[data-total]')) { majTotal(); }
}
// « Autre image » remplace le bouton qui avait le focus : on le rend au champ de saisie des caractères (lecteur d'écran et clavier)
doc.addEventListener('htmx:afterSwap', function (evt) { if (evt.target && evt.target.id === 'p-captcha-zone') { var champ = doc.getElementById('p-captcha'); if (champ) { champ.focus(); } } });
doc.addEventListener('change', function (evt) { if (evt.target.type === 'file' && evt.target.closest('[data-ajout]')) { choisirFichier(evt.target); } });
doc.addEventListener('submit', function (evt) {
 var formulaire = evt.target, envoi = un('[data-envoi]', formulaire), t, donnees, progression, requete, roue;
 if (formulaire.id !== 'preins-formulaire' || !fenetre.FormData) { return; }
 evt.preventDefault();
 if (envoi.disabled) { return; }
 t = textes(); donnees = new FormData(formulaire); progression = un('[data-progres]', formulaire); requete = new XMLHttpRequest();
 ['photo', 'piece_identite'].forEach(function (nom) { var blob = un('[data-ajout=' + nom + ']', formulaire).blobReduit; donnees.delete(nom); if (blob) { donnees.append(nom, blob, nom + (blob.type === 'image/png' ? '.png' : '.jpg')); } });
 envoi.disabled = true; envoi.setAttribute('aria-busy', 'true'); un('span', envoi).textContent = t.enCoursEnvoi;
 roue = un('use', envoi); roue.setAttribute('href', roue.getAttribute('href').replace(/#.*/, '#i-loader-circle')); un('svg', envoi).classList.add('roue');
 requete.open('POST', formulaire.action); requete.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
 requete.upload.onprogress = function (avance) { if (avance.lengthComputable) { progression.hidden = false; un('progress', progression).value = Math.round(100 * avance.loaded / avance.total); un('p', progression).textContent = t.progres.replace('%(a)s', formaterTaille(avance.loaded)).replace('%(b)s', formaterTaille(avance.total)); } };
 requete.onload = function () { if (requete.getResponseHeader('X-Preins')) { remplacerZone(requete.responseText); } else { echec(); } };
 requete.onerror = requete.ontimeout = echec;
 function echec() { var message = doc.createElement('p'); message.className = 'champ-erreur'; message.setAttribute('role', 'alert'); message.textContent = t.reseau; envoi.disabled = false; envoi.removeAttribute('aria-busy'); progression.hidden = true; un('.formulaire-pied', formulaire).prepend(message); }
 requete.send(donnees);
});
})();
