/* Maquettes uniquement : simule le rendu serveur du guide pour un rôle (?role=SU|PR|VN|VP|VA|AT|VI|ED, AT par défaut).
   Ne pas intégrer : dans l'application, la vue ne rend que les sections et les blocs du rôle connecté (aucun data-roles, aucun
   data-pour dans le HTML envoyé). Doit s'exécuter AVANT guide.js, qui indexe le texte affiché.
   Autres paramètres : ?sommaire=ouvert (sommaire déplié sur téléphone, pour les captures) ; ?mesure=1 (écrit la hauteur de la
   page dans data-hauteur sur <html>, pour les captures pleine page). */
(function () {
  'use strict';
  var params = new URLSearchParams(location.search);
  var PROFILS = {
    SU: { libelle: 'Super-utilisateur', perimetre: 'Toute la fédération', nom: 'Aimé Tshibangu', initiales: 'AT' },
    PR: { libelle: 'Présidente', perimetre: 'Toute la fédération', nom: 'Francine Bwanga Ngoy', initiales: 'FB' },
    VN: { libelle: 'Validateur national', perimetre: 'Toute la fédération', nom: 'Didier Mwamba', initiales: 'DM' },
    VP: { libelle: 'Validateur provincial', perimetre: 'Coordination Kinshasa-Est', nom: 'Rose Kalala', initiales: 'RK' },
    VA: { libelle: "Validateur d'antenne", perimetre: 'Antenne de Lemba', nom: 'Emmanuel Masudi Safari', initiales: 'EM' },
    AT: { libelle: 'Agent de terrain', perimetre: 'Antenne de Lemba', nom: 'Bienvenu Kimbembe Kalala', initiales: 'BK' },
    VI: { libelle: 'Visiteur', perimetre: 'Toute la fédération · Ministère des Transports', nom: 'Sylvie Nsimba', initiales: 'SN' },
    ED: { libelle: 'Éditeur', perimetre: 'Contenu du site public', nom: 'Christelle Lukusa', initiales: 'CL' }
  };
  var role = (params.get('role') || 'AT').toUpperCase();
  if (!PROFILS[role]) { role = 'AT'; }
  var p = PROFILS[role];

  function pour(el, attr) { return (el.getAttribute(attr) || '').split(/\s+/).indexOf(role) !== -1; }

  /* Ce que le serveur n'enverrait pas : retiré du document */
  document.querySelectorAll('[data-roles]').forEach(function (el) { if (!pour(el, 'data-roles')) { el.remove(); } else { el.removeAttribute('data-roles'); } });
  document.querySelectorAll('[data-pour]').forEach(function (el) {
    if (!pour(el, 'data-pour')) { el.remove(); return; }
    while (el.firstChild) { el.parentNode.insertBefore(el.firstChild, el); }
    el.remove();
  });
  /* Lien vers une section absente pour ce rôle : texte simple, jamais un lien mort */
  document.querySelectorAll('.guide-section a[href^="#"]').forEach(function (a) {
    var id = a.getAttribute('href').slice(1);
    if (id && !document.getElementById(id)) { var s = document.createElement('span'); s.textContent = a.textContent; a.replaceWith(s); }
  });

  /* En-tête : rôle, périmètre, nombre de sections */
  document.querySelectorAll('[data-demo-role]').forEach(function (el) {
    el.className = 'role' + (role === 'VI' || role === 'ED' ? ' role--externe' : '');
    el.querySelector('.role-code').textContent = role;
    el.querySelector('.role-libelle').textContent = p.libelle;
  });
  document.querySelectorAll('[data-demo-role-libelle]').forEach(function (el) { el.textContent = p.libelle; });
  document.querySelectorAll('[data-demo-perimetre]').forEach(function (el) { el.textContent = p.perimetre; });
  document.querySelectorAll('[data-demo-nom]').forEach(function (el) { el.textContent = p.nom; });
  document.querySelectorAll('[data-demo-initiales]').forEach(function (el) { el.textContent = p.initiales; });
  var n = document.querySelectorAll('.guide-section').length;
  document.querySelectorAll('[data-demo-nb]').forEach(function (el) { el.textContent = n + ' sections'; });
  document.title = 'Guide utilisateur (' + p.libelle + ') · FENAMO-RDC';

  if (params.get('sommaire') === 'ouvert') {
    var b = document.querySelector('[data-guide-sommaire-bouton]');
    if (b) { b.setAttribute('aria-expanded', 'true'); document.getElementById(b.getAttribute('aria-controls')).classList.add('est-deplie'); }
  }
  if (params.get('mesure') === '1') {
    /* Capture pleine page : les images différées sont chargées tout de suite */
    document.querySelectorAll('img[loading="lazy"]').forEach(function (i) { i.loading = 'eager'; });
    var mesurer = function () {
      var html = document.documentElement, debords = [];
      html.setAttribute('data-hauteur', String(html.scrollHeight));
      html.setAttribute('data-largeur', String(html.clientWidth));
      html.setAttribute('data-sections', Array.prototype.map.call(document.querySelectorAll('.guide-section'), function (s) {
        return s.id + ':' + Math.round(s.getBoundingClientRect().top + scrollY);
      }).join(' '));
      /* Contrôle des débordements horizontaux (exigence : aucun à 360 px) : les 5 premiers éléments qui dépassent */
      document.querySelectorAll('body *').forEach(function (el) {
        if (debords.length < 5 && el.getBoundingClientRect().right > html.clientWidth + 1 && !el.closest('.menu')) {
          debords.push(el.tagName.toLowerCase() + '.' + String(el.className && el.className.baseVal === undefined ? el.className : '').replace(/\s+/g, '.'));
        }
      });
      html.setAttribute('data-debord', debords.join(' | ') || 'aucun');
      /* Capture à 360 px : la page est chargée dans un cadre de 360 px (Chrome sans tête ne descend pas sous 500 px) */
      if (window.parent !== window) { window.parent.postMessage({ hauteur: html.scrollHeight, largeur: html.clientWidth, debord: html.getAttribute('data-debord'), sections: html.getAttribute('data-sections') }, '*'); }
    };
    mesurer(); window.addEventListener('load', function () { setTimeout(mesurer, 50); });
    if (document.fonts && document.fonts.ready) { document.fonts.ready.then(mesurer); }
  }
})();
