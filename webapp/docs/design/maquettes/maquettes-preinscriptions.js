/* Maquettes seulement (à ne pas intégrer) : pré-enregistrements F-17, F-17b, F-20d.
   [data-demo-si="cle=a|b autre="] : visible si chaque paramètre de l'adresse a l'une des valeurs (vide = absent).
   ?modale=<id sans « modale- »> ouvre une modale ; [data-demo-ouvrir] s'ouvre au chargement (?ouvrir=non l'en empêche).
   ?erreur=motif met le motif d'annulation en erreur ; ?menu=1 déplie le premier menu « Autres ».
   [data-demo-bulle="Message|Détail"] : ferme la modale et montre la bulle (dans l'application : HX-Trigger). */
(function () {
  'use strict';
  var D = window.FenamoDesign, p = new URLSearchParams(location.search);
  document.querySelectorAll('[data-demo-si]').forEach(function (el) {
    el.hidden = !el.getAttribute('data-demo-si').split(/\s+/).every(function (c) {
      var i = c.indexOf('='); return c.slice(i + 1).split('|').indexOf(p.get(c.slice(0, i)) || '') !== -1;
    });
  });
  if (p.get('erreur') === 'motif') { document.querySelectorAll('[data-demo-erreur-modale]').forEach(function (c) { c.classList.add('champ--erreur'); var s = c.querySelector('select'); if (s) { s.setAttribute('aria-invalid', 'true'); } }); }
  window.addEventListener('load', function () {
    var auto = document.querySelector('[data-demo-ouvrir]');
    if (p.get('modale')) { D.ouvrirModale('#modale-' + p.get('modale')); }
    else if (auto && p.get('ouvrir') !== 'non') { D.ouvrirModale(auto); }
    if (p.get('menu') === '1') { var b = document.querySelector('[data-menu-actions]'); if (b) { b.click(); } }
  });
  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-demo-bulle]');
    if (b) { var t = b.getAttribute('data-demo-bulle').split('|'); D.fermerModale(); D.bulle({ message: t[0], detail: t[1], niveau: 'success' }); return; }
    var m = e.target.closest('[data-menu-actions]');
    document.querySelectorAll('.menu-actions-liste:not([hidden])').forEach(function (l) { if (!m || l !== m.nextElementSibling) { l.hidden = true; l.previousElementSibling.setAttribute('aria-expanded', 'false'); } });
    if (m) { var l = m.nextElementSibling; l.hidden = !l.hidden; m.setAttribute('aria-expanded', String(!l.hidden)); return; }
    if (e.target.closest('.menu-actions-liste [data-ouvre-modale]')) { e.target.closest('.menu-actions-liste').hidden = true; }
    if (e.target.closest('[data-imprimer]')) { window.print(); }
  });
})();
