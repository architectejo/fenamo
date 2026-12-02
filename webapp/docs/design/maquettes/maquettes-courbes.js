/* Maquettes uniquement : fabrique des données fictives (coordination Kinshasa-Est) et simule le serveur
   pour la modale « Graphique ». Ne pas intégrer : dans l'application, le fragment de la modale est rendu
   par la vue (json_script) et le changement de période passe par hx-get (voir systeme-de-design.md § 8.9).
   Paramètres : ?modale=modale-graphique, &periode=30j|90j|12m|tout, &etat=vide, &basculer=actif, &tableau=ouvert */
(function () {
  'use strict';
  var params = new URLSearchParams(location.search);
  var AUJ = new Date(2026, 9, 17);
  var ETATS = [['saisi', 'Saisi'], ['valide_antenne', 'Validé antenne'], ['valide_province', 'Validé province'], ['actif', 'Actif'], ['renvoye', 'Renvoyé']];

  /* Générateur pseudo-aléatoire stable : les captures sont reproductibles */
  var graine = 20240330;
  function hasard() { graine = (graine * 1103515245 + 12345) % 2147483648; return graine / 2147483648; }

  /* Relevé quotidien depuis le 1er mai 2025 (ouverture de la saisie à Kinshasa-Est) */
  var jours = [];
  (function () {
    var d = new Date(2025, 4, 1), actif = 3960, saisi = 90, va = 40, vp = 14, renv = 8;
    while (d <= AUJ) {
      var semaine = d.getDay(), campagne = (d.getMonth() === 0 || d.getMonth() === 6) ? 2.2 : 1;   /* campagnes d'identification : janvier et juillet */
      var entrees = semaine === 0 ? 2 : Math.round((6 + hasard() * 7) * campagne);
      var versVa = semaine === 0 ? 0 : Math.round(saisi * (0.06 + hasard() * 0.05));
      var versVp = semaine === 0 || semaine === 6 ? 0 : Math.round(va * (0.08 + hasard() * 0.08));
      var lot = (semaine === 3 || semaine === 5) ? Math.round(vp * (0.55 + hasard() * 0.3)) : 0;   /* le national valide par lots */
      var renvois = Math.round(versVa * 0.08 + hasard() * 1.4), repris = Math.round(renv * (0.05 + hasard() * 0.06));
      saisi += entrees - versVa - renvois + repris; va += versVa - versVp; vp += versVp - lot; actif += lot; renv += renvois - repris;
      jours.push({ date: new Date(d), saisi: saisi, valide_antenne: va, valide_province: vp, actif: actif, renvoye: renv });
      d.setDate(d.getDate() + 1);
    }
  })();

  function iso(d) { return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }
  var parDate = {};
  jours.forEach(function (j) { parDate[iso(j.date)] = j; });

  /* Ce que renverrait GET circuit-serie?periode=… (coptapp.services.serie_circuit.serie) */
  function donnees(periode) {
    var dates = [], aujourdhui = jours[jours.length - 1].date, n;
    if (periode === '30j') { for (n = 29; n >= 0; n--) { dates.push(new Date(aujourdhui.getFullYear(), aujourdhui.getMonth(), aujourdhui.getDate() - n)); } }
    else if (periode === '90j') { for (n = 12; n >= 0; n--) { dates.push(new Date(aujourdhui.getFullYear(), aujourdhui.getMonth(), aujourdhui.getDate() - 7 * n)); } }
    else {
      var premier = jours[0].date, mois = periode === '12m' ? 12 : (aujourdhui.getFullYear() - premier.getFullYear()) * 12 + aujourdhui.getMonth() - premier.getMonth() + 1;
      for (n = mois - 1; n >= 1; n--) { dates.push(new Date(aujourdhui.getFullYear(), aujourdhui.getMonth() - n + 1, 0)); }   /* fin de chaque mois passé */
      dates.push(aujourdhui);
    }
    var vide = params.get('etat') === 'vide', series = {};
    ETATS.forEach(function (e) {
      series[e[0]] = dates.map(function (d, i) {
        if (vide) { return e[0] === 'saisi' && i === dates.length - 1 ? 4 : 0; }   /* première saisie aujourd'hui */
        var j = parDate[iso(d)]; return j ? j[e[0]] : 0;
      });
    });
    return { periode: periode, pas: { '30j': 'jour', '90j': 'semaine', '12m': 'mois', 'tout': 'mois' }[periode], dates: dates.map(iso), series: series, derniere_mise_a_jour: iso(aujourdhui) + 'T16:42:00+01:00' };
  }

  /* Le « serveur » : fetch('serie-circuit.json?periode=…') répond après 250 ms (3G simulée, courte) */
  var fetchOrigine = window.fetch.bind(window);
  window.fetch = function (url, options) {
    if (String(url).indexOf('serie-circuit.json') !== 0) { return fetchOrigine(url, options); }
    var periode = new URL(url, location.href).searchParams.get('periode') || '30j';
    if (['30j', '90j', '12m', 'tout'].indexOf(periode) < 0) { return Promise.resolve(new Response(JSON.stringify({ erreur: 'periode_invalide' }), { status: 400 })); }
    return new Promise(function (ok) { setTimeout(function () { ok(new Response(JSON.stringify(donnees(periode)), { headers: { 'Content-Type': 'application/json' } })); }, 250); });
  };

  var zone = document.getElementById('courbes-zone');
  var form = document.querySelector('[data-demo-periode]');
  var p = params.get('periode');
  if (p) {
    var r = form.querySelector('input[value="' + p + '"]');
    if (r) { r.checked = true; setTimeout(function () { if (!form.closest('.modale').hidden) { r.focus({ preventScroll: true }); } }, 120); }
  }

  function ouvrir() {
    window.FenamoCourbes.monter(zone);
    if (params.get('tableau') === 'ouvert') { zone.querySelector('.courbes-donnees').open = true; }
    var m = params.get('basculer');
    if (m) {
      var essai = 0, t = setInterval(function () {   /* attend Chart.js, puis presse la clé de légende (masquer ou afficher) */
        var b = zone.querySelector('.serie--' + m);
        if (b || ++essai > 60) { clearInterval(t); if (b) { b.click(); } }
      }, 50);
    }
  }
  document.addEventListener('click', function (e) { if (e.target.closest('[data-ouvre-modale="#modale-graphique"]')) { ouvrir(); } });
  if (params.get('modale') === 'modale-graphique') { ouvrir(); }
})();
