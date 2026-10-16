/* Adhésion (S-04), amélioration progressive : sans JavaScript, chaque étape s'envoie par un POST classique et les pièces
   partent avec le bouton « Continuer ». Avec HTMX : étapes sans rechargement, envoi de chaque pièce dès son choix avec
   une barre de progression, focus sur le résumé après chaque échange. */
(function () {
  'use strict';

  function zone() { return document.getElementById('adhesion-zone'); }

  /* Barre de progression de la pièce qui part (événement d'envoi de HTMX) */
  document.body.addEventListener('htmx:beforeRequest', function (e) {
    var entree = e.target;
    if (!entree || entree.type !== 'file') { return; }
    var piece = entree.closest('.piece');
    if (!piece || piece.querySelector('[data-envoi]')) { return; }
    var barre = document.createElement('progress');
    barre.className = 'progres'; barre.max = 100; barre.value = 0; barre.setAttribute('data-envoi', '');
    barre.setAttribute('aria-label', (entree.files[0] && entree.files[0].name) || '');
    piece.insertBefore(barre, piece.querySelector('.depot-fichier'));
  });
  document.body.addEventListener('htmx:xhr:progress', function (e) {
    var piece = e.target && e.target.closest && e.target.closest('.piece');
    var barre = piece && piece.querySelector('[data-envoi]');
    if (barre && e.detail && e.detail.lengthComputable && e.detail.total) { barre.value = Math.round(100 * e.detail.loaded / e.detail.total); }
  });

  /* Après l'échange du fragment : le focus va sur le résumé (erreur ou accusé), lu par les lecteurs d'écran */
  document.body.addEventListener('htmx:afterSwap', function (e) {
    var z = zone();
    if (!z || !(e.target === z || z.contains(e.target))) { return; }
    var cible = z.querySelector('[data-focus-apres]');
    if (cible) { cible.focus(); if (cible.scrollIntoView) { cible.scrollIntoView({ block: 'center' }); } }
  });

  /* Connexion coupée : rien n'est remplacé, la saisie est conservée, message clair */
  document.body.addEventListener('htmx:sendError', function (e) {
    var entree = e.target;
    var piece = entree && entree.closest && entree.closest('.piece');
    if (piece) {
      var barre = piece.querySelector('[data-envoi]'); if (barre) { barre.remove(); }
      if (!piece.querySelector('[data-erreur-reseau]')) {
        var p = document.createElement('p');
        p.setAttribute('data-erreur-reseau', ''); p.setAttribute('role', 'alert'); p.className = 'champ-erreur';
        p.textContent = piece.getAttribute('data-texte-reseau') || '';
        piece.insertBefore(p, piece.querySelector('.depot-fichier'));
      }
      return;
    }
    var f = document.getElementById('adhesion-formulaire');
    if (f && !f.querySelector('[data-erreur-reseau]')) {
      var m = document.createElement('p');
      m.setAttribute('data-erreur-reseau', ''); m.setAttribute('role', 'alert'); m.className = 'champ-erreur';
      m.textContent = f.getAttribute('data-texte-reseau') || '';
      var pied = f.querySelector('.etape-pied'); if (pied) { pied.before(m); }
    }
  });
})();
