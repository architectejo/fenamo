/* S-13 : scanner un QR code depuis la page de vérification.
   Le QR est décodé DANS le navigateur : l'image n'est ni envoyée ni conservée (aucune requête, aucun stockage, aucun journal du contenu).
   On n'extrait que le jeton, puis on navigue vers le gabarit fourni par le serveur (data-gabarit), jamais vers l'URL lue.
   Sans JavaScript ou sans caméra, la saisie manuelle reste. */
(function (racine) {
  'use strict';

  var JETON = '[A-Za-z0-9_-]{16,64}';
  /* Chemin que l'application encode dans le QR : /v/<jeton>/ , sans préfixe de langue (elle n'en met jamais). */
  var RE_CHEMIN = new RegExp('^/v/(' + JETON + ')/$');

  /* Règles de validation (fonction pure, testable sous Node).
     contexte : { hotes: [hôtes acceptés], hote: location.host, protocole: location.protocol }.
     Seul un lien https://<hôte accepté>/v/<jeton>/ est reconnu ; un jeton nu, un autre schéma ou un autre chemin sont refusés.
     Exception de développement : sur une page servie en http (localhost), un lien http vers l'hôte courant est accepté.
     En production (page en https), l'hôte courant n'est jamais ajouté aux hôtes acceptés.
     Retourne le jeton, ou null si le contenu n'est pas un lien de la FENAMO-RDC. */
  function lireJeton(texte, contexte) {
    if (typeof texte !== 'string') { return null; }
    var t = texte.trim();
    if (!t || t.length > 300) { return null; }
    if (/[\s\u0000-\u001f]/.test(t) || t.indexOf('?') !== -1 || t.indexOf('#') !== -1) { return null; }
    var url;
    try { url = new URL(t); } catch (e) { return null; }
    var ctx = contexte || {};
    if (url.username || url.password || url.search || url.hash) { return null; }
    var hote_ok = false;
    if (url.protocol === 'https:') {
      var hotes = (ctx.hotes || []).map(function (h) { return String(h).trim().toLowerCase(); }).filter(Boolean);
      hote_ok = !url.port && hotes.indexOf(url.hostname.toLowerCase()) !== -1;
    } else if (url.protocol === 'http:' && ctx.protocole === 'http:') {
      hote_ok = !!ctx.hote && url.host.toLowerCase() === String(ctx.hote).toLowerCase();
    }
    if (!hote_ok) { return null; }
    var m = RE_CHEMIN.exec(url.pathname);
    return m ? m[1] : null;
  }

  racine.VerifierQR = { lireJeton: lireJeton };
  if (typeof module === 'object' && module.exports) { module.exports = { lireJeton: lireJeton }; }
  if (typeof document === 'undefined') { return; }

  var bloc = document.querySelector('[data-qr]');
  if (!bloc) { return; }

  var $ = function (s, r) { return (r || document).querySelector(s); };
  var btnOuvrir = $('[data-qr-ouvrir]', bloc);
  var btnPhoto = $('[data-qr-photo-ouvrir]', bloc);
  var saisiePhoto = $('[data-qr-photo]', bloc);
  var dialogue = $('[data-qr-camera]');
  var video = $('[data-qr-video]');
  var statut = $('[data-qr-statut]');
  var conseilSombre = $('[data-qr-conseil="sombre"]');
  var btnLampe = $('[data-qr-lampe]');
  var btnAnnuler = $('[data-qr-annuler]');
  var gabarit = bloc.getAttribute('data-gabarit') || '';
  var hotes = (bloc.getAttribute('data-hotes') || '').split(',');
  var contexte = function () { return { hotes: hotes, hote: location.host, protocole: location.protocol }; };

  var flux = null, minuteur = null, occupe = false, ouvert = false, enCours = false, appel = 0, inertes = [];
  var debutSombre = 0, debutLecture = 0, texteInitial = statut ? statut.textContent : '';
  var promesseDecodeur = null;
  var canvasCam = document.createElement('canvas');
  var chapo = $('[data-qr-chapo]'), libelleSaisie = $('[data-qr-libelle]');

  /* Le bloc n'apparaît qu'avec JavaScript : les textes qui parlent de scan arrivent en même temps. */
  bloc.hidden = false;
  if (chapo && chapo.getAttribute('data-qr-chapo')) { chapo.textContent = chapo.getAttribute('data-qr-chapo'); }
  if (libelleSaisie && libelleSaisie.getAttribute('data-qr-libelle')) { libelleSaisie.textContent = libelleSaisie.getAttribute('data-qr-libelle'); }

  /* ---------- Messages ---------- */
  function montrer(nom) {
    Array.prototype.forEach.call(bloc.querySelectorAll('[data-qr-message]'), function (m) { m.hidden = true; });
    if (!nom) { return; }
    var m = $('[data-qr-message="' + nom + '"]', bloc);
    if (m) { m.hidden = false; m.focus(); }
  }

  /* ---------- Décodeurs : BarcodeDetector natif, sinon jsQR chargé au premier appui ---------- */
  var detecteur = null;
  if ('BarcodeDetector' in window) {
    try { detecteur = new window.BarcodeDetector({ formats: ['qr_code'] }); } catch (e) { detecteur = null; }
  }
  function chargerDecodeur() {
    if (detecteur || window.jsQR) { return Promise.resolve(); }
    if (!promesseDecodeur) {
      promesseDecodeur = new Promise(function (ok, ko) {
        var s = document.createElement('script');
        s.src = bloc.getAttribute('data-decodeur') || '';
        var empreinte = bloc.getAttribute('data-decodeur-integrity');
        if (empreinte) { s.integrity = empreinte; }  /* même origine : le navigateur refuse un fichier altéré */
        s.onload = ok;
        s.onerror = function () { promesseDecodeur = null; var e = new Error('decodeur'); e.name = 'DecodeurIndisponible'; ko(e); };
        document.head.appendChild(s);
      });
    }
    return promesseDecodeur;
  }
  /* Retourne le texte du QR (ou '') ; `canvas` contient déjà l'image réduite.
     inversion : 'dontInvert' pour la caméra (rapide), 'attemptBoth' pour une photo (QR clair sur fond sombre compris). */
  function decoder(canvas, inversion) {
    if (detecteur) {
      return detecteur.detect(canvas).then(function (r) { return r && r.length ? String(r[0].rawValue || '') : ''; });
    }
    var ctx = canvas.getContext('2d', { willReadFrequently: true });
    var img = ctx.getImageData(0, 0, canvas.width, canvas.height);
    var r = window.jsQR(img.data, img.width, img.height, { inversionAttempts: inversion || 'dontInvert' });
    return Promise.resolve(r && r.data ? String(r.data) : '');
  }

  /* ---------- Résultat : le jeton seul, vers le gabarit du serveur ---------- */
  function aller(jeton) {
    if (!gabarit || gabarit.indexOf('__JETON__') === -1) { return false; }
    location.assign(gabarit.replace('__JETON__', jeton));
    return true;
  }

  /* ---------- Caméra ---------- */
  function arreterPistes(f) {
    if (f) { f.getTracks().forEach(function (t) { t.stop(); }); }
  }
  /* Piège de focus : tout le reste de la page devient inerte pendant que la caméra est ouverte. */
  function isoler() {
    inertes = [];
    Array.prototype.forEach.call(document.body.children, function (el) {
      if (el === dialogue || el.tagName === 'SCRIPT' || el.inert) { return; }
      el.inert = true; inertes.push(el);
    });
  }
  function rendre() {
    inertes.forEach(function (el) { el.inert = false; });
    inertes = [];
  }
  function focalisables() {
    return Array.prototype.filter.call(dialogue.querySelectorAll('button, a[href], input, [tabindex]:not([tabindex="-1"])'), function (el) {
      return !el.disabled && !el.hidden && !el.closest('[hidden]');
    });
  }
  /* Sûr à tout moment, même avant l'arrivée du flux : l'appel en attente est invalidé et arrêtera ses pistes à son arrivée. */
  function arreter() {
    appel++; enCours = false;
    if (btnOuvrir) { btnOuvrir.removeAttribute('aria-busy'); }
    rendre();
    canvasCam.width = 0; canvasCam.height = 0;
    if (minuteur) { clearInterval(minuteur); minuteur = null; }
    if (flux) { arreterPistes(flux); flux = null; }
    if (video) { video.srcObject = null; }
    if (dialogue) { dialogue.hidden = true; }
    document.body.classList.remove('qr-ouvert');
    if (btnLampe) { btnLampe.hidden = true; btnLampe.setAttribute('aria-pressed', 'false'); }
    if (conseilSombre) { conseilSombre.hidden = true; }
    if (statut) { statut.textContent = texteInitial; }
    occupe = false; debutSombre = 0;
    var etaitOuvert = ouvert; ouvert = false;
    return etaitOuvert;
  }
  function fermer() {
    if (arreter() && btnOuvrir && !btnOuvrir.hidden) { btnOuvrir.focus(); }
  }

  function analyserImage() {
    if (!ouvert || occupe || !video || !video.videoWidth) { return; }
    var echelle = Math.min(1, 640 / Math.max(video.videoWidth, video.videoHeight));
    canvasCam.width = Math.max(1, Math.round(video.videoWidth * echelle));
    canvasCam.height = Math.max(1, Math.round(video.videoHeight * echelle));
    var ctx = canvasCam.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(video, 0, 0, canvasCam.width, canvasCam.height);
    /* Luminance moyenne sur un échantillon de pixels */
    var d = ctx.getImageData(0, 0, canvasCam.width, canvasCam.height).data, somme = 0, n = 0;
    for (var i = 0; i < d.length; i += 64) { somme += 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2]; n++; }
    var maintenant = Date.now();
    if (n && somme / n < 50) { debutSombre = debutSombre || maintenant; } else { debutSombre = 0; }
    if (conseilSombre) { conseilSombre.hidden = !(debutSombre && maintenant - debutSombre >= 2000); }
    if (statut && maintenant - debutLecture > 20000 && statut.getAttribute('data-qr-statut-long')) {
      statut.textContent = statut.getAttribute('data-qr-statut-long');
    }
    occupe = true;
    decoder(canvasCam).then(function (texte) {
      occupe = false;
      if (!texte || !ouvert) { return; }
      var jeton = lireJeton(texte, contexte());
      if (jeton) {
        /* On garde le dialogue et son message « QR code lu » pendant la navigation : pagehide libère la caméra. */
        if (minuteur) { clearInterval(minuteur); minuteur = null; }
        ouvert = false;
        if (statut) { statut.textContent = statut.getAttribute('data-qr-statut-trouve') || ''; }
        if (!aller(jeton)) { arreter(); montrer('etranger'); }
      } else {
        arreter();
        montrer('etranger');
      }
    }, function () { occupe = false; });
  }

  function erreurCamera(e) {
    arreter();
    var nom = e && e.name;
    montrer(nom === 'DecodeurIndisponible' ? 'decodeur' : nom === 'NotAllowedError' || nom === 'SecurityError' ? 'refus' : 'sans-camera');
  }
  function ouvrir() {
    if (ouvert || enCours) { return; }
    enCours = true;
    var moi = ++appel;
    btnOuvrir.setAttribute('aria-busy', 'true');
    montrer(null);
    chargerDecodeur().then(function () {
      if (moi !== appel) { return null; }
      return navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' } }, audio: false });
    }).then(function (f) {
      if (!f) { return; }
      if (moi !== appel || document.hidden) { arreterPistes(f); if (moi === appel) { arreter(); } return; }
      flux = f; ouvert = true; enCours = false;
      btnOuvrir.removeAttribute('aria-busy');
      video.srcObject = f;
      var p = video.play(); if (p && p.catch) { p.catch(function () { /* lecture refusée : l'utilisateur peut annuler */ }); }
      dialogue.hidden = false;
      isoler();
      document.body.classList.add('qr-ouvert');
      debutLecture = Date.now();
      var piste = f.getVideoTracks()[0];
      var capacites = piste && piste.getCapabilities ? piste.getCapabilities() : {};
      if (btnLampe) { btnLampe.hidden = !capacites.torch; }
      if (btnAnnuler) { btnAnnuler.focus(); }
      minuteur = setInterval(analyserImage, 250);
    }).catch(function (e) { if (moi === appel) { erreurCamera(e); } });
  }

  /* ---------- Photo ou capture ---------- */
  function lirePhoto(fichier) {
    var bitmap = null, canvas = document.createElement('canvas');
    btnPhoto.setAttribute('aria-busy', 'true');
    chargerDecodeur().then(function () { return createImageBitmap(fichier); }).then(function (b) {
      bitmap = b;
      var echelle = Math.min(1, 1024 / Math.max(b.width, b.height));
      canvas.width = Math.max(1, Math.round(b.width * echelle));
      canvas.height = Math.max(1, Math.round(b.height * echelle));
      canvas.getContext('2d', { willReadFrequently: true }).drawImage(b, 0, 0, canvas.width, canvas.height);
      return decoder(canvas, 'attemptBoth');
    }).then(function (texte) {
      var jeton = texte ? lireJeton(texte, contexte()) : null;
      if (!jeton || !aller(jeton)) { montrer(texte ? 'etranger' : 'illisible'); }
    }).catch(function (e) {
      montrer(e && e.name === 'DecodeurIndisponible' ? 'decodeur' : 'illisible');
    }).then(function () {
      /* finally : tout est libéré, quoi qu'il arrive */
      if (bitmap && bitmap.close) { bitmap.close(); }
      canvas.width = 0; canvas.height = 0;
      saisiePhoto.value = '';
      btnPhoto.removeAttribute('aria-busy');
    });
  }

  /* ---------- Branchement ---------- */
  var camera = window.isSecureContext && navigator.mediaDevices && navigator.mediaDevices.getUserMedia && dialogue && video;
  if (!camera) {
    if (btnOuvrir) { btnOuvrir.hidden = true; }
    if (btnPhoto) { btnPhoto.classList.add('bouton--principal'); }
    var m = $('[data-qr-message="sans-camera"]', bloc); if (m) { m.hidden = false; }
  } else {
    btnOuvrir.hidden = false;
    btnOuvrir.addEventListener('click', ouvrir);
    btnAnnuler.addEventListener('click', fermer);
    document.addEventListener('keydown', function (e) {
      if (dialogue.hidden) { return; }
      if (e.key === 'Escape') { fermer(); return; }
      if (e.key !== 'Tab') { return; }
      /* Boucle de Tab dans le dialogue (en plus de inert, pour les navigateurs qui l'ignorent) */
      var f = focalisables(); if (!f.length) { return; }
      var premier = f[0], dernier = f[f.length - 1];
      if (!dialogue.contains(document.activeElement)) { e.preventDefault(); premier.focus(); }
      else if (e.shiftKey && document.activeElement === premier) { e.preventDefault(); dernier.focus(); }
      else if (!e.shiftKey && document.activeElement === dernier) { e.preventDefault(); premier.focus(); }
    });
    document.addEventListener('visibilitychange', function () { if (document.hidden) { arreter(); } });
    window.addEventListener('pagehide', arreter);
    if (btnLampe) {
      btnLampe.addEventListener('click', function () {
        var piste = flux && flux.getVideoTracks()[0]; if (!piste) { return; }
        var allume = btnLampe.getAttribute('aria-pressed') !== 'true';
        piste.applyConstraints({ advanced: [{ torch: allume }] }).then(function () {
          btnLampe.setAttribute('aria-pressed', allume ? 'true' : 'false');
        }, function () { btnLampe.hidden = true; });
      });
    }
  }
  if (btnPhoto && saisiePhoto) {
    btnPhoto.addEventListener('click', function () { montrer(null); saisiePhoto.click(); });
    saisiePhoto.addEventListener('change', function () {
      var f = saisiePhoto.files && saisiePhoto.files[0];
      if (f && typeof createImageBitmap === 'function') { lirePhoto(f); } else { saisiePhoto.value = ''; montrer('illisible'); }
    });
  } else if (btnPhoto) { btnPhoto.hidden = true; }
})(typeof window !== 'undefined' ? window : globalThis);
