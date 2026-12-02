from django import forms
from coptapp.models import *
from django.contrib.auth import get_user_model
from django.utils.translation import gettext_lazy as _
from django.utils.text import capfirst

User = get_user_model()
# Formulaires de l'association membre et de l'antenne : LISTE BLANCHE de champs (jamais d'exclude).
class AssociationMembreForm(forms.ModelForm):
    ville = forms.ModelChoiceField(queryset=Ville.objects.order_by('nom').exclude(nom=None), label='Antenne', empty_label='Selectionnez une antenne')
    class Meta:
        model = AssociationMembre
        fields = ('ville', 'type_de_structure', 'num_justice', 'capture_justice', 'nom', 'nom_responsable', 'sigle', 'logo', 'adresse', 'phone', 'email', 'preuve_de_paiement', 'twitter', 'facebook', 'instagram', 'linkedin')
        labels = {
            'nom':'Dénomination',
            'ville':'Antenne',
            'num_justice':'N° Justice (F92 ou Personnalité juridique)',
            'nom_responsable':"Nom du responsable"
        }

    def __init__(self, *args, **kwargs):
        super(AssociationMembreForm, self).__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            field.widget.attrs['class'] = 'form-control'

class AssociationMembreIdentifyForm(forms.ModelForm):
    province = forms.ModelChoiceField(queryset=Province.objects.order_by('nom').exclude(nom=None), label='Province', required=True)
    types = [
        ('NATIONALE','NATIONALE'),
        ('PROVINCIALE','PROVINCIALE'),
        ('TERRITORIALE','TERRITORIALE')
    ]
    type_de_structure = forms.ChoiceField(choices=types, label="Type d'association")
    class Meta:
        model = AssociationMembre
        fields = ('province', 'type_de_structure', 'num_justice', 'capture_justice', 'nom', 'nom_responsable', 'sigle', 'logo', 'adresse', 'phone', 'email', 'preuve_de_paiement', 'twitter', 'facebook', 'instagram', 'linkedin')
        labels = {
            'nom':'Dénomination',
            'type_de_structure':"Type d'association",
            'num_justice':'N° Justice (F92 ou PERSONNALITE JURIDIQUE)',
            'capture_justice':"Capture (F92 ou PERSONNALITE JURIDIQUE)",
            'preuve_de_paiement':"Capture de la preuve de paiement"
        }

    def __init__(self, *args, **kwargs):
        super(AssociationMembreIdentifyForm, self).__init__(*args, **kwargs)
        self.fields['capture_justice'].required = True
        self.fields['preuve_de_paiement'].required = True
        for field_name, field in self.fields.items():
            field.widget.attrs['class'] = 'form-control'

# Formulaires de membre : LISTE BLANCHE de champs (jamais d'exclude : un champ ajouté au modèle ne doit pas devenir
# modifiable par un POST forgé).
class MembreForm(forms.ModelForm):
    genre_liste = [('HOMME','HOMME'),('FEMME','FEMME')]
    qualites_liste = [('PROPRIETAIRE','PROPRIETAIRE'),('MOTARD ET PROPRIETAIRE','MOTARD ET PROPRIETAIRE')]
    titre_liste = [('MR','MR'),('MME','MME'),('MLLE','MLLE')]
    fonction_liste = [('Membre simple','Membre simple'),('Membre du comité','Membre du comité'),('Associe','Associe')]
    comite_liste = [('SUPERVISION MOBILE','SUPERVISION MOBILE'),('SUPERVISION PARKING','SUPERVISION PARKING'),('ANTENNE','ANTENNE'),('COORDINATION PROVINCIAL','COORDINATION PROVINCIAL'),('COMITE NATIONAL','COMITE NATIONAL'),('ZONE OPS','ZONE OPS')]
    etat_civil_liste = [('Celibataire','Celibataire'),('Marié(e)','Marié(e)'),('Divorcé','Divorcé'),('Veuf(Veuve)','Veuf(Veuve)')]
    categorie_liste = [('H','H'),('F','F'),('S','S')]
    genre = forms.ChoiceField(choices=genre_liste)
    qualite = forms.ChoiceField(choices=qualites_liste, label="Qualité")
    titre = forms.ChoiceField(choices=titre_liste)
    fonction = forms.ChoiceField(choices=fonction_liste)
    comite = forms.ChoiceField(choices=comite_liste, label="Rôle")
    etat_civil = forms.ChoiceField(choices=etat_civil_liste, label="État civil")
    categorie =forms.ChoiceField(choices=categorie_liste, label="Catégorie")
    date_naissance = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'), label="Date de naissance")
    creer_quand_meme = forms.BooleanField(required=False, label=_("Ce n'est pas la même personne : créer quand même"))  # retiré par la vue sans doublon
    class Meta:
        model = Membre
        fields = (
            'fiche_id',
            'ville',
            'code_parking',
            'nom',
            'date_naissance',
            'lieux_naissance',
            'genre',
            'titre',
            'fonction',
            'comite',
            'brevet',
            'etat_civil',
            'nom_epouse',
            'nation',
            'numero_carte_d_electeur',
            'nom_pere',
            'nom_mere',
            'village',
            'chefferie',
            'territoire',
            'province_origine',
            'photo',
            'adresse',
            'telephone',
            'mail',
            'categorie',
            'permis',
            'qualite',
        )
        labels = {
            'nom': _("Nom complet"),
            'date_naissance': _("Date de naissance"),
            'comite': _("Rôle"),
            'brevet': _("Numéro brevet"),
            'nom_epouse': _("Nom de l'épouse"),
            'mail': _("E-mail"),
            'fiche_id': _("Numéro de fiche"),
            'lieux_naissance': _("Lieu de naissance"),
            'telephone': _("Téléphone"),
            'qualite': _("Qualité"),
            'etat_civil': _("État civil"),
            'numero_carte_d_electeur': _("Numéro de la carte d'électeur"),
            'nom_pere': _("Nom du père"),
            'nom_mere': _("Nom de la mère"),
            'province_origine': _("Province d'origine"),
            'code_parking': _("Parking"),
        }

    def __init__(self, *args, **kwargs):
        structure = kwargs.pop('structure', None)
        super(MembreForm, self).__init__(*args, **kwargs)
        self.fields['ville'].empty_label = "Antenne"
        self.fields['ville'].label = "Antenne"

        if structure: 
            self.fields['ville'].queryset = Ville.objects.filter(province=structure.province)
        for field_name, field in self.fields.items():
            field.widget.attrs['class'] = 'form-control'


# Form of membre
class MembreFenamoForm(forms.ModelForm):
    genre_liste = [('HOMME','HOMME'),('FEMME','FEMME')]
    qualites_liste = [('PROPRIETAIRE','PROPRIETAIRE'),('MOTARD ET PROPRIETAIRE','MOTARD ET PROPRIETAIRE')]
    titre_liste = [('MR','MR'),('MME','MME'),('MLLE','MLLE')]
    fonction_liste = [('Membre simple','Membre simple'),('Membre du comité','Membre du comité'),('Associe','Associe')]
    comite_liste = [('SUPERVISION MOBILE','SUPERVISION MOBILE'),('SUPERVISION PARKING','SUPERVISION PARKING'),('ANTENNE','ANTENNE'),('COORDINATION PROVINCIAL','COORDINATION PROVINCIAL'),('COMITE NATIONAL','COMITE NATIONAL'),('ZONE OPS','ZONE OPS')]
    etat_civil_liste = [('Celibataire','Celibataire'),('Marié(e)','Marié(e)'),('Divorcé','Divorcé'),('Veuf(Veuve)','Veuf(Veuve)')]
    categorie_liste = [('H','H'),('F','F'),('S','S')]
    genre = forms.ChoiceField(choices=genre_liste)
    qualite = forms.ChoiceField(choices=qualites_liste, label="Qualité")
    titre = forms.ChoiceField(choices=titre_liste)
    fonction = forms.ChoiceField(choices=fonction_liste)
    comite = forms.ChoiceField(choices=comite_liste, label="Rôle")
    etat_civil = forms.ChoiceField(choices=etat_civil_liste, label="État civil")
    categorie =forms.ChoiceField(choices=categorie_liste, label="Catégorie")
    date_naissance = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'), label="Date de naissance")
    creer_quand_meme = forms.BooleanField(required=False, label=_("Ce n'est pas la même personne : créer quand même"))  # retiré par la vue sans doublon
    class Meta:
        model = Membre
        fields = (
            'fiche_id',
            'province',
            'code_parking',
            'nom',
            'date_naissance',
            'lieux_naissance',
            'genre',
            'titre',
            'fonction',
            'comite',
            'brevet',
            'etat_civil',
            'nom_epouse',
            'nation',
            'numero_carte_d_electeur',
            'nom_pere',
            'nom_mere',
            'village',
            'chefferie',
            'territoire',
            'province_origine',
            'photo',
            'adresse',
            'telephone',
            'mail',
            'categorie',
            'permis',
            'qualite',
        )
        labels = {
            'nom':"Nom complet",
            'date_naissance':"Date de naissance",
            'comite':"Rôle",
            'brevet':"Numéro brevet",
            'nom_epouse':"Nom de l'épouse",
            'mail':"E-mail",
            'fiche_id':"Numéro de fiche",
            'lieux_naissance':"Lieu de naissance",
            'telephone':"Téléphone",
            'qualite':"Qualité",
            'etat_civil':"État civil",
            'numero_carte_d_electeur':"Numéro de la carte d'électeur",
            'nom_pere':"Nom du père",
            'nom_mere':"Nom de la mère",
            'province_origine':"Province d'origine",
            'code_parking':"Parking",
        }

    def __init__(self, *args, **kwargs):
        super(MembreFenamoForm, self).__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            field.widget.attrs['class'] = 'form-control'

# Form of antenne
class AntenneForm(forms.ModelForm):
    class Meta:
        model = Antenne
        fields = ('nom', 'zone', 'code', 'type', 'coordination')
        labels = {
            'nom':"Nom de l'antenne",
            'zone':"Zone opérationnelle"
        }

    def __init__(self, *args, **kwargs):
        super(AntenneForm, self).__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            field.widget.attrs['class'] = 'form-control'

    def clean(self):
        """Une antenne issue d'une ville héritée reste dans la coordination de cette ville."""
        donnees = super().clean()
        origine = self.instance.ville_origine if self.instance.pk else None
        coordination = donnees.get('coordination')
        if origine is not None and origine.province_id and coordination and coordination.pk != origine.province_id:
            self.add_error('coordination', "Cette antenne est issue d'une ville de la coordination « %s » : elle ne peut pas en changer." % origine.province)
        return donnees


class AntenneSaisieForm(forms.Form):
    """Saisie d'une antenne depuis la fiche de la coordination (F-11, 2026-11-29) : nom, type, zone, code. Jamais la coordination
    (fixée par l'adresse à l'ajout, non modifiable ensuite). Les règles (unicité, normalisation) sont dans coptapp.services.antennes."""
    nom = forms.CharField(label=_("Nom de l'antenne"), max_length=50)
    type = forms.ChoiceField(label=_('Type'), choices=[('', _('Choisissez'))] + [(valeur, capfirst(libelle)) for valeur, libelle in Antenne.Type.choices])
    zone = forms.CharField(label=_('Zone opérationnelle'), max_length=50, required=False)
    code = forms.CharField(label=_('Code'), max_length=30, required=False,
                           help_text=_('Facultatif, unique ; enregistré en capitales, sans espaces (20 caractères au plus).'))


# Modification d'un membre depuis la fiche (F-21) : liste blanche, `nom` et la date de naissance obligatoires.
CHAMPS_MODIFIABLES = (
    'nom', 'a_propos', 'date_naissance', 'genre', 'titre', 'fonction', 'comite', 'nation', 'brevet', 'etat_civil',
    'adresse', 'telephone', 'mail', 'categorie', 'permis', 'qualite', 'autre_asb', 'nom_epouse', 'numero_carte_d_electeur',
    'nom_pere', 'nom_mere', 'village', 'chefferie', 'territoire', 'province_origine',
)
# Noms envoyés par la modale de la fiche -> champs du modèle (utilisés par MembreModificationForm).
ALIAS_POST = {'about': 'a_propos', 'date': 'date_naissance', 'autre_asbl': 'autre_asb', 'epouse': 'nom_epouse'}
OBLIGATOIRES = ('nom', 'date_naissance')


class MembreModificationForm(forms.ModelForm):
    """Formulaire de modification : `nom` et la date de naissance sont obligatoires (erreur de formulaire s'ils
    manquent) ; un autre champ absent du POST garde sa valeur actuelle. Date au format JJ-MM-AAAA (ou AAAA-MM-JJ)."""

    date_naissance = forms.DateField(input_formats=['%d-%m-%Y', '%Y-%m-%d'], required=True)

    class Meta:
        model = Membre
        fields = CHAMPS_MODIFIABLES + ('photo',)

    def __init__(self, data=None, files=None, instance=None, **kwargs):
        if data is not None:
            data = data.copy()
            for alias, champ in ALIAS_POST.items():
                if alias in data and champ not in data:
                    data[champ] = data[alias]
            for champ in CHAMPS_MODIFIABLES:
                if champ not in data and champ not in OBLIGATOIRES and instance is not None:
                    valeur = getattr(instance, champ)
                    data[champ] = '' if valeur is None else str(valeur)
        super().__init__(data, files, instance=instance, **kwargs)
        self.fields['nom'].required = True


# ---------------------------------------------------------------- proche et engin (F-26, F-35)

class FamilleForm(forms.Form):
    """Proche d'un membre. Longueurs maximales alignées sur le modèle `Famille` (une valeur trop longue est une erreur
    de formulaire, jamais une DataError de la base) ; année entière."""

    nom = forms.CharField(max_length=Famille._meta.get_field('beneficiere').max_length, label="Nom")
    qualite = forms.CharField(max_length=Famille._meta.get_field('qualite').max_length, label="Lien")
    genre = forms.CharField(max_length=Famille._meta.get_field('genre').max_length, label="Genre")
    annee = forms.IntegerField(min_value=1, max_value=9999, label="Année de naissance")


class EnginForm(forms.Form):
    """Engin (plaque, marque, couleur, châssis, moteur). Longueurs maximales alignées sur le modèle `Moto` ; les
    champs doivent être envoyés (ils peuvent rester vides, comme dans l'écran hérité)."""

    plaque = forms.CharField(max_length=Moto._meta.get_field('num_plaque').max_length, required=False)
    marque = forms.CharField(max_length=Moto._meta.get_field('marque').max_length, required=False)
    couleur = forms.CharField(max_length=Moto._meta.get_field('couleur').max_length, required=False)
    chassie = forms.CharField(max_length=Moto._meta.get_field('num_chassie').max_length, required=False)
    moteur = forms.CharField(max_length=Moto._meta.get_field('num_moteur').max_length, required=False)
    # D7 : moto ou tricycle. Facultatif à l'envoi (absent : « moto » à la création, inchangé à la modification), mais jamais une valeur inconnue.
    type_engin = forms.ChoiceField(choices=TYPES_ENGIN_CHOICES, required=False, label="Type d'engin", initial='moto')

    def clean(self):
        donnees = super().clean()
        absents = [nom for nom in self.fields if nom not in self.data and nom != 'type_engin']
        if absents:
            raise forms.ValidationError(MESSAGE_CHAMPS_MANQUANTS)
        return donnees


MESSAGE_CHAMPS_MANQUANTS = "Renseignez tous les champs du formulaire."


def erreurs_en_texte(formulaire):
    """Texte unique des erreurs d'un formulaire (champ : message), pour le message d'une vue."""
    def libelle(champ):
        champ_form = formulaire.fields.get(champ)
        return str(champ_form.label) if champ_form is not None and champ_form.label else champ
    return ' '.join(f"{libelle(champ)} : {' '.join(messages)}" if champ != '__all__' else ' '.join(messages)
                    for champ, messages in formulaire.errors.items())
