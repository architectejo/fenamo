/* Maquettes seulement (à ne pas intégrer tel quel) : pré-enregistrement S-14 à S-16.
   [data-imprimer] lance l'impression du navigateur (à reprendre dans site.js : une ligne).
   La réduction des photos (canvas) est à écrire par site-web dans static/js/preinscription.js ; les états sont simulés par ?fichiers=. */
(function () {
  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-imprimer]');
    if (b) { e.preventDefault(); window.print(); }
  });
})();
