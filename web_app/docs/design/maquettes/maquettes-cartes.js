/* Maquettes uniquement (cartes de membre imprimables, F-27) : simule le serveur et Alpine.
   Ne pas intégrer tel quel : dans l'application, la sélection est tenue par un petit composant Alpine (voir le guide, § 8.8).
   Paramètres : cartes-selection.html?choix=0..8 (membres déjà choisis)
                cartes-apercu.html?cas=8|3|sans-logo|sans-photo&verso=1 */
(function () {
  'use strict';
  var D = window.FenamoDesign;
  var p = new URLSearchParams(location.search);
  var MAX = 8;
  var ICONES = document.documentElement.getAttribute('data-sprite');

  /* ---------- Liste : choisir jusqu'à 8 membres ---------- */
  var form = document.querySelector('[data-demo-selection]');
  if (form) {
    var cases = Array.prototype.slice.call(document.querySelectorAll('input[name="m"]'));
    var liste = form.querySelector('.selection-cartes-puces');
    var etat = form.querySelector('.selection-cartes-etat');
    var maj = function () {
      var choisies = cases.filter(function (c) { return c.checked; });
      var n = choisies.length, complet = n >= MAX;
      form.hidden = n === 0;
      form.querySelector('[data-demo-sel-n]').textContent = n;
      form.querySelector('[data-demo-sel-titre]').textContent = n + (n > 1 ? ' cartes' : ' carte') + ' sur ' + MAX;
      form.querySelector('[data-demo-sel-aide]').textContent = complet
        ? 'Page complète : imprimez d’abord ces 8 cartes.'
        : 'Une page A4 : encore ' + (MAX - n) + (MAX - n > 1 ? ' emplacements libres.' : ' emplacement libre.');
      etat.classList.toggle('est-complet', complet);
      form.querySelectorAll('.planchette i').forEach(function (i, k) { i.classList.toggle('plein', k < n); });
      cases.forEach(function (c) { if (!c.checked) { c.disabled = complet; c.closest('label').title = complet ? 'Page complète : 8 cartes au plus' : ''; } });
      liste.innerHTML = '';
      choisies.forEach(function (c) {
        var li = document.createElement('li'), b = document.createElement('button');
        b.type = 'button'; b.className = 'puce'; b.setAttribute('aria-label', 'Retirer ' + c.getAttribute('data-nom'));
        b.innerHTML = '<span></span><svg class="ic" aria-hidden="true" focusable="false"><use href="' + ICONES + '#i-x"></use></svg>';
        b.firstChild.textContent = c.getAttribute('data-nom');
        b.addEventListener('click', function () { c.checked = false; maj(); });
        li.appendChild(b); liste.appendChild(li);
      });
    };
    cases.forEach(function (c) { c.addEventListener('change', maj); });
    /* Au-delà de 8 : la case est désactivée ; un appui sur la ligne explique pourquoi */
    document.querySelectorAll('.choix-carte').forEach(function (l) {
      l.addEventListener('click', function () {
        var c = l.querySelector('input');
        if (c.disabled && !c.hasAttribute('data-indisponible') && D) {
          D.bulle({ message: '8 cartes au plus', detail: 'Une page A4 contient 8 cartes. Imprimez celles-ci ou retirez-en une.', niveau: 'alerte' });
        }
      });
    });
    form.querySelector('[data-demo-vider]').addEventListener('click', function () { cases.forEach(function (c) { c.checked = false; }); maj(); });
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var n = cases.filter(function (c) { return c.checked; }).length;
      location.href = 'cartes-apercu.html?cas=' + (n >= MAX ? 8 : n);
    });
    var k = Math.min(parseInt(p.get('choix') || '0', 10) || 0, MAX);
    cases.slice(0, k).forEach(function (c) { c.checked = true; });
    maj();
  }

  /* ---------- Aperçu : cas de la planche ---------- */
  var planche = document.querySelector('.planche');
  if (planche && !document.querySelector('[data-demo-selection]')) {
    var cas = p.get('cas') || '8';
    var rectos = document.querySelectorAll('.planche:not(.planche--verso) .carte-imp');
    var versos = document.querySelectorAll('.planche--verso .carte-imp');
    var libre = function (el) {
      var d = document.createElement('div'); d.className = 'planche-libre'; d.textContent = 'Emplacement libre';
      el.replaceWith(d);
    };
    var n = 8;
    if (/^[1-7]$/.test(cas)) {
      n = parseInt(cas, 10);
      for (var i = n; i < 8; i++) { libre(rectos[i]); libre(versos[i]); }
    }
    if (cas === 'sans-logo') {
      /* Sans logo : le N° glisse au bord droit, aucune case vide. Sans association : idem, et la ligne « Asbl » disparaît */
      [2, 6, 7].forEach(function (k) { var img = rectos[k].querySelector('.carte-imp-logo-asso'); if (img) { img.remove(); } });
      rectos[7].querySelectorAll('.carte-imp-infos--lieu > div')[1].remove();
    }
    if (cas === 'sans-photo') {
      [1, 5].forEach(function (k) { var ph = rectos[k].querySelector('.carte-imp-photo'); ph.className = 'carte-imp-photo carte-imp-photo--vide'; ph.textContent = 'Photo'; });
      document.querySelector('[data-demo-sans-photo]').hidden = false;
    }
    var resume = document.querySelector('[data-demo-apercu-resume]');
    resume.innerHTML = '<span class="chiffres">' + n + '</span> ' + (n > 1 ? 'cartes' : 'carte') + ' · ' + (n === 8 ? 'page complète' : (8 - n) + (8 - n > 1 ? ' emplacements libres' : ' emplacement libre'));
    document.querySelector('[data-demo-retour]').href = 'cartes-selection.html?choix=' + n;

    var verso = document.querySelector('[data-demo-verso]'), bloc = document.querySelector('[data-demo-verso-bloc]');
    var montrer = function () { bloc.hidden = !verso.checked; };
    verso.checked = p.get('verso') === '1';
    verso.addEventListener('change', montrer); montrer();
    document.querySelector('[data-imprimer]').addEventListener('click', function () { window.print(); });
  }
})();
