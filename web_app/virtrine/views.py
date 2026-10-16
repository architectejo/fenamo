from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.shortcuts import render

from compte.permissions import editeur_requis
from virtrine.forms import ConfigForm
from virtrine.models import Config
from virtrine.services import contenu

ChampsFichiers = ('logo', 'image_background', 'apk')

#______________Configuration

@editeur_requis
def config(request):
    conf = Config.objects.order_by('pk').first()  # None : le formulaire s'affiche vide ; jamais d'écriture en GET

    if request.method == 'POST':
        form = ConfigForm(request.POST, request.FILES, instance=conf)
        if form.is_valid():
            # Écriture par le service (liste blanche, journal, purge) sur une instance neuve : le formulaire a déjà modifié `conf` en mémoire.
            fichiers = {nom: fichier for nom, fichier in form.files.items() if nom in ChampsFichiers and isinstance(fichier, UploadedFile)}
            courante = Config.instance()
            donnees = {nom: valeur for nom, valeur in form.cleaned_data.items()
                       if nom not in ChampsFichiers and (valeur or '') != (getattr(courante, nom) or '')}
            try:
                contenu.enregistrer(request.user, courante, donnees, fichiers)
            except ValidationError as erreur:
                form.add_error(None, erreur)
    else:
        form = ConfigForm(instance=conf)
    return render(request, 'site/config.html', locals())
