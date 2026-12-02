"""Traitement d'un PDF dans un SOUS-PROCESSUS (lancé par ``coptapp.services.compression``) : le parent peut le tuer au bout du délai
maximal, ce qui donne un vrai plafond de durée sans dépendance nouvelle ni thread impossible à interrompre.

Script autonome (bibliothèque standard + pypdf, aucun import Django). Entrée : le PDF sur stdin ; argument 1 : réglages JSON
``{compresser, pages_max, flux_max, flux_par_page_max, total_max, duree_max}``. Sortie : une ligne JSON ``{statut, ...}``, un saut de
ligne, puis (statut « ok ») le PDF produit. Le PDF produit n'a JAMAIS ``/Info`` ni XMP racine ; il est compressé seulement si
``compresser`` est vrai ET si les bornes tiennent (pages déclarées et réelles, nombre et taille de flux, volume total décompressé).
Aucune API privée de pypdf.
"""
import io
import json
import sys
import time


def _limiter_memoire():
    try:
        import resource
        plafond = 768 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (plafond, plafond))
    except (ImportError, ValueError, OSError):
        pass  # indisponible (Windows, hébergeur) : le délai et les bornes restent en vigueur


def _flux_de_page(page):
    """Liste des flux de contenu (objets) d'une page, sans les décoder."""
    contenu = page.get('/Contents')
    if contenu is None:
        return []
    contenu = contenu.get_object()
    if isinstance(contenu, list):
        return [element.get_object() for element in contenu]
    return [contenu]


def _borner_flux(auteur, reglages, debut):
    """None si tous les flux de contenu respectent les bornes (nombre par page, taille décodée, total décodé), sinon le motif."""
    total = 0
    for page in auteur.pages:
        if time.monotonic() - debut > reglages['duree_max']:
            return 'delai'
        flux = _flux_de_page(page)
        if len(flux) > reglages['flux_par_page_max']:
            return 'flux_trop_gros'
        for objet in flux:
            try:
                donnees = objet.get_data()  # borné par la configuration pypdf (zlib_maximum_output_length)
            except Exception:  # noqa: BLE001 - LimitReachedError ou flux illisible : trop gros pour être traité ici
                return 'flux_trop_gros'
            total += len(donnees)
            if len(donnees) > reglages['flux_max'] or total > reglages['total_max']:
                return 'flux_trop_gros'
    return None


def traiter(octets, reglages):
    from pypdf import PdfReader, PdfWriter, apply_configuration  # pypdf épinglé à 6.x (requirements.txt) : configuration par contexte

    limite = int(reglages['flux_max']) + 1
    with apply_configuration(zlib_maximum_output_length=limite, maximum_declared_stream_length=limite,
                             array_based_stream_maximum_output_length=int(reglages['total_max']) + 1):
        return _traiter(octets, reglages, PdfReader, PdfWriter)


def _copie(lecteur, PdfWriter):
    auteur = PdfWriter()
    auteur.clone_reader_document_root(lecteur)  # API publique : racine seule, sans /Info
    return auteur


def _traiter(octets, reglages, PdfReader, PdfWriter):
    debut = time.monotonic()
    lecteur = PdfReader(io.BytesIO(octets), strict=False)
    if lecteur.is_encrypted:
        return {'statut': 'chiffre'}, b''
    racine_pages = lecteur.root_object.get('/Pages')
    declare = racine_pages.get_object().get('/Count', 0) if racine_pages is not None else 0
    compresser = bool(reglages['compresser'])
    raison = 'ok'
    if not isinstance(declare, int) or declare > reglages['pages_max']:
        compresser, raison = False, 'trop_de_pages'
    pages = None
    if compresser:
        pages = len(lecteur.pages)  # n'est lu que si le nombre déclaré est dans la borne
        if pages > reglages['pages_max']:
            compresser, raison = False, 'trop_de_pages'
    # Métadonnées : /Info (auteur, logiciel, dates) et XMP racine, dans TOUS les cas. Le XMP est retiré du lecteur AVANT la copie, et seule la
    # racine est copiée (pas le dictionnaire /Info) : aucun objet orphelin ne traîne dans le fichier produit, sans rien décoder.
    if '/Metadata' in lecteur.root_object:
        del lecteur.root_object['/Metadata']
    auteur = _copie(lecteur, PdfWriter)
    if compresser:
        motif = _borner_flux(auteur, reglages, debut)
        if motif is None:
            for page in auteur.pages:
                page.compress_content_streams(level=9)
                if time.monotonic() - debut > reglages['duree_max']:
                    compresser, raison = False, 'delai'
                    break
        else:
            compresser, raison = False, motif
        if not compresser:  # on repart d'une copie propre : pas de flux à moitié recompressés
            auteur = _copie(lecteur, PdfWriter)
    elif not reglages['compresser']:
        raison = 'desactive'
    if compresser:
        auteur.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    tampon = io.BytesIO()
    auteur.write(tampon)
    return {'statut': 'ok', 'raison': raison, 'compresse': compresser,
            'pages': pages}, tampon.getvalue()


def main():
    _limiter_memoire()
    reglages = json.loads(sys.argv[1])
    try:
        entete, corps = traiter(sys.stdin.buffer.read(), reglages)
    except Exception as erreur:  # noqa: BLE001 - analyseur tiers face à un fichier hostile : le parent garde l'original
        entete, corps = {'statut': 'illisible', 'erreur': type(erreur).__name__}, b''
    sortie = sys.stdout.buffer
    sortie.write(json.dumps(entete).encode() + b'\n' + corps)
    sortie.flush()


if __name__ == '__main__':
    main()
