/* FENAMO-RDC : plomberie HTMX + Alpine de l'application web (aucune autre dépendance).
   L'affichage (modale, bulles, compteurs, retrait de dossier, menu, thème) est dans design.js (FenamoDesign) ;
   ce fichier relie HTMX à cet affichage : HX-Trigger, squelette de modale, erreurs réseau, verrouillage des envois.
   Chargé après design.js et avant Alpine (tous en defer) pour que alpine:init soit entendu.
   Les textes traduits viennent de l'élément JSON #fenamo-textes (json_script, base.html). */
(function () {
  'use strict';

  var D = window.FenamoDesign;

  // Sélection commune de la liste des membres (F-27, F-24) : clés de sessionStorage, durée de validité, et un SEUL endroit qui
  // l'efface (aussi à la déconnexion)
  var CLE_SELECTION = 'fenamo.cartes', CLE_SELECTION_T = 'fenamo.cartes.t', DUREE_SELECTION = 30 * 60 * 1000;
  function purgerSelection() {
    try { sessionStorage.removeItem(CLE_SELECTION); sessionStorage.removeItem(CLE_SELECTION_T); } catch (e) { /* stockage refusé : rien à effacer */ }
  }
  var textes = null;
  var T = function () {
    if (textes === null) {
      var noeud = document.getElementById('fenamo-textes');
      textes = noeud ? JSON.parse(noeud.textContent) : {};
    }
    return textes;
  };

  /* ------------------------------------------------------------------ Alpine */
  document.addEventListener('alpine:init', function () {
    var reduit = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    // Bandeau « Connexion perdue, réessayez »
    Alpine.store('reseau', {
      visible: false,
      texte: '',
      requete: null,
      montrer: function (texte, requete) { this.texte = texte; this.requete = requete; this.visible = true; },
      cacher: function () { this.visible = false; this.requete = null; },
      reessayer: function () {
        var r = this.requete;
        this.cacher();
        if (r && r.elt && document.body.contains(r.elt)) { htmx.trigger(r.elt, r.evenement); }
      }
    });

    // Modale « Nommer un membre » : deux étapes, rôle, fin de mandat proposée selon la durée de la charte (modifiable)
    // Les valeurs viennent d'attributs data-* (jamais d'une expression construite par le gabarit) : aucune injection possible.
    Alpine.data('choixRole', function (d) { return { role: d.role || '' }; });
    Alpine.data('choixExterne', function (d) { return { type: d.type || 'VI', portee: d.portee || 'national' }; });
    Alpine.data('motifCompteur', function (d) { return { motif: d.motif || '' }; });
    Alpine.data('nommer', function (d) {
      var durees = {};
      try { durees = JSON.parse(d.durees || '{}'); } catch (e) { durees = {}; }
      var init = { etape: parseInt(d.etape, 10) === 2 ? 2 : 1, role: d.role || '', durees: durees, debut: d.debut || '', fin: d.fin || '', nom: d.nom || '' };
      return {
        etape: init.etape, role: init.role, durees: init.durees, debut: init.debut, fin: init.fin, nom: init.nom,
        membre: '', manque: false,
        init: function () { this.membre = this.$refs.membre ? this.$refs.membre.value : ''; if (this.etape === 2 && !this.fin) { this.majFin(); } },
        choisir: function (e) {
          var radio = e.target;
          if (!radio || radio.name !== 'membre') { return; }
          this.membre = radio.value;
          var nom = radio.closest('label').querySelector('.choix-membre-nom');
          this.nom = nom ? nom.textContent.trim() : '';
          this.manque = false;
        },
        suivant: function () {
          if (!this.membre) { this.manque = true; return; }
          this.etape = 2; this.majFin();
        },
        majFin: function () {
          var annees = this.durees[this.role];
          var m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec((this.debut || '').trim());
          if (!annees || !m) { this.fin = ''; return; }
          this.fin = m[1] + '/' + m[2] + '/' + (parseInt(m[3], 10) + annees);
        }
      };
    });

    // Sélection commune de la liste des membres (F-27 cartes, F-24 déplacement en lot ; guide § 8.8, maquette cartes-selection.html).
    // sessionStorage ne garde que la clé, l'identifiant de carte et le drapeau « sans carte » de chaque membre (jamais de nom) ;
    // le nom et l'association des puces sont relus du DOM (data-nom, data-asso des cases) ; hors de la page courante, l'identifiant
    // tient lieu de nom. Les cases (input[name=m][form=form-selection]) sont réappliquées après chaque rechargement HTMX de la liste.
    // Boutons inactifs : aria-disabled (focalisables), un appui affiche la raison dans une bulle ; le serveur refuse aussi (400).
    Alpine.data('selectionMembres', function () {
      var CARTES = 9, SEL = 'input[name="m"][form="form-selection"]';
      var lire = function (max) {
        try {
          // Sélection périmée (plus de 30 minutes sans activité) ou page d'erreur d'aperçu : on repart de zéro
          var t = parseInt(sessionStorage.getItem(CLE_SELECTION_T) || '0', 10);
          if (document.querySelector('[data-cartes-purger]') || (t && Date.now() - t > DUREE_SELECTION)) { purgerSelection(); return []; }
          var l = JSON.parse(sessionStorage.getItem(CLE_SELECTION) || '[]');
          if (!Array.isArray(l)) { return []; }
          return l.filter(function (x) {
            return x && /^\d+$/.test(String(x.pk)) && typeof x.ident === 'string' && /^[A-Za-z0-9\/-]{0,30}$/.test(x.ident) && !/^MBR/i.test(x.ident); // F-20 : une sélection mémorisée avec d'anciens MBR est purgée
          }).slice(0, max).map(function (x) { return { pk: String(x.pk), ident: x.ident, sc: !!x.sc, nom: x.ident || ('#' + x.pk), asso: '' }; });
        } catch (e) { return []; }
      };
      var remplir = function (modele, n, nom) { return (modele || '').replace('{n}', n).replace('{nom}', nom || ''); };
      return {
        choisis: [], t: {}, sprite: '', plafond: CARTES, cartes: false, deplacer: false, urlApercu: '', urlChoisir: '', urlDeplacer: '',
        get n() { return this.choisis.length; },
        get sansCarte() { return this.choisis.filter(function (x) { return x.sc; }).length; },
        get pleine() { return this.n >= this.plafond; },
        get deborde() { return this.n > CARTES; },
        get pleins() { return Math.min(this.n, CARTES); },
        get titre() { return remplir(this.n > 1 ? this.t.plus : this.t.un, this.n); },
        // Raison commune des boutons « cartes » inactifs (vide si l'impression est possible)
        get raisonCartes() {
          if (!this.n) { return ''; }
          if (this.sansCarte) { return remplir(this.sansCarte > 1 ? this.t.sansCartePlus : this.t.sansCarteUn, this.sansCarte); }
          if (this.deborde) { return remplir(this.t.deborde, this.n - CARTES); }
          return '';
        },
        get raisonRepete() { return this.raisonCartes || (this.n !== 1 ? this.t.repeteUn : ''); },
        get raisonDeplacer() { return this.n > this.plafond ? remplir(this.t.plafond, this.plafond) : ''; },
        get limite() { return (this.deplacer && this.pleine) || (this.cartes && !!this.raisonCartes); },
        get aide() {
          var n = this.n;
          if (this.deplacer && this.pleine) { return remplir(this.cartes ? this.t.plafondCartes : this.t.plafond, this.plafond); }
          if (!this.cartes) { return remplir(this.t.deplacerSeul, this.plafond); }
          if (this.raisonCartes) { return this.raisonCartes; }
          if (n === 1) { return this.t.un1; }
          if (n === CARTES) { return this.t.complet; }
          return remplir(CARTES - n > 1 ? this.t.librePlus : this.t.libreUn, CARTES - n);
        },
        init: function () {
          var d = this.$root.dataset, moi = this;
          this.sprite = d.sprite || '';
          this.cartes = d.cartes === '1'; this.deplacer = d.deplacer === '1';
          this.plafond = this.deplacer ? Math.max(parseInt(d.plafond || '100', 10) || 100, 1) : CARTES;
          this.urlApercu = this.$root.getAttribute('action'); this.urlChoisir = d.urlChoisir || ''; this.urlDeplacer = d.urlDeplacer || '';
          this.t = {
            un: d.tUn, plus: d.tPlus, un1: d.tUn1, libreUn: d.tLibreUn, librePlus: d.tLibrePlus, complet: d.tComplet,
            sansCarteUn: d.tSansCarteUn, sansCartePlus: d.tSansCartePlus, deborde: d.tDeborde, repeteUn: d.tRepeteUn,
            plafond: d.tPlafond, plafondCartes: d.tPlafondCartes, deplacerSeul: d.tDeplacerSeul, retirer: d.tRetirer, vide: d.tVide
          };
          this.choisis = lire(this.plafond);
          document.addEventListener('change', function (e) {
            if (e.target.matches && e.target.matches(SEL)) { moi.basculer(e.target); }
          });
          document.addEventListener('htmx:afterSettle', function () { moi.appliquer(); });
          // Déplacement réussi (204) : la liste se rafraîchit (membresMaj) et la sélection est vidée
          document.addEventListener('htmx:afterRequest', function (e) {
            var cfg = e.detail.requestConfig || {}, xhr = e.detail.xhr;
            if (moi.urlDeplacer && cfg.verb === 'post' && xhr && xhr.status === 204 && (cfg.path || '').indexOf(moi.urlDeplacer) === 0) { moi.vider(false); }
          });
          // Case désactivée parce que le plafond est atteint : un appui explique pourquoi
          document.addEventListener('click', function (e) {
            var l = e.target.closest && e.target.closest('.choix-membre-case');
            var c = l && l.querySelector('input');
            if (c && c.disabled && moi.pleine && D) { D.bulle({ message: moi.aide, niveau: 'alerte' }); }
          });
          this.appliquer();
        },
        lireCase: function (c) {
          return { pk: c.getAttribute('data-pk') || '', ident: c.value || '', sc: c.hasAttribute('data-sans-carte'), nom: c.getAttribute('data-nom') || c.value, asso: c.getAttribute('data-asso') || '' };
        },
        basculer: function (c) {
          var x = this.lireCase(c);
          var reste = this.choisis.filter(function (y) { return y.pk !== x.pk; });
          if (c.checked && reste.length < this.plafond) { reste.push(x); }
          this.choisis = reste;
          this.appliquer();
        },
        appliquer: function () {
          var moi = this, pks = this.choisis.map(function (x) { return x.pk; }), pleine = this.pleine;
          document.querySelectorAll(SEL).forEach(function (c) {
            var k = pks.indexOf(c.getAttribute('data-pk'));
            if (k !== -1) { var x = moi.lireCase(c); moi.choisis[k].nom = x.nom; moi.choisis[k].asso = x.asso; moi.choisis[k].sc = x.sc; moi.choisis[k].ident = x.ident; }
            c.checked = k !== -1;
            c.disabled = !c.checked && pleine;
            var l = c.closest('label');
            if (l && !c.hasAttribute('data-sans-carte')) { l.title = c.disabled ? moi.aide : ''; }
          });
          var stocke = this.choisis.map(function (x) { return { pk: x.pk, ident: x.ident, sc: x.sc }; });
          try {
            if (stocke.length) { sessionStorage.setItem(CLE_SELECTION, JSON.stringify(stocke)); sessionStorage.setItem(CLE_SELECTION_T, String(Date.now())); }
            else { purgerSelection(); }
          } catch (e) { /* stockage refusé : la sélection vit le temps de la page */ }
        },
        retirer: function (pk) { this.choisis = this.choisis.filter(function (x) { return x.pk !== pk; }); this.appliquer(); },
        // Vide la sélection (cases, sessionStorage, horodatage) ; « Vider la sélection » annonce et rend le focus à la première case
        vider: function (focus) {
          this.choisis = [];
          this.appliquer();
          purgerSelection();
          var a = document.getElementById('selection-annonce'), texte = this.t.vide || '';
          if (a) { a.textContent = ''; setTimeout(function () { a.textContent = texte; }, 50); }
          if (focus === false) { return; }
          var cible = document.querySelector(SEL + ':not([disabled])') || document.getElementById('liste-zone');
          if (cible) { if (!cible.matches('input')) { cible.setAttribute('tabindex', '-1'); } cible.focus(); }
        },
        refuser: function (raison) { if (D && raison) { D.bulle({ message: raison, niveau: 'alerte' }); } },
        // Envoi du formulaire (Entrée ou bouton d'impression) : l'adresse de l'aperçu est construite ici ; sans JavaScript, le GET
        // natif du formulaire envoie les mêmes paramètres (m=<identifiant>…, mode)
        envoyer: function (e) {
          var b = e.submitter || document.activeElement, mode = b && b.value === 'repete' ? 'repete' : 'plusieurs';
          this.imprimer(mode);
        },
        imprimer: function (mode) {
          var raison = mode === 'repete' ? this.raisonRepete : this.raisonCartes;
          if (!this.n || raison) { this.refuser(raison || this.aide); return; }
          var q = this.choisis.map(function (x) { return 'm=' + encodeURIComponent(x.ident); }).join('&');
          window.location.href = this.urlApercu + '?mode=' + mode + '&' + q;
        },
        changerAssociation: function (e) {
          if (!this.n || this.raisonDeplacer) { this.refuser(this.raisonDeplacer || this.aide); return; }
          var q = this.choisis.map(function (x) { return 'm=' + encodeURIComponent(x.pk); }).join('&');
          if (window.htmx) { htmx.ajax('GET', this.urlChoisir + '?' + q, { target: '#modale-contenu', swap: 'innerHTML', source: e && e.currentTarget }); }
        }
      };
    });

    // Onglets accessibles (rôle tablist) ; l'onglet actif peut venir de l'ancre de l'adresse
    Alpine.data('onglets', function (defaut) {
      return {
        actif: (location.hash && location.hash.length > 1 && document.getElementById('panneau-' + location.hash.slice(1))) ? location.hash.slice(1) : defaut,
        choisir: function (nom) { this.actif = nom; },
        cle: function (e) {
          var liste = Array.prototype.slice.call(this.$root.querySelectorAll('[role=tab]'));
          var i = liste.indexOf(document.activeElement);
          if (i < 0) { return; }
          var suivant = -1;
          if (e.key === 'ArrowRight') { suivant = i + 1; }
          else if (e.key === 'ArrowLeft') { suivant = i - 1; }
          else if (e.key === 'Home') { suivant = 0; }
          else if (e.key === 'End') { suivant = liste.length - 1; }
          if (suivant < 0 || suivant >= liste.length) { return; }
          e.preventDefault();
          liste[suivant].focus();
          this.actif = liste[suivant].dataset.onglet;
        }
      };
    });
  });

  // Page d'erreur de l'aperçu des cartes : la sélection mémorisée est effacée dès l'affichage (le composant de la liste n'y est pas chargé)
  document.addEventListener('DOMContentLoaded', function () {
    if (!document.querySelector('[data-cartes-purger]')) { return; }
    purgerSelection();
  });

  /* Photo de carte qui ne charge pas (fichier absent) : repli sur le cadre vide « Photo », comme pour un membre sans photo.
     Sans attribut inline (compatible CSP) : « error » ne remonte pas, on l'écoute en phase de capture. */
  function photoCarteCassee(img) {
    var cadre = img.closest && img.closest('.carte-imp-photo');
    if (!cadre || cadre.classList.contains('carte-imp-photo--vide')) { return; }
    cadre.classList.add('carte-imp-photo--vide');
    cadre.textContent = cadre.getAttribute('data-repli') || 'Photo';
  }
  document.addEventListener('error', function (e) {
    if (e.target && e.target.tagName === 'IMG') { photoCarteCassee(e.target); }
  }, true);
  document.addEventListener('DOMContentLoaded', function () {  // erreur survenue avant l'écouteur
    document.querySelectorAll('.carte-imp-photo img').forEach(function (img) {
      if (img.complete && img.naturalWidth === 0) { photoCarteCassee(img); }
    });
  });

  /* ------------------------------------------------------------------ Aperçu des cartes (F-27) : impression, verso, sélection vidée après impression */
  document.addEventListener('click', function (e) {
    if (e.target.closest('[data-imprimer]')) { window.print(); }
  });
  document.addEventListener('change', function (e) {
    var c = e.target.closest ? e.target.closest('[data-verso-bascule]') : null;
    var bloc = document.querySelector('[data-verso-bloc]');
    if (c && bloc) { bloc.hidden = !c.checked; }
  });
  window.addEventListener('afterprint', function () {
    if (!document.querySelector('[data-verso-bloc]')) { return; }
    purgerSelection();
  });

  /* ------------------------------------------------------------------ Modale « Changer d'association membre » (F-24 en lot)
   [data-deplacer] porte les textes (data-t-*) ; le résumé, le libellé du bouton et le gris des membres déjà dans la destination
   suivent le choix ; « Voir les n membres » déplie la liste ; envoi sans destination bloqué avec le message du champ. */
  function majDeplacer(form) {
    var d = form && form.querySelector('[data-deplacer]');
    if (!d) { return; }
    var t = d.dataset, radio = form.querySelector('input[name="association"]:checked');
    var lignes = form.querySelectorAll('.deplacer-membres li'), total = lignes.length, deja = 0;
    lignes.forEach(function (li) {
      var est = !!radio && li.getAttribute('data-asso') === radio.value;
      li.classList.toggle('est-deja', est);
      if (est) { deja += 1; }
    });
    var passent = total - deja, resume = form.querySelector('[data-deplacer-resume]'), bouton = form.querySelector('[data-deplacer-valider]');
    var r = function (m, n, nom) { return (m || '').replace('{n}', n).replace('{nom}', nom || ''); };
    if (resume) {
      if (!radio) { resume.textContent = t.tAttente || ''; }
      else {
        var nom = (radio.closest('label') || {}).getAttribute ? radio.closest('label').getAttribute('data-nom-asso') : '';
        if (!passent) { resume.textContent = t.tAucun || ''; }
        else {
          resume.textContent = r(passent > 1 ? t.tPassePlus : t.tPasseUn, passent, nom) + (deja ? ' ' + r(deja > 1 ? t.tDejaPlus : t.tDejaUn, deja) : '');
        }
      }
    }
    if (bouton) {
      var n = radio ? passent : total;
      bouton.textContent = n === 0 ? (t.tBoutonZero || '') : r(n > 1 ? t.tBoutonPlus : t.tBoutonUn, n);
    }
  }
  document.addEventListener('change', function (e) {
    if (e.target.name === 'association' && e.target.closest && e.target.closest('form') && e.target.closest('form').querySelector('[data-deplacer]')) {
      var f = e.target.closest('form'), err = f.querySelector('[data-deplacer-erreur]');
      if (err) { err.hidden = true; }
      majDeplacer(f);
    }
  });
  document.addEventListener('htmx:afterSettle', function (e) {
    var f = e.detail.target && e.detail.target.closest ? e.detail.target.closest('form') : null;
    if (f && f.querySelector('[data-deplacer]')) { majDeplacer(f); }
    var g = e.detail.target && e.detail.target.querySelector ? e.detail.target.querySelector('[data-deplacer]') : null;
    if (g) { majDeplacer(g.closest('form')); }
  });
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-deplacer-plus]');
    if (!b) { return; }
    var liste = document.getElementById(b.getAttribute('aria-controls'));
    if (!liste) { return; }
    var ouvert = liste.classList.toggle('est-deplie');
    b.setAttribute('aria-expanded', ouvert ? 'true' : 'false');
    b.hidden = ouvert;
  });
  // Sans destination : le message du champ, aucun envoi (le serveur refuse aussi : 404)
  document.addEventListener('submit', function (e) {
    var f = e.target;
    if (!f.querySelector || !f.querySelector('[data-deplacer]')) { return; }
    if (f.querySelector('input[name="association"]:checked')) { return; }
    e.preventDefault(); e.stopImmediatePropagation();
    var err = f.querySelector('[data-deplacer-erreur]');
    if (err) { err.hidden = false; }
    var premier = f.querySelector('input[name="association"]') || f.querySelector('#dep-q');
    if (premier) { premier.focus(); }
  }, true);

  /* ------------------------------------------------------------------ Bulles : messages Django du rendu complet */
  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('#messages-django [data-niveau]').forEach(function (el) {
      D.bulle({ message: el.textContent.trim(), niveau: el.dataset.niveau });
    });
  });

  /* ------------------------------------------------------------------ Modale commune */
  var modale = null;
  var contenu = null;
  function lierModale() {
    if (!modale) { modale = document.getElementById('modale'); contenu = document.getElementById('modale-contenu'); }
    return !!modale;
  }
  function focaliser() {
    if (!lierModale()) { return; }
    var champ = contenu.querySelector('[autofocus], .feuille-corps input:not([type=hidden]):not([disabled]), .feuille-corps select, .feuille-corps textarea');
    var cible = champ || contenu.querySelector('.feuille-corps button, .feuille-corps a[href], .feuille-pied [type=submit]');
    if (cible) { cible.focus({ preventScroll: true }); }
  }
  function viderApresFermeture() {
    // La feuille fermée est retirée du DOM (identifiants de champs uniques à la prochaine ouverture)
    setTimeout(function () {
      if (lierModale() && modale.hidden) { contenu.replaceChildren(); }
    }, 450);
  }
  function fermerSiSquelette() {
    if (lierModale() && !modale.hidden && contenu.querySelector('[role=status]') && !contenu.querySelector('form')) {
      D.fermerModale('#modale');
      viderApresFermeture();
    }
  }
  document.addEventListener('modaleFermer', function () { D.fermerModale('#modale'); viderApresFermeture(); });
  document.addEventListener('click', function (e) {
    if (e.target.closest('[data-ferme-modale], .modale-voile')) { viderApresFermeture(); }
    if (e.target.closest('[data-retour]')) { history.back(); return; }
    var local = e.target.closest('[data-modale-locale]');
    if (local) { ouvrirLocale(local.getAttribute('data-modale-locale')); }
  });
  // Modale alimentée par un <template> de la page (confirmation, formulaire existant sans fragment serveur)
  function ouvrirLocale(selecteur) {
    if (!lierModale()) { return; }
    var tpl = document.querySelector(selecteur);
    if (!tpl) { return; }
    contenu.replaceChildren(tpl.content.cloneNode(true));
    if (window.htmx) { htmx.process(contenu); }
    document.dispatchEvent(new CustomEvent('modaleLocale', { detail: selecteur }));
    D.ouvrirModale('#modale');
    focaliser();
  }
  // Un <template data-ouvrir> s'ouvre dès le chargement : formulaire réaffiché avec ses erreurs (fiche en statut 400)
  document.addEventListener('DOMContentLoaded', function () {
    var d = document.querySelector('template[data-ouvrir][id]');
    if (d) { ouvrirLocale('#' + d.id); }
  });
  // Motif obligatoire : un envoi sans motif est bloqué avec un message lisible (le serveur le vérifie aussi)
  document.addEventListener('submit', function (e) {
    var champ = e.target.querySelector && e.target.querySelector('[data-motif-requis] textarea');
    if (!champ) { return; }
    var erreur = champ.closest('[data-motif-requis]').querySelector('.champ-erreur');
    if (!champ.value.trim()) {
      e.preventDefault();
      if (erreur) { erreur.hidden = false; }
      champ.setAttribute('aria-invalid', 'true');
      champ.focus();
    }
  }, true);
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') { viderApresFermeture(); } });

  // Une requête GET qui cible la modale l'ouvre tout de suite avec un squelette (retour visuel immédiat en 3G)
  document.addEventListener('htmx:beforeRequest', function (e) {
    var cible = e.detail.target;
    var verbe = e.detail.requestConfig && e.detail.requestConfig.verb;
    if (cible && cible.id === 'modale-contenu' && verbe === 'get' && lierModale()) {
      var modele = document.getElementById('modale-squelette');
      if (modele) { contenu.replaceChildren(modele.content.cloneNode(true)); }
      D.ouvrirModale('#modale');
    }
  });
  document.addEventListener('htmx:afterSwap', function (e) {
    var cible = e.detail.target;
    if (cible && cible.id === 'modale-contenu' && cible.children.length) {
      D.ouvrirModale('#modale');
      focaliser();
    }
  });

  // Formulaires ordinaires (sans HTMX) : boutons d'envoi désactivés dès l'envoi, contre le double clic
  document.addEventListener('submit', function (e) {
    var f = e.target;
    if (e.defaultPrevented || f.hasAttribute('hx-post') || f.hasAttribute('hx-get')) { return; }
    var boutons = f.querySelectorAll('button[type=submit], button:not([type])');
    setTimeout(function () { boutons.forEach(function (b) { b.disabled = true; b.setAttribute('aria-busy', 'true'); }); }, 0);
  });
  window.addEventListener('pageshow', function (e) {
    if (e.persisted) { document.querySelectorAll('button[aria-busy=true]').forEach(function (b) { b.disabled = false; b.removeAttribute('aria-busy'); }); }
  });

  /* ------------------------------------------------------------------ Rendez-vous du jour (F-20d) : menu « Autres actions » et envoi automatique
   [data-menu-actions] ouvre la liste qui le suit (.menu-actions-liste) ; un clic ailleurs, Échap ou le choix d'une action la ferme.
   [data-auto-envoi] : le formulaire part dès que le champ change (choix d'un autre jour). [data-imprimer] : voir plus haut (window.print). */
  function fermerMenusActions(sauf) {
    document.querySelectorAll('.menu-actions-liste:not([hidden])').forEach(function (l) {
      if (l === sauf) { return; }
      l.hidden = true;
      var b = l.previousElementSibling;
      if (b) { b.setAttribute('aria-expanded', 'false'); }
    });
  }
  document.addEventListener('click', function (e) {
    var b = e.target.closest ? e.target.closest('[data-menu-actions]') : null;
    if (b) {
      var liste = b.nextElementSibling;
      fermerMenusActions(liste);
      if (liste) { liste.hidden = !liste.hidden; b.setAttribute('aria-expanded', String(!liste.hidden)); }
      if (liste && !liste.hidden) { var premier = liste.querySelector('button, a'); if (premier) { premier.focus(); } }
      return;
    }
    fermerMenusActions(null);
  });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') { return; }
    var ouvert = document.querySelector('.menu-actions-liste:not([hidden])');
    if (!ouvert) { return; }
    var bouton = ouvert.previousElementSibling;
    fermerMenusActions(null);
    if (bouton) { bouton.focus(); }
  });
  document.addEventListener('change', function (e) {
    var c = e.target.closest ? e.target.closest('[data-auto-envoi]') : null;
    if (c && c.form && c.value) { c.form.requestSubmit(); }
  });

  /* ------------------------------------------------------------------ Filtres repliables : [data-deplier="#zone"] */
  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-deplier]');
    if (!b) { return; }
    var zone = document.querySelector(b.getAttribute('data-deplier'));
    if (!zone) { return; }
    var ouvert = zone.classList.toggle('est-deplie');
    b.setAttribute('aria-expanded', String(ouvert));
  });

  /* ------------------------------------------------------------------ Compteur de caractères commun : textarea[data-compte-caracteres="#cible"] */
  // La cible contient [data-compte-valeur] (« 12 / 500 ») et [data-compte-annonce] (annonce vocale aux seuils : 90 % puis la limite).
  function majCompteCaracteres(champ) {
    var cible = document.querySelector(champ.getAttribute('data-compte-caracteres'));
    if (!cible) { return; }
    var max = champ.maxLength > 0 ? champ.maxLength : 500, n = champ.value.length;
    var valeur = cible.querySelector('[data-compte-valeur]'), annonce = cible.querySelector('[data-compte-annonce]');
    if (valeur) { valeur.textContent = n + ' / ' + max; }
    if (annonce) {
      var palier = n >= max ? 2 : (n >= Math.floor(max * 0.9) ? 1 : 0);
      if (String(palier) !== annonce.getAttribute('data-palier')) {
        annonce.setAttribute('data-palier', String(palier));
        annonce.textContent = palier === 2 ? (T().limiteAtteinte || 'Limite atteinte') : (palier === 1 ? (max - n) + ' ' + (T().caracteresRestants || 'caractères restants') : '');
      }
    }
  }
  document.addEventListener('input', function (e) { if (e.target.matches && e.target.matches('[data-compte-caracteres]')) { majCompteCaracteres(e.target); } });
  document.addEventListener('htmx:afterSwap', function (e) {
    if (e.detail.target) { e.detail.target.querySelectorAll('[data-compte-caracteres]').forEach(majCompteCaracteres); }
  });
  document.addEventListener('modaleLocale', function () { document.querySelectorAll('#modale-contenu [data-compte-caracteres]').forEach(majCompteCaracteres); });

  /* ------------------------------------------------------------------ Suppression d'un membre : modale de confirmation avec action et motif */
  // Compteur du motif (500 caractères au plus)
  document.addEventListener('input', function (e) {
    var zone = e.target.closest && e.target.closest('[data-motif-requis]');
    var compteur = zone && zone.querySelector('[data-compteur-motif]');
    if (compteur) { compteur.textContent = e.target.value.length + ' / ' + (e.target.maxLength > 0 ? e.target.maxLength : 500); }
  });
  // Un formulaire de modale qui porte un champ « action » part par fetch : une réponse 409 (état du membre changé entre-temps)
  // devient une bulle claire ; sinon la page est rechargée et affiche le message flash du serveur.
  document.addEventListener('submit', function (e) {
    var f = e.target;
    if (e.defaultPrevented || !f.closest || !f.closest('.modale') || !f.querySelector('input[name=action]')) { return; }
    e.preventDefault();
    var libere = function () { f.querySelectorAll('button[aria-busy=true]').forEach(function (b) { b.disabled = false; b.removeAttribute('aria-busy'); }); };
    fetch(f.getAttribute('action'), { method: 'POST', body: new FormData(f), credentials: 'same-origin', redirect: 'manual', headers: { 'X-Requested-With': 'fetch' } })
      .then(function (r) {
        if (r.status === 409) {
          libere(); D.fermerModale('#modale'); viderApresFermeture();
          // un seul texte : celui du serveur (réponse 409), à défaut le message d'erreur générique
          r.text().then(function (texte) { D.bulle({ message: (texte || '').trim().slice(0, 200) || T().erreurServeur, niveau: 'danger' }); });
        } else if (r.type === 'opaqueredirect' || r.ok) {
          window.location.reload();
        } else {
          libere(); D.bulle({ message: r.status >= 500 ? T().erreurServeur : T().refuse, niveau: 'danger' });
        }
      })
      .catch(function () { libere(); D.bulle({ message: T().connexionPerdue, niveau: 'danger' }); });
  });

  /* ------------------------------------------------------------------ Liste filtrée : formulaire unique [data-filtres-form] */
  // Le formulaire porte la recherche, les puces (radios) et les filtres avancés (champs cachés) : la modale « Filtres » copie ses
  // valeurs dans ces champs, puis déclenche l'événement « filtres » (un seul envoi HTMX avec toutes les valeurs).
  var CHAMPS_AVANCES = ['qualite', 'antenne', 'association'];
  function formFiltres() { return document.querySelector('[data-filtres-form]'); }
  function majCompteFiltres() {
    var f = formFiltres();
    var pastille = f && f.querySelector('[data-filtres-compte]');
    if (!pastille) { return; }
    var n = CHAMPS_AVANCES.filter(function (nom) { return f.elements[nom] && f.elements[nom].value; }).length;
    pastille.textContent = n ? String(n) : '';
    pastille.hidden = !n;
  }
  function declencherFiltres() { var f = formFiltres(); majCompteFiltres(); if (f && window.htmx) { htmx.trigger(f, 'filtres'); } }
  function effacerFiltres() {
    var f = formFiltres();
    if (!f) { return; }
    CHAMPS_AVANCES.forEach(function (nom) { if (f.elements[nom]) { f.elements[nom].value = ''; } });
    if (f.elements.q) { f.elements.q.value = ''; }
    var tous = f.querySelector('input[name=etat][value=""]');
    if (tous) { tous.checked = true; }
    declencherFiltres();
  }
  document.addEventListener('modaleLocale', function (e) {
    var f = formFiltres();
    if (e.detail !== '#modale-filtres' || !f || !lierModale()) { return; }
    contenu.querySelectorAll('[data-filtre-champ]').forEach(function (s) { s.value = f.elements[s.dataset.filtreChamp].value; });
  });
  document.addEventListener('click', function (e) {
    var f = formFiltres();
    if (e.target.closest('[data-filtres-appliquer]') && f) {
      contenu.querySelectorAll('[data-filtre-champ]').forEach(function (s) { f.elements[s.dataset.filtreChamp].value = s.value; });
      D.fermerModale('#modale'); viderApresFermeture(); declencherFiltres();
    } else if (e.target.closest('[data-filtres-effacer]') && f) {
      D.fermerModale('#modale'); viderApresFermeture(); CHAMPS_AVANCES.forEach(function (nom) { f.elements[nom].value = ''; }); declencherFiltres();
    } else if (e.target.closest('[data-effacer-filtres]')) {
      e.preventDefault(); effacerFiltres();
    }
  });
  document.addEventListener('DOMContentLoaded', majCompteFiltres);
  // Après un changement de page : le focus revient en tête de la zone remplacée (le lien activé a disparu)
  document.addEventListener('htmx:afterSwap', function (e) {
    var cible = e.detail.target;
    var declencheur = e.detail.requestConfig && e.detail.requestConfig.elt;
    if (cible && cible.id === 'liste-zone' && declencheur && declencheur.closest && declencheur.closest('.pages, [data-effacer-filtres]')) {
      cible.focus({ preventScroll: true });
      cible.scrollIntoView({ block: 'start' });
    }
  });

  // Déconnexion : l'historique HTMX gardé dans le stockage local ne doit pas survivre à la session
  document.addEventListener('submit', function (e) {
    var action = e.target && e.target.getAttribute && e.target.getAttribute('action');
    if (action && /\/deconnexion\/?$/.test(action)) {
      try { localStorage.removeItem('htmx-history-cache'); } catch (err) { /* stockage refusé : rien à effacer */ }
      purgerSelection();
    }
  });

  /* ------------------------------------------------------------------ File de validation : compteurs
   Le retrait animé d'un dossier traité (FenamoDesign.retirerDossier) sera branché avec la file de validation (F-23). */
  // HX-Trigger {"fileMaj": {"compte": 37}} : compteurs du menu, de la barre basse et des onglets
  document.addEventListener('fileMaj', function (e) {
    var n = e.detail && e.detail.compte;
    if (n === undefined) { return; }
    document.querySelectorAll('[data-compte-file]').forEach(function (el) { D.majCompteur(el, String(n)); });
  });

  /* ------------------------------------------------------------------ HTMX : chargement, erreurs */
  var enCours = 0;
  function barre(actif) {
    var b = document.getElementById('chargement');
    if (b) { b.classList.toggle('htmx-request', actif); }
  }
  document.addEventListener('htmx:beforeRequest', function () { enCours++; barre(true); });
  document.addEventListener('htmx:afterRequest', function () { enCours = Math.max(0, enCours - 1); if (!enCours) { barre(false); } });
  document.addEventListener('htmx:afterOnLoad', function () {
    if (window.Alpine && Alpine.store('reseau').visible) { Alpine.store('reseau').cacher(); }
  });

  // Erreurs réseau ou serveur : message clair, bouton « Réessayer », saisie conservée (le DOM n'est pas remplacé)
  function requete(e) {
    var cfg = e.detail.requestConfig || {};
    var evt = cfg.triggeringEvent && cfg.triggeringEvent.type;
    return { elt: e.detail.elt, evenement: evt || 'click' };
  }
  function perdue(e) { fermerSiSquelette(); Alpine.store('reseau').montrer(T().connexionPerdue, requete(e)); }
  document.addEventListener('htmx:sendError', perdue);
  document.addEventListener('htmx:timeout', perdue);
  document.addEventListener('htmx:responseError', function (e) {
    fermerSiSquelette();
    var statut = e.detail.xhr.status;
    var texte = statut >= 500 ? T().erreurServeur : (statut === 403 ? T().refuse : T().introuvable);
    Alpine.store('reseau').montrer(texte, requete(e));
  });

  /* ------------------------------------------------------------------ Menu : page courante après navigation boostée */
  function majMenu() {
    var chemin = location.pathname;
    document.querySelectorAll('.menu a[href], .bas a[href]').forEach(function (a) {
      var prefixe = a.dataset.prefixe;
      var actif = a.getAttribute('href') === chemin || (prefixe && chemin.indexOf(prefixe) === 0);
      if (actif) { a.setAttribute('aria-current', 'page'); } else { a.removeAttribute('aria-current'); }
    });
    D.menu(false);
  }
  document.addEventListener('htmx:pushedIntoHistory', majMenu);
  document.addEventListener('htmx:historyRestore', majMenu);
})();
