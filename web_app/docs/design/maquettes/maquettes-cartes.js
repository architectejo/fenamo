/* Maquettes uniquement (cartes de membre portrait F-27, sélection commune F-28 / F-24 en lot) : simule le serveur et Alpine.
   Ne pas intégrer tel quel : dans l'application, la sélection est tenue par un petit composant Alpine (voir le guide, § 8.8).
   Paramètres : cartes-selection.html?choix=0..12 (membres déjà choisis, dans l'ordre de la liste), &cent=1 (plafond de 100 atteint),
                &deplacer=1 (ouvre la modale), &asso=0..6 (destination cochée), &erreur=vide|perimetre
                cartes-apercu.html?cas=8|3|sans-photo|repete&verso=1 */
(function () {
  'use strict';
  var D = window.FenamoDesign;
  var p = new URLSearchParams(location.search);
  var CARTES = 8, PLAFOND = 100;
  var ICONES = document.documentElement.getAttribute('data-sprite');
  var pluriel = function (n, un, plusieurs) { return n + ' ' + (n > 1 ? plusieurs : un); };

  /* ---------- Liste : sélection commune ---------- */
  var form = document.querySelector('[data-demo-selection]');
  if (form) {
    var cases = Array.prototype.slice.call(document.querySelectorAll('input[name="m"]'));
    var liste = form.querySelector('.selection-membres-puces');
    var etat = form.querySelector('.selection-membres-etat');
    var bCartes = form.querySelector('[data-action="cartes"]');
    var bRepete = form.querySelector('[data-action="repete"]');
    var bDeplacer = form.querySelector('[data-action="deplacer"]');
    var cent = p.get('cent') === '1'; /* simule 100 membres déjà choisis sur d'autres pages */
    var choisies = function () { return cases.filter(function (c) { return c.checked; }); };
    var total = function () { return cent ? PLAFOND : choisies().length; };
    var actif = function (b, oui, raison) {
      if (oui) { b.removeAttribute('aria-disabled'); b.removeAttribute('title'); }
      else { b.setAttribute('aria-disabled', 'true'); b.title = raison; }
    };
    var maj = function () {
      var ch = choisies(), n = total();
      var sansCarte = ch.filter(function (c) { return c.hasAttribute('data-sans-carte'); });
      form.hidden = n === 0;
      form.querySelectorAll('[data-demo-sel-n]').forEach(function (s) { s.textContent = n; });
      form.querySelector('[data-demo-sel-titre]').textContent = n + (n > 1 ? ' membres choisis' : ' membre choisi');
      var aide, limite = false;
      if (n >= PLAFOND) { aide = 'Plafond atteint : 100 membres au plus par déplacement. Cartes : 8 au plus.'; limite = true; }
      else if (sansCarte.length) { aide = 'Cartes : ' + pluriel(sansCarte.length, 'membre choisi n’est', 'membres choisis ne sont') + ' pas actif' + (sansCarte.length > 1 ? 's' : '') + '. Retirez-' + (sansCarte.length > 1 ? 'les' : 'le') + ' pour imprimer.'; limite = true; }
      else if (n > CARTES) { aide = 'Cartes : 8 au plus par page. Retirez-en ' + (n - CARTES) + ' pour imprimer.'; limite = true; }
      else if (n === 1) { aide = 'Sa carte seule, ou 8 exemplaires sur une page A4.'; }
      else if (n === CARTES) { aide = 'Page A4 complète : 8 cartes.'; }
      else { aide = 'Une page A4 : encore ' + pluriel(CARTES - n, 'emplacement libre.', 'emplacements libres.'); }
      form.querySelector('[data-demo-sel-aide]').textContent = aide;
      etat.classList.toggle('est-limite', limite);
      var pl = form.querySelector('.planchette');
      pl.querySelectorAll('i').forEach(function (i, k) { i.classList.toggle('plein', k < Math.min(n, CARTES)); });
      pl.classList.toggle('est-deborde', n > CARTES);
      actif(bCartes, n <= CARTES && !sansCarte.length, sansCarte.length ? 'Carte réservée aux membres actifs' : '8 cartes au plus par page');
      actif(bRepete, n === 1 && !sansCarte.length, n === 1 ? 'Carte réservée aux membres actifs' : 'Un seul membre pour 8 exemplaires');
      actif(bDeplacer, n <= PLAFOND, '100 membres au plus');
      /* Plafond : les cases non cochées se désactivent */
      cases.forEach(function (c) { if (!c.checked) { c.disabled = n >= PLAFOND; c.closest('label').title = n >= PLAFOND ? '100 membres au plus' : ''; } });
      liste.innerHTML = '';
      ch.forEach(function (c) {
        var li = document.createElement('li'), b = document.createElement('button');
        b.type = 'button'; b.className = 'puce' + (c.hasAttribute('data-sans-carte') ? ' est-sans-carte' : '');
        b.setAttribute('aria-label', 'Retirer ' + c.getAttribute('data-nom') + (c.hasAttribute('data-sans-carte') ? ' (sans carte : membre non actif)' : ''));
        b.innerHTML = '<span></span><svg class="ic" aria-hidden="true" focusable="false"><use href="' + ICONES + '#i-x"></use></svg>';
        b.firstChild.textContent = c.getAttribute('data-nom');
        b.addEventListener('click', function () { c.checked = false; maj(); });
        li.appendChild(b); liste.appendChild(li);
      });
    };
    cases.forEach(function (c) { c.addEventListener('change', maj); });
    form.querySelector('[data-demo-vider]').addEventListener('click', function () { cent = false; cases.forEach(function (c) { c.checked = false; }); maj(); });
    /* Bouton inactif : il reste focalisable, un appui explique pourquoi (la raison est aussi dans la ligne d'aide) */
    form.addEventListener('click', function (e) {
      var b = e.target.closest('[aria-disabled="true"]');
      if (b) { e.preventDefault(); if (D) { D.bulle({ message: b.title, detail: form.querySelector('[data-demo-sel-aide]').textContent, niveau: 'alerte' }); } }
    });
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var b = e.submitter;
      if (b && b.getAttribute('aria-disabled') === 'true') { return; }
      if (b && b.value === 'repete') { location.href = 'cartes-apercu.html?cas=repete'; return; }
      location.href = 'cartes-apercu.html?cas=' + Math.min(total(), CARTES);
    });

    /* ---------- Modale « Changer d'association membre » ---------- */
    var m = document.getElementById('modale-deplacer');
    var fm = m.querySelector('[data-demo-deplacer]');
    var radios = Array.prototype.slice.call(fm.querySelectorAll('input[name="association"]'));
    var ul = fm.querySelector('[data-demo-dep-liste]');
    var plus = fm.querySelector('[data-demo-dep-plus]');
    var erreur = fm.querySelector('#dep-erreur');
    var preparer = function () {
      var ch = choisies(), n = total();
      fm.querySelector('[data-demo-dep-sous]').textContent = n + (n > 1 ? ' membres choisis' : ' membre choisi');
      ul.innerHTML = '';
      ch.forEach(function (c) {
        var li = document.createElement('li');
        li.innerHTML = '<strong></strong><span class="meta"></span>';
        li.firstChild.textContent = c.getAttribute('data-nom');
        li.lastChild.textContent = c.getAttribute('data-asso') || 'Sans association membre';
        li.setAttribute('data-asso', c.getAttribute('data-asso'));
        ul.appendChild(li);
      });
      ul.classList.remove('est-deplie');
      plus.hidden = ch.length <= 3;
      fm.querySelector('[data-demo-dep-total]').textContent = ch.length;
      resume();
    };
    var resume = function () {
      var r = radios.filter(function (x) { return x.checked; })[0];
      var n = total(), txt = fm.querySelector('[data-demo-dep-resume]'), val = fm.querySelector('[data-demo-dep-valider]');
      ul.querySelectorAll('li').forEach(function (li) { li.classList.remove('est-deja'); });
      if (!r) { txt.textContent = 'Choisissez une association membre : le résumé du déplacement s’affiche ici.'; val.textContent = 'Déplacer ' + (n > 1 ? 'les ' + n + ' membres' : 'le membre'); return; }
      var nom = r.closest('label').getAttribute('data-nom-asso');
      var deja = Array.prototype.slice.call(ul.querySelectorAll('li')).filter(function (li) { return li.getAttribute('data-asso') === nom; });
      deja.forEach(function (li) { li.classList.add('est-deja'); });
      var bouge = n - deja.length;
      txt.innerHTML = '';
      var s = document.createElement('strong'); s.textContent = pluriel(bouge, 'membre passe', 'membres passent') + ' à ' + nom + '.';
      txt.appendChild(s);
      if (deja.length) { txt.appendChild(document.createTextNode(' ' + pluriel(deja.length, 'membre y est', 'membres y sont') + ' déjà : inchangé' + (deja.length > 1 ? 's' : '') + '.')); }
      val.textContent = 'Déplacer ' + (bouge > 1 ? 'les ' + bouge + ' membres' : 'le membre');
    };
    radios.forEach(function (r) { r.addEventListener('change', function () { erreur.hidden = true; resume(); }); });
    plus.addEventListener('click', function () { ul.classList.add('est-deplie'); plus.hidden = true; });
    /* Recherche : dans l'application, hx-get pendant la frappe (delay:300ms) renvoie la liste filtrée */
    fm.querySelector('[data-demo-dep-q]').addEventListener('input', function (e) {
      var q = e.target.value.trim().toLowerCase(), vus = 0;
      fm.querySelectorAll('.choix--associations label').forEach(function (l) {
        var ok = !q || l.textContent.toLowerCase().indexOf(q) >= 0; l.hidden = !ok; if (ok) { vus++; }
      });
      fm.querySelector('[data-demo-dep-aucune]').hidden = vus > 0;
    });
    bDeplacer.addEventListener('click', function () {
      if (bDeplacer.getAttribute('aria-disabled') === 'true') { return; }
      preparer(); D.ouvrirModale('#modale-deplacer');
    });
    fm.addEventListener('submit', function (e) {
      e.preventDefault();
      var r = radios.filter(function (x) { return x.checked; })[0];
      if (!r) { erreur.hidden = false; fm.querySelector('.choix--associations input').focus(); return; }
      if (p.get('erreur') === 'perimetre') { fm.querySelector('[data-demo-dep-refus]').hidden = false; fm.querySelector('.feuille-corps').scrollTop = 0; return; }
      var nom = r.closest('label').getAttribute('data-nom-asso');
      var deja = ul.querySelectorAll('li.est-deja').length, bouge = total() - deja;
      choisies().forEach(function (c) {
        if (c.getAttribute('data-asso') !== nom) {
          var td = c.closest('tr').querySelector('td[data-libelle="Association membre"]');
          td.textContent = nom; td.classList.remove('est-vide'); c.setAttribute('data-asso', nom);
        }
        c.checked = false;
      });
      cent = false;
      D.fermerModale('#modale-deplacer');
      D.bulle({ message: pluriel(bouge, 'membre déplacé', 'membres déplacés'), detail: 'Rattaché' + (bouge > 1 ? 's' : '') + ' à ' + nom + '.' + (deja ? ' ' + pluriel(deja, 'membre y était', 'membres y étaient') + ' déjà.' : ''), niveau: 'success' });
      maj();
    });

    var k = Math.min(parseInt(p.get('choix') || '0', 10) || 0, cases.length);
    cases.slice(0, k).forEach(function (c) { c.checked = true; });
    maj();
    if (p.get('deplacer') === '1') {
      preparer();
      if (p.get('asso')) { radios[parseInt(p.get('asso'), 10)].checked = true; resume(); }
      if (p.get('erreur') === 'vide') { erreur.hidden = false; }
      if (p.get('erreur') === 'perimetre') { fm.querySelector('[data-demo-dep-refus]').hidden = false; }
      setTimeout(function () { D.ouvrirModale('#modale-deplacer'); }, 0);
    }
  }

  /* ---------- Aperçu : cas de la planche ---------- */
  var planche = document.querySelector('.planche');
  if (planche && !form) {
    var cas = p.get('cas') || '8';
    var rectos = document.querySelectorAll('.planche:not(.planche--verso) .carte-imp');
    var versos = document.querySelectorAll('.planche--verso .carte-imp');
    var libre = function (el) {
      var d = document.createElement('div'); d.className = 'planche-libre'; d.textContent = 'Emplacement libre';
      el.replaceWith(d);
    };
    var n = 8, nom = '';
    if (/^[1-7]$/.test(cas)) {
      n = parseInt(cas, 10);
      for (var i = n; i < 8; i++) { libre(rectos[i]); libre(versos[i]); }
    }
    if (cas === 'repete') {
      /* Un seul membre × 8 : la même carte dans les 8 cases ; le verso ne change pas (logo seul) */
      var modele = document.querySelector('[data-demo-repete]').content.firstElementChild;
      rectos.forEach(function (c) { c.replaceWith(modele.cloneNode(true)); });
      nom = modele.getAttribute('aria-label').replace(/^Carte de membre de /, '').replace(/, N°.*$/, '');
      versos.forEach(function (v) { v.setAttribute('aria-label', 'Verso de la carte de ' + nom); });
    }
    if (cas === 'sans-photo') {
      [1, 6].forEach(function (k) { var ph = rectos[k].querySelector('.carte-imp-photo'); ph.className = 'carte-imp-photo carte-imp-photo--vide'; ph.innerHTML = ''; ph.textContent = 'Photo'; });
      document.querySelector('[data-demo-sans-photo]').hidden = false;
    }
    var resume2 = document.querySelector('[data-demo-apercu-resume]');
    if (cas === 'repete') {
      document.querySelector('[data-demo-apercu-titre]').textContent = 'Carte de ' + nom;
      resume2.innerHTML = '<span class="chiffres">8</span> exemplaires · page complète';
      document.querySelector('[data-demo-imprimer-texte]').textContent = 'Imprimer les 8 exemplaires';
      document.querySelector('[data-demo-retour]').href = 'cartes-selection.html?choix=1';
    } else {
      resume2.innerHTML = '<span class="chiffres">' + n + '</span> ' + (n > 1 ? 'cartes' : 'carte') + ' · ' + (n === 8 ? 'page complète' : pluriel(8 - n, 'emplacement libre', 'emplacements libres'));
      document.querySelector('[data-demo-imprimer-texte]').textContent = n > 1 ? 'Imprimer les ' + n + ' cartes' : 'Imprimer la carte';
      document.querySelector('[data-demo-retour]').href = 'cartes-selection.html?choix=' + n;
    }
    var verso = document.querySelector('[data-demo-verso]'), bloc = document.querySelector('[data-demo-verso-bloc]');
    var montrer = function () { bloc.hidden = !verso.checked; };
    verso.checked = p.get('verso') === '1';
    verso.addEventListener('change', montrer); montrer();
    document.querySelector('[data-imprimer]').addEventListener('click', function () { window.print(); });
  }
})();
