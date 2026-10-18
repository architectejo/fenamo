# jsQR (S-13) : version, licence, empreinte

- Fichier servi : `static/vendor/jsqr.min.js` (chargé à la demande seulement, jamais depuis un CDN).
- Bibliothèque : jsQR 1.4.0 (Cosmo Wolfe), licence **Apache-2.0** (texte : `static/vendor/jsqr.LICENSE.txt`).
- Publiée sur npm le 2021-04-24 (version figée, plus de deux semaines d'ancienneté).
- Récupérée une seule fois, au développement : `npm pack jsqr@1.4.0` (registre npm). Empreinte de l'archive vérifiée contre celle du registre : `sha512-dxLob7q65Xg2DvstYkRpkYtmKm2sPJ9oFhrhmudT1dZvNFFTlroai3AWSpLey/w5vMcLBXRgOJsbXpdN9HzU/A==`.
- Le paquet ne contient pas de version minifiée : `dist/jsQR.js` (256 885 octets, SHA-256 `bc40c8a15196236b2314db0856f72ca0b49980cd5413b8c852a7349f5fee0859`) a été minifié avec `terser@5 -c -m`, puis précédé d'une ligne de commentaire de licence.
- Empreinte du fichier livré `static/vendor/jsqr.min.js` (130 344 octets) : SHA-256 `d9367d7775e94c3d90c90bb79a7d55ef32bed9bb466ce8f4daf384ad22e6a8c7`. Un test (`test_S13_*`) la contrôle.
- Contrôle de fonctionnement : le module s'exécute sous Node et renvoie `null` sur une image blanche.
- Mise à jour : refaire la procédure à la main, changer ce fichier et l'empreinte du test.
