/* S-13 : scanner un QR code depuis la page de vérification.
   Le QR est décodé DANS le navigateur : l'image n'est ni envoyée ni conservée (aucune requête, aucun stockage, aucun journal du contenu).
   On n'extrait que le jeton, puis on navigue vers le gabarit fourni par le serveur (data-gabarit), jamais vers l'URL lue.
   Sans JavaScript ou sans caméra, la saisie manuelle reste. */
(function (racine) {
  'use strict';

  var JETON = '[A-Za-z0-9_-]{16,64}';
  var RE_JETON = new RegExp('^' + JETON + '$');
  var RE_CHEMIN = new RegExp('^/(?:(?:ln|sw|lua|kg)/)?v/(' + JETON + ')/?$');

  /* Règles de validation (fonction pure, testable sous Node).
     contexte : { hotes: [hôtes acceptés], hote: location.host, protocole: location.protocol }.
     Retourne le jeton, ou null si le contenu n'est pas un lien ou un jeton de la FENAMO-RDC. */
  function lireJeton(texte, contexte) {
    if (typeof texte !== 'string') { return null; }
    var t = texte.trim();
    if (!t || t.length > 300) { return null; }
    if (RE_JETON.test(t)) { return t; }
    if (/[\s\u0000-\u001f]/.test(t) || t.indexOf('?') !== -1 || t.indexOf('#') !== -1) { return null; }
    var url;
    try { url = new URL(t); } catch (e) { return null; }
    var ctx = contexte || {};
    var http_ok = ctx.protocole === 'http:';
    if (!(url.protocol === 'https:' || (http_ok && url.protocol === 'http:'))) { return null; }
    if (url.username || url.password || url.search || url.hash) { return null; }
    var hotes = (ctx.hotes || []).map(function (h) { return String(h).trim().toLowerCase(); }).filter(Boolean);
    var hote_ok = hotes.indexOf(url.hostname.toLowerCase()) !== -1 || (!!ctx.hote && url.host.toLowerCase() === String(ctx.hote).toLowerCase());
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

  var flux = null, minuteur = null, occupe = false, ouvert = false;
  var debutSombre = 0, debutLecture = 0, texteInitial = statut ? statut.textContent : '';
  var promesseDecodeur = null;

  bloc.hidden = false;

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
        s.onload = ok; s.onerror = function () { promesseDecodeur = null; ko(new Error('decodeur')); };
        document.head.appendChild(s);
      });
    }
    return promesseDecodeur;
  }
  /* Retourne le texte du QR (ou '') ; `canvas` contient déjà l'image réduite. */
  function decoder(canvas) {
    if (detecteur) {
      return detecteur.detect(canvas).then(function (r) { return r && r.length ? String(r[0].rawValue || '') : ''; });
    }
    var ctx = canvas.getContext('2d', { willReadFrequently: true });
    var img = ctx.getImageData(0, 0, canvas.width, canvas.height);
    var r = window.jsQR(img.data, img.width, img.height, { inversionAttempts: 'dontInvert' });
    return Promise.resolve(r && r.data ? String(r.data) : '');
  }

  /* ---------- Résultat : le jeton seul, vers le gabarit du serveur ---------- */
  function aller(jeton) {
    if (!gabarit || gabarit.indexOf('__JETON__') === -1) { montrer('etranger'); return; }
    location.assign(gabarit.replace('__JETON__', jeton));
  }

  /* ---------- Caméra ---------- */
  function arreter() {
    if (minuteur) { clearInterval(minuteur); minuteur = null; }
    if (flux) { flux.getTracks().forEach(function (t) { t.stop(); }); flux = null; }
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

  var canvasCam = document.createElement('canvas');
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
        if (statut) { statut.textContent = statut.getAttribute('data-qr-statut-trouve') || ''; }
        arreter();
        aller(jeton);
      } else {
        arreter();
        montrer('etranger');
      }
    }, function () { occupe = false; });
  }

  function erreurCamera(e) {
    arreter();
    var nom = e && e.name;
    montrer(nom === 'NotAllowedError' || nom === 'SecurityError' ? 'refus' : 'sans-camera');
  }
  function ouvrir() {
    montrer(null);
    chargerDecodeur().then(function () {
      return navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' } }, audio: false });
    }).then(function (f) {
      flux = f; ouvert = true;
      video.srcObject = f;
      var p = video.play(); if (p && p.catch) { p.catch(function () { /* lecture refusée : l'utilisateur peut annuler */ }); }
      dialogue.hidden = false;
      document.body.classList.add('qr-ouvert');
      debutLecture = Date.now();
      var piste = f.getVideoTracks()[0];
      var capacites = piste && piste.getCapabilities ? piste.getCapabilities() : {};
      if (btnLampe) { btnLampe.hidden = !capacites.torch; }
      if (btnAnnuler) { btnAnnuler.focus(); }
      minuteur = setInterval(analyserImage, 250);
    }).catch(erreurCamera);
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
      return decoder(canvas);
    }).then(function (texte) {
      var jeton = texte ? lireJeton(texte, contexte()) : null;
      if (jeton) { aller(jeton); } else { montrer(texte ? 'etranger' : 'illisible'); }
    }).catch(function () {
      montrer('illisible');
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
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && ouvert) { fermer(); } });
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
