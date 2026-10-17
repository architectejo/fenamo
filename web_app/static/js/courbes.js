/* FENAMO-RDC : courbes « Membres par étape du circuit de validation » (modale « Graphique » du tableau de bord).
   À copier tel quel dans static/js/courbes.js (frontend-htmx). Guide : docs/design/systeme-de-design.md § 8.9.

   Moteur : Chart.js 3.9.1 local (static/vendor/chartjs/chart.min.js, bundle UMD : contrôleur « line », échelles
   « category » et « linear »). Pas d'adaptateur de dates : l'axe du temps est une échelle « category » dont ce
   fichier écrit les libellés en français. Chart.js (199 Ko, 68 Ko compressé) n'est chargé qu'à la première ouverture.

   Balisage attendu (components/_courbes.html) :
     <div class="courbes" id="courbes-zone" data-courbes data-chartjs="/static/vendor/chartjs/chart.min.js"
          data-serie-url="/tableau-de-bord/circuit/serie/">
       … .courbes-pas, .courbes-toile > canvas, .courbes-legende, .courbes-vide, .courbes-donnees …
     </div>
   et, dans la même .feuille, les puces radio .courbes-periode (name="periode", 30j | 90j | 12m | tout).
   Données : JSON de GET data-serie-url?periode=… (vue circuit-serie, coptapp.services.serie_circuit) :
     { "periode": "30j", "pas": "jour",                         jour | semaine | mois
       "dates": ["2026-09-18", …, "2026-10-17"],                ISO, du plus ancien au plus récent
       "series": { "saisi": [118, …], "valide_antenne": […], "valide_province": […], "actif": […], "renvoye": […] },
       "derniere_mise_a_jour": "2026-10-17T16:42:00+01:00" }
   Une valeur par date et par étape : effectif dans l'état à la fin du jour (aujourd'hui : maintenant).
   Variante sans requête : un <script type="application/json"> (json_script) dans la zone, même forme, ou forme prête
   { labels, titres, series: [ { etat, libelle, valeurs } ] }. Voir normaliser().
   Les pas d'avant le premier relevé (tout à zéro) sont retirés ; moins de deux pas : « Pas encore assez d'historique ».

   API : FenamoCourbes.monter(racine) (idempotent) ; montage automatique après htmx:afterSettle.
   Thème : l'événement « themechange » (design.js) relit les jetons et redessine sans animation. */
(function () {
  'use strict';

  /* Une étape = une couleur (celle des barres et des badges) + un second signe : trait et marqueur. */
  var STYLES = {
    saisi:           { couleur: '--etat-saisi-fg', tirets: [2, 4],        point: 'circle',   epaisseur: 2 },
    valide_antenne:  { couleur: '--ciel',          tirets: [9, 5],        point: 'triangle', epaisseur: 2 },
    valide_province: { couleur: '--ciel',          tirets: [],            point: 'rect',     epaisseur: 2 },
    actif:           { couleur: '--vert',          tirets: [],            point: 'rectRot',  epaisseur: 3 },
    renvoye:         { couleur: '--rouge',         tirets: [12, 4, 2, 4], point: 'crossRot', epaisseur: 2 }
  };
  /* Échantillon de la légende (SVG 28 × 12) : même trait, même marqueur que la courbe */
  var MARQUEURS = {
    circle: '<circle cx="14" cy="6" r="3.5"/>',
    triangle: '<path d="M14 1.5 18.5 10h-9z"/>',
    rect: '<rect x="10.5" y="2.5" width="7" height="7"/>',
    rectRot: '<path d="M14 1 19 6 14 11 9 6z"/>',
    crossRot: '<path d="m10.5 2.5 7 7m0-7-7 7" fill="none" stroke="currentColor" stroke-width="2"/>'
  };
  var reduit = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var nombre = new Intl.NumberFormat('fr-FR');
  var chargement = null;

  function jeton(nom) { return getComputedStyle(document.documentElement).getPropertyValue(nom).trim(); }
  function fmt(n) { return nombre.format(n).replace(/ /g, ' '); }
  function echapper(t) { return String(t).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }

  function chargerChart(url) {
    if (window.Chart) { return Promise.resolve(window.Chart); }
    if (!chargement) {
      chargement = new Promise(function (ok, ko) {
        var s = document.createElement('script');
        s.src = url; s.async = true;
        s.onload = function () { ok(window.Chart); };
        s.onerror = function () { chargement = null; ko(new Error('Chart.js introuvable : ' + url)); };
        document.head.appendChild(s);
      });
    }
    return chargement;
  }

  /* Un marqueur tous les k points (et toujours sur le dernier) : le signe reste visible sans encombrer 30 points */
  function rayon(n) {
    var k = Math.max(1, Math.ceil(n / 7));
    return function (ctx) { var i = ctx.dataIndex; return (i % k === 0 || i === n - 1) ? 3.5 : 0; };
  }

  /* Règle verticale sous le pas survolé : on lit les cinq valeurs sur la même verticale */
  var regle = {
    id: 'regle',
    beforeDatasetsDraw: function (c) {
      var actifs = c.tooltip && c.tooltip.getActiveElements();
      if (!actifs || !actifs.length) { return; }
      var x = actifs[0].element.x, zone = c.chartArea, ctx = c.ctx;
      ctx.save(); ctx.strokeStyle = jeton('--trait-fort'); ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(x, zone.top); ctx.lineTo(x, zone.bottom); ctx.stroke(); ctx.restore();
    }
  };

  function couleurs(chart) {
    var o = chart.options, texte = jeton('--texte'), doux = jeton('--texte-doux'), trait = jeton('--trait');
    chart.data.datasets.forEach(function (d) {
      var c = jeton(STYLES[d.etat].couleur);
      d.borderColor = c; d.backgroundColor = c; d.pointBackgroundColor = c; d.pointBorderColor = c;
    });
    o.scales.x.ticks.color = doux; o.scales.y.ticks.color = doux;
    o.scales.x.grid.color = 'transparent'; o.scales.x.grid.borderColor = jeton('--trait-fort');
    o.scales.y.grid.color = trait; o.scales.y.grid.borderColor = 'transparent';
    var t = o.plugins.tooltip;
    t.backgroundColor = jeton('--surface'); t.borderColor = jeton('--trait-fort');
    t.titleColor = texte; t.bodyColor = texte;
  }

  function creer(Chart, toile, d) {
    var n = d.labels.length, titres = d.titres || d.labels;
    var police = jeton('--police-texte'), chiffres = jeton('--police-chiffres');
    var chart = new Chart(toile, {
      type: 'line',
      data: {
        labels: d.labels,
        datasets: d.series.map(function (s) {
          var st = STYLES[s.etat];
          return {
            etat: s.etat, label: s.libelle, data: s.valeurs, hidden: !!s.masquee,
            borderWidth: st.epaisseur, borderDash: st.tirets, borderCapStyle: 'butt', tension: 0, spanGaps: true,
            pointStyle: st.point, pointRadius: rayon(n), pointHoverRadius: 5, pointBorderWidth: st.point === 'crossRot' ? 2 : 1,
            pointHitRadius: 12
          };
        })
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        animation: reduit ? false : { duration: 320, easing: 'easeOutCubic' },
        interaction: { mode: 'index', intersect: false },
        layout: { padding: { top: 4, right: 6 } },
        onResize: function (c, taille) { c.options.scales.x.ticks.maxTicksLimit = taille.width < 480 ? 4 : 8; },
        scales: {
          x: { type: 'category', ticks: { autoSkip: true, maxRotation: 0, maxTicksLimit: toile.clientWidth < 480 ? 4 : 8, font: { family: police, size: 12 } }, grid: { drawTicks: false }, offset: false },
          y: { type: 'linear', beginAtZero: true, grace: '5%', ticks: { precision: 0, maxTicksLimit: 5, padding: 6, font: { family: chiffres, size: 14, weight: '600' }, callback: function (v) { return fmt(v); } }, grid: { drawTicks: false } }
        },
        plugins: {
          legend: { display: false },   /* légende HTML sous le graphique : boutons, clavier, valeurs */
          title: { display: false },
          tooltip: {
            borderWidth: 1, padding: 10, boxPadding: 6, cornerRadius: 8, caretSize: 6, usePointStyle: true,
            titleFont: { family: police, size: 14, weight: '700' }, bodyFont: { family: police, size: 14 },
            callbacks: {
              title: function (items) { return items.length ? titres[items[0].dataIndex] : ''; },
              label: function (it) { return it.dataset.label + ' : ' + fmt(it.parsed.y); }
            }
          }
        }
      },
      plugins: [regle]
    });
    couleurs(chart); chart.update('none');
    return chart;
  }

  function legende(zone, chart, d) {
    var ul = zone.querySelector('.courbes-legende');
    ul.innerHTML = d.series.map(function (s, i) {
      var st = STYLES[s.etat], dernier = s.valeurs[s.valeurs.length - 1];
      return '<li><button type="button" class="courbes-cle serie--' + s.etat + '" aria-pressed="' + !s.masquee + '" data-serie="' + i + '">' +
        '<svg class="courbes-trait" viewBox="0 0 28 12" aria-hidden="true" focusable="false"><line x1="0" y1="6" x2="28" y2="6" stroke="currentColor" stroke-width="2" stroke-dasharray="' + (st.tirets.join(' ') || 'none') + '"/>' +
        '<g fill="currentColor">' + MARQUEURS[st.point] + '</g></svg>' +
        '<span class="courbes-cle-nom">' + echapper(s.libelle) + '</span><span class="chiffres">' + fmt(dernier == null ? 0 : dernier) + '</span></button></li>';
    }).join('');
    ul.onclick = function (e) {
      var b = e.target.closest('.courbes-cle'); if (!b) { return; }
      var chart = zone._courbes;   /* le graphique courant : celui d'une période abandonnée est détruit */
      if (!chart || !chart.canvas) { return; }
      var i = +b.getAttribute('data-serie'), visible = !chart.isDatasetVisible(i);
      chart.setDatasetVisibility(i, visible); chart.update();
      b.setAttribute('aria-pressed', String(visible));
      aide(zone, false);
    };
  }

  /* Deux phrases d'aide dans le gabarit : la générale, et celle qui explique « Actif » masqué au départ */
  function aide(zone, masque) {
    var g = zone.querySelector('.courbes-aide:not(.courbes-aide--masque)'), m = zone.querySelector('.courbes-aide--masque');
    if (g && m) { g.hidden = masque; m.hidden = !masque; }
  }

  function tableau(zone, d) {
    var t = zone.querySelector('.courbes-tableau');
    if (!t) { return; }
    var titres = d.titres || d.labels, lignes = [];
    for (var i = d.labels.length - 1; i >= 0; i--) {   /* du plus récent au plus ancien */
      lignes.push('<tr><th scope="row">' + echapper(titres[i]) + '</th>' + d.series.map(function (s) { return '<td>' + (s.valeurs[i] == null ? '—' : fmt(s.valeurs[i])) + '</td>'; }).join('') + '</tr>');
    }
    t.innerHTML = '<caption class="lecteur">Membres par étape, du plus récent au plus ancien</caption>' +
      '<thead><tr><th scope="col">' + (d.pas === 'jour' ? 'Jour' : d.pas === 'semaine' ? 'Semaine' : 'Mois') + '</th>' +
      d.series.map(function (s) { return '<th scope="col">' + echapper(s.libelle) + '</th>'; }).join('') + '</tr></thead><tbody>' + lignes.join('') + '</tbody>';
  }

  function resume(d) {
    var titres = d.titres || d.labels, pas = { jour: 'par jour', semaine: 'par semaine', mois: 'par mois' }[d.pas] || '';
    return 'Courbes des membres par étape, ' + pas + ', de ' + titres[0].toLowerCase() + ' à ' + titres[titres.length - 1].toLowerCase() +
      '. Dernières valeurs : ' + d.series.map(function (s) { return s.libelle + ' ' + fmt(s.valeurs[s.valeurs.length - 1]); }).join(', ') +
      '. Le détail est dans le tableau sous le graphique.';
  }


  /* ---------- Données : forme du serveur (coptapp.services.serie_circuit) ou forme déjà prête ----------
     Serveur : { periode, pas, dates: ["2026-10-17", …], series: { saisi: […], valide_antenne: […], … }, derniere_mise_a_jour }
     Prête   : { periode, pas, labels: […], titres: […], series: [ { etat, libelle, valeurs }, … ] } */
  var ORDRE = ['saisi', 'valide_antenne', 'valide_province', 'actif', 'renvoye'];
  var LIBELLES = { saisi: 'Saisi', valide_antenne: 'Validé antenne', valide_province: 'Validé province', actif: 'Actif', renvoye: 'Renvoyé' };
  var fCourt = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short' });
  var fJour = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  var fSemaine = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' });
  var fMois = new Intl.DateTimeFormat('fr-FR', { month: 'short', year: 'numeric' });
  var fMoisLong = new Intl.DateTimeFormat('fr-FR', { month: 'long', year: 'numeric' });
  function majuscule(t) { return t.charAt(0).toUpperCase() + t.slice(1); }
  function jour(iso) { var p = iso.split('-'); return new Date(+p[0], +p[1] - 1, +p[2]); }

  function normaliser(brut) {
    var d = { periode: brut.periode, pas: brut.pas, labels: brut.labels, titres: brut.titres, series: brut.series };
    if (!Array.isArray(d.series)) {
      d.series = ORDRE.filter(function (e) { return brut.series && brut.series[e]; }).map(function (e) { return { etat: e, libelle: LIBELLES[e], valeurs: brut.series[e] }; });
    }
    if (!d.labels && brut.dates) {
      var dates = brut.dates.map(jour), dernier = dates.length - 1;
      d.labels = dates.map(function (x) { return d.pas === 'mois' ? fMois.format(x) : fCourt.format(x); });
      d.titres = dates.map(function (x, i) {
        if (d.pas === 'jour') { return majuscule(fJour.format(x)); }
        if (d.pas === 'semaine') { return 'Semaine jusqu’au ' + fSemaine.format(x); }
        return majuscule(fMoisLong.format(x)) + (i === dernier ? ' (en cours)' : '');
      });
    }
    /* Avant le premier relevé, tout vaut zéro : le graphique commence au premier pas qui a des chiffres */
    var debut = 0, n = d.labels ? d.labels.length : 0;
    function total(i) { return d.series.reduce(function (t, s) { return t + (s.valeurs[i] || 0); }, 0); }
    while (debut < n && total(debut) === 0) { debut++; }
    if (debut > 0) {
      d.labels = d.labels.slice(debut); if (d.titres) { d.titres = d.titres.slice(debut); }
      d.series.forEach(function (s) { s.valeurs = s.valeurs.slice(debut); });
    }
    return d;
  }

  var PAS = {
    jour: 'Un point par jour : effectif à la fin de chaque jour.',
    semaine: 'Un point par semaine : effectif à la fin du dernier jour.',
    mois: 'Un point par mois : effectif en fin de mois.'
  };

  function dessiner(zone, brut) {
    if (zone._courbes) { zone._courbes.destroy(); zone._courbes = null; }
    var anciennes = zone.querySelector('.courbes-legende'); if (anciennes) { anciennes.onclick = null; }
    zone.classList.remove('est-en-erreur');
    var d = normaliser(brut), vide = !d.labels || d.labels.length < 2;
    zone.classList.toggle('est-vide', vide);
    var pas = zone.querySelector('.courbes-pas');
    if (pas && PAS[d.pas]) { pas.textContent = PAS[d.pas]; }
    if (vide) { zone.removeAttribute('aria-busy'); return; }
    tableau(zone, d);
    /* « Actif » écrase les autres courbes quand il les dépasse plus de 5 fois : masqué au départ, et on le dit */
    var maxi = function (s) { return Math.max.apply(null, s.valeurs.map(function (v) { return v || 0; })); };
    var autres = Math.max.apply(null, d.series.filter(function (s) { return s.etat !== 'actif'; }).map(maxi).concat([1]));
    var masque = false;
    d.series.forEach(function (s) { s.masquee = s.etat === 'actif' && maxi(s) > 5 * autres; masque = masque || s.masquee; });
    var toile = zone.querySelector('canvas');
    toile.setAttribute('aria-label', resume(d));
    zone.setAttribute('aria-busy', 'true');
    return chargerChart(zone.getAttribute('data-chartjs')).then(function (Chart) {
      var chart = zone._courbes = creer(Chart, toile, d);
      legende(zone, chart, d);
      aide(zone, masque);
      zone.removeAttribute('aria-busy');
    });
  }

  function echec(zone, err) {
    zone.removeAttribute('aria-busy'); zone.classList.add('est-en-erreur');
    if (window.console) { console.error(err); }
  }

  /* Deux sources : data-serie-url (JSON du serveur, ?periode=…) ou un <script type="application/json"> dans la zone */
  function charger(zone, periode) {
    var url = zone.getAttribute('data-serie-url');
    if (!url) {
      var src = zone.querySelector('script[type="application/json"]');
      if (!src) { return; }
      try { Promise.resolve(dessiner(zone, JSON.parse(src.textContent))).catch(function (e) { echec(zone, e); }); } catch (e) { echec(zone, e); }
      return;
    }
    var numero = zone._requete = (zone._requete || 0) + 1;   /* une réponse lente d'une période abandonnée est ignorée */
    zone.setAttribute('aria-busy', 'true');
    fetch(url + (url.indexOf('?') < 0 ? '?' : '&') + 'periode=' + encodeURIComponent(periode || '30j'), { credentials: 'same-origin', headers: { Accept: 'application/json' } })
      .then(function (r) { if (!r.ok) { throw new Error('Série du circuit : HTTP ' + r.status); } return r.json(); })
      .then(function (brut) { if (numero === zone._requete) { return dessiner(zone, brut); } })
      .catch(function (e) { if (numero === zone._requete) { echec(zone, e); } });
  }

  function periodeDe(zone) {
    var feuille = zone.closest('.feuille') || document, r = feuille.querySelector('.courbes-periode input:checked');
    return r ? r.value : zone.getAttribute('data-periode') || '30j';
  }

  function monterZone(zone) {
    var feuille = zone.closest('.feuille');
    if (feuille && !feuille._courbesPeriode && zone.hasAttribute('data-serie-url')) {
      feuille._courbesPeriode = true;
      feuille.addEventListener('change', function (e) { if (e.target.closest('.courbes-periode')) { charger(zone, e.target.value); } });
    }
    charger(zone, periodeDe(zone));
  }

  function monter(racine) {
    var r = racine || document;
    var zones = r.matches && r.matches('[data-courbes]') ? [r] : [].slice.call(r.querySelectorAll('[data-courbes]'));
    zones.forEach(monterZone);
  }

  document.addEventListener('htmx:afterSettle', function (e) { monter(e.target); });
  document.addEventListener('themechange', function () {
    document.querySelectorAll('[data-courbes]').forEach(function (z) { if (z._courbes) { couleurs(z._courbes); z._courbes.update('none'); } });
  });

  window.FenamoCourbes = { monter: monter, normaliser: normaliser };
})();
