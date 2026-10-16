/* Maquettes uniquement (lot 3 : demandes d'adhésion F-12b/F-13, tarifs F-66, paiement en ligne F-65) : simule le serveur.
   Ne pas intégrer : dans l'application, ces comportements viennent des vues Django, de HTMX et de design.js.
   [data-demo-si="a=1|2 b="] : visible si chaque paramètre a une des valeurs (vide = absent).
   Paramètres : paiement-en-ligne.html?etat=actif|incomplet · demande-adhesion.html?niveau=national|&etat=renvoyee|&pieces=toutes
   · ?modale=<id> (maquettes.js) · &erreur=1 (modale de renvoi ou de tarif en erreur). */
(function () {
  'use strict';
  var D = window.FenamoDesign;
  var p = new URLSearchParams(location.search);
  document.querySelectorAll('[data-demo-si]').forEach(function (el) {
    el.hidden = !el.getAttribute('data-demo-si').split(/\s+/).every(function (c) {
      var i = c.indexOf('='); return c.slice(i + 1).split('|').indexOf(p.get(c.slice(0, i)) || '') !== -1;
    });
  });

  /* Pièces cochées : le bouton Valider n'est actif qu'avec les 4 pièces */
  var liste = document.querySelector('[data-demo-pieces]');
  function compter() {
    var cases = liste.querySelectorAll('input[type=checkbox]'), n = 0;
    cases.forEach(function (c) { if (c.checked) { n += 1; } });
    var complet = n === cases.length;
    document.querySelector('[data-demo-pieces-compte]').textContent = n + (n > 1 ? ' pièces cochées' : ' pièce cochée') + ' sur ' + cases.length + '.';
    document.querySelector('[data-demo-pieces-reste]').textContent = complet ? 'La demande peut être validée.' : 'Cochez les ' + cases.length + ' pour valider.';
    document.getElementById('pv-compte').classList.toggle('est-complet', complet);
    document.querySelectorAll('[data-demo-valider-demande]').forEach(function (b) { if (complet) { b.removeAttribute('aria-disabled'); } else if (!p.get('niveau')) { b.setAttribute('aria-disabled', 'true'); } });
  }
  if (liste) {
    if (p.get('pieces') === 'toutes' || p.get('niveau') === 'national') { liste.querySelectorAll('input').forEach(function (c) { c.checked = true; }); }
    liste.addEventListener('change', compter); compter();
  }

  /* Valider / accepter : bulle reprenant le verbe */
  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-demo-valider-demande], [data-demo-bulle]');
    if (!b) { return; }
    e.preventDefault();
    if (b.getAttribute('aria-disabled') === 'true') { D.bulle({ message: 'Validation impossible', detail: 'Cochez les 4 pièces de l\'article 9.', niveau: 'warning' }); return; }
    var t = (b.getAttribute('data-bulle') || b.getAttribute('data-demo-bulle')).split('|');
    var m = b.closest('.modale'); if (m) { D.fermerModale(m); }
    D.bulle({ message: t[0], detail: t[1], niveau: 'success' });
  });

  /* Renvoi : suggestions qui complètent le motif, motif obligatoire */
  document.addEventListener('click', function (e) {
    var s = e.target.closest('[data-demo-motif-demande]'); if (!s) { return; }
    var t = document.getElementById('mr-motif'); t.value = (t.value ? t.value + ' ' : '') + s.textContent + '.'; t.focus();
  });
  var fr = document.querySelector('[data-demo-form-renvoi-demande]');
  function erreurRenvoi() { fr.querySelector('[data-demo-champ-motif-demande]').classList.add('champ--erreur'); document.getElementById('mr-erreur').hidden = false; document.getElementById('mr-motif').setAttribute('aria-invalid', 'true'); document.getElementById('mr-motif').focus(); }
  if (fr) {
    fr.addEventListener('submit', function (e) {
      e.preventDefault();
      if (!document.getElementById('mr-motif').value.trim()) { erreurRenvoi(); return; }
      D.fermerModale(fr.closest('.modale'));
      D.bulle({ message: 'Demande renvoyée', detail: 'L\'association reçoit le motif par e-mail.', niveau: 'success' });
    });
    if (p.get('erreur')) { setTimeout(erreurRenvoi, 400); }
  }
  var ft = document.querySelector('[data-demo-form-tarif]');
  if (ft && p.get('erreur')) {
    document.getElementById('mt-date').value = '2026-09-01';
    ft.querySelector('[data-demo-champ-date]').classList.add('champ--erreur');
    document.getElementById('mt-date-err').hidden = false;
    document.getElementById('mt-date').setAttribute('aria-invalid', 'true');
  }
})();
