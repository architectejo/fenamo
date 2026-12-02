/* Suivi du pré-enregistrement (S-16) : le lien du QR de la convocation porte le code dans le fragment (#code=K482915 ou ancien PRE-…), que le
   navigateur n'envoie jamais au serveur. Ce script le lit, remplit le champ « Code de suivi » puis efface le fragment de l'adresse.
   Sans JavaScript : saisir le code imprimé en grand sur la convocation. */
(function () {
'use strict';
var champ = document.getElementById('s-code'),
    trouve = /^#code=([A-Za-z0-9 -]{7,20})$/.exec(location.hash),
    code = trouve ? trouve[1].replace(/[ -]/g, '').toUpperCase() : '',
    nouveau = /^[A-Z][0-9]{6}$/.test(code),
    forme = /^PRE([A-HJ-NP-Z2-9]{5})([A-HJ-NP-Z2-9]{5})$/.exec(code);
if (!champ || !(nouveau || forme)) { return; }
champ.value = nouveau ? code : 'PRE-' + forme[1] + '-' + forme[2];
history.replaceState(null, '', location.pathname + location.search);
var telephone = document.getElementById('s-tel');
if (telephone) { telephone.focus(); }
})();
