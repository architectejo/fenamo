/* FENAMO-RDC : guide utilisateur (instructions.md, ligne 24). À copier tel quel dans static/js/guide.js (chargé en defer, page du
   guide seulement). Aucune requête au serveur : la recherche filtre le texte déjà affiché, qui ne contient que ce que le rôle voit.

   Balisage attendu (voir docs/design/maquettes/guide-utilisateur.html et systeme-de-design.md, § 8.10) :
     [data-guide]                      conteneur ; data-txt-aucun, data-txt-un, data-txt-plusieurs : phrases d'annonce ({n}, {q})
       input[data-guide-recherche]     champ de recherche (type="search")
       [data-guide-resultat]           phrase d'annonce (aria-live="polite")
       button[data-guide-sommaire-bouton][aria-controls]  bascule du sommaire (téléphone)
       nav[data-guide-sommaire]        liens a[href="#identifiant"] vers les sections
       .guide-section[id][data-mots]   une section ; son h2 porte tabindex="-1"
       [data-guide-aucun]              état vide ; [data-guide-aucun-terme] reçoit le mot cherché ; [data-guide-effacer] vide le champ
       [data-guide-imprimer]           bouton « Imprimer le guide »
   Mouvement réduit : défilement instantané. Sans JavaScript : sommaire = liens d'ancre, tout le texte est visible. */
(function () {
  'use strict';

  var reduit = window.matchMedia('(prefers-reduced-motion: reduce)');
  var COMBINANTS = /[̀-ͯ]/g;

  /* Un caractère normalisé par caractère d'origine : les positions restent alignées pour surligner le texte d'origine. */
  function normaliser(texte) {
    var sortie = '';
    for (var i = 0; i < texte.length; i++) {
      var c = texte[i].normalize('NFD').replace(COMBINANTS, '').toLowerCase();
      sortie += c.length === 1 ? c : texte[i].toLowerCase();
    }
    return sortie;
  }

  function termes(saisie) {
    return normaliser(saisie).split(/[\s,;:.!?'’«»"()\-]+/).filter(function (t) { return t.length >= 2; });
  }

  function retirerMarques(zone) {
    zone.querySelectorAll('mark[data-guide-marque]').forEach(function (m) {
      var parent = m.parentNode;
      parent.replaceChild(document.createTextNode(m.textContent), m);
      parent.normalize();
    });
  }

  function marquer(zone, liste) {
    if (!liste.length) { return; }
    var marcheur = document.createTreeWalker(zone, NodeFilter.SHOW_TEXT, {
      acceptNode: function (n) {
        if (!n.nodeValue.trim() || n.parentNode.closest('svg, mark, .lecteur')) { return NodeFilter.FILTER_REJECT; }
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    var noeuds = [];
    while (marcheur.nextNode()) { noeuds.push(marcheur.currentNode); }
    noeuds.forEach(function (noeud) {
      var texte = noeud.nodeValue, norm = normaliser(texte), plages = [];
      liste.forEach(function (t) {
        var i = norm.indexOf(t);
        while (i !== -1) { plages.push([i, i + t.length]); i = norm.indexOf(t, i + t.length); }
      });
      if (!plages.length) { return; }
      plages.sort(function (a, b) { return a[0] - b[0]; });
      var fusion = [plages[0]];
      plages.slice(1).forEach(function (p) {
        var der = fusion[fusion.length - 1];
        if (p[0] <= der[1]) { der[1] = Math.max(der[1], p[1]); } else { fusion.push(p); }
      });
      var frag = document.createDocumentFragment(), pos = 0;
      fusion.forEach(function (p) {
        if (p[0] > pos) { frag.appendChild(document.createTextNode(texte.slice(pos, p[0]))); }
        var m = document.createElement('mark');
        m.setAttribute('data-guide-marque', '');
        m.textContent = texte.slice(p[0], p[1]);
        frag.appendChild(m);
        pos = p[1];
      });
      if (pos < texte.length) { frag.appendChild(document.createTextNode(texte.slice(pos))); }
      noeud.parentNode.replaceChild(frag, noeud);
    });
  }

  function lienDuSommaire(guide, id) {
    return guide.querySelector('[data-guide-sommaire] a[href="#' + id + '"]');
  }

  function allerA(section) {
    var titre = section.querySelector('h2') || section;
    section.scrollIntoView({ behavior: reduit.matches ? 'auto' : 'smooth', block: 'start' });
    titre.focus({ preventScroll: true });
    if (history.replaceState) { history.replaceState(null, '', '#' + section.id); }
  }

  function monter(guide) {
    if (guide.hasAttribute('data-guide-pret')) { return; }
    guide.setAttribute('data-guide-pret', '');

    var champ = guide.querySelector('[data-guide-recherche]');
    var resultat = guide.querySelector('[data-guide-resultat]');
    var aucun = guide.querySelector('[data-guide-aucun]');
    var sommaire = guide.querySelector('[data-guide-sommaire]');
    var bouton = guide.querySelector('[data-guide-sommaire-bouton]');
    var sections = Array.prototype.slice.call(guide.querySelectorAll('.guide-section'));
    var index = sections.map(function (s) { return normaliser(s.textContent + ' ' + (s.getAttribute('data-mots') || '')); });

    function annoncer(n, q) {
      if (!q) { resultat.textContent = ''; return; }
      var modele = n === 0 ? guide.getAttribute('data-txt-aucun') : (n === 1 ? guide.getAttribute('data-txt-un') : guide.getAttribute('data-txt-plusieurs'));
      resultat.textContent = (modele || '{n} · {q}').replace('{n}', String(n)).replace('{q}', q);
    }

    function filtrer() {
      var q = champ.value.trim(), liste = termes(q), n = 0;
      sections.forEach(function (s, i) {
        retirerMarques(s);
        var garde = !liste.length || liste.every(function (t) { return index[i].indexOf(t) !== -1; });
        s.hidden = !garde;
        var lien = lienDuSommaire(guide, s.id);
        if (lien) { lien.parentNode.hidden = !garde; }
        if (garde) { n += 1; if (liste.length) { marquer(s, liste); } }
      });
      if (aucun) {
        aucun.hidden = !(liste.length && n === 0);
        var terme = aucun.querySelector('[data-guide-aucun-terme]');
        if (terme) { terme.textContent = q; }
      }
      annoncer(n, liste.length ? q : '');
    }

    if (champ) {
      var minuterie = null;
      champ.addEventListener('input', function () { clearTimeout(minuterie); minuterie = setTimeout(filtrer, 150); });
      champ.addEventListener('keydown', function (e) { if (e.key === 'Escape' && champ.value) { e.preventDefault(); champ.value = ''; filtrer(); } });
      champ.closest('form') && champ.closest('form').addEventListener('submit', function (e) {
        e.preventDefault(); filtrer();
        var premiere = sections.filter(function (s) { return !s.hidden; })[0];
        if (premiere && champ.value.trim()) { allerA(premiere); }
      });
      var q = new URLSearchParams(location.search).get('q');
      if (q) { champ.value = q; filtrer(); }
    }

    guide.querySelectorAll('[data-guide-effacer]').forEach(function (b) {
      b.addEventListener('click', function () { champ.value = ''; filtrer(); champ.focus(); });
    });

    /* Sommaire déroulant (téléphone) */
    function plier(ouvrir) {
      if (!bouton || !sommaire) { return; }
      bouton.setAttribute('aria-expanded', String(ouvrir));
      sommaire.classList.toggle('est-deplie', ouvrir);
    }
    if (bouton) {
      bouton.addEventListener('click', function () {
        var ouvrir = bouton.getAttribute('aria-expanded') !== 'true';
        plier(ouvrir);
        if (ouvrir) { var premier = sommaire.querySelector('li:not([hidden]) a'); if (premier) { premier.focus(); } }
      });
      guide.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && bouton.getAttribute('aria-expanded') === 'true') { plier(false); bouton.focus(); }
      });
    }

    /* Liens d'ancre internes (sommaire, « Ce que vous pouvez faire », renvois entre sections) : focus sur le titre */
    guide.addEventListener('click', function (e) {
      var a = e.target.closest('a[href^="#"]');
      if (!a) { return; }
      var id = a.getAttribute('href').slice(1);
      var cible = id && document.getElementById(id);
      if (!cible) { return; }
      e.preventDefault();
      if (cible.classList.contains('guide-section') && cible.hidden) { champ.value = ''; filtrer(); }
      if (sommaire && sommaire.contains(a)) { plier(false); }
      if (cible.classList.contains('guide-section')) { allerA(cible); } else {
        cible.scrollIntoView({ behavior: reduit.matches ? 'auto' : 'smooth', block: 'start' });
        if (cible.tabIndex < 0 && !cible.hasAttribute('tabindex')) { cible.setAttribute('tabindex', '-1'); }
        cible.focus({ preventScroll: true });
      }
    });

    /* Section en cours de lecture, repérée dans le sommaire */
    if ('IntersectionObserver' in window && sommaire) {
      var observateur = new IntersectionObserver(function (entrees) {
        entrees.forEach(function (en) {
          if (!en.isIntersecting) { return; }
          sommaire.querySelectorAll('a[aria-current]').forEach(function (l) { l.removeAttribute('aria-current'); });
          var lien = lienDuSommaire(guide, en.target.id);
          if (lien) { lien.setAttribute('aria-current', 'true'); }
        });
      }, { rootMargin: '-25% 0px -65% 0px' });
      sections.forEach(function (s) { observateur.observe(s); });
    }

    guide.querySelectorAll('[data-guide-imprimer]').forEach(function (b) {
      b.addEventListener('click', function () { window.print(); });
    });

    /* Arrivée par une adresse avec ancre (#valider-un-membre) */
    if (location.hash.length > 1) {
      var depart = document.getElementById(decodeURIComponent(location.hash.slice(1)));
      if (depart && depart.classList.contains('guide-section') && !depart.hidden) {
        setTimeout(function () { allerA(depart); }, 0);
      }
    }
  }

  function tout() { document.querySelectorAll('[data-guide]').forEach(monter); }
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', tout); } else { tout(); }
  document.addEventListener('htmx:afterSettle', tout);
  window.FenamoGuide = { monter: monter, normaliser: normaliser };
})();
