"""Formulaire de confirmation au bureau (F-20d) : le formulaire d'enregistrement d'un membre (F-20), prérempli d'après le pré-enregistrement.

Les règles d'écriture (identifiant, doublon F-20, reprise des pièces, circuit § 4.4) restent dans ``services.preinscriptions.confirmer_preinscription`` :
ce formulaire valide la saisie de l'agent et la traduit en ``champs``.
"""
from django import forms
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from coptapp.models import AssociationMembre
from coptapp.services.preinscriptions import normaliser_telephone
from coptapp.validators import valider_image, valider_piece

LONGUEUR_NOM_MAX = 50  # Membre.nom


class ConfirmationPreinscriptionForm(forms.Form):
    nom = forms.CharField(label=_('Nom'), max_length=40)
    postnom = forms.CharField(label=_('Postnom'), max_length=40, required=False)
    prenom = forms.CharField(label=_('Prénom'), max_length=40)
    date_naissance = forms.DateField(label=_('Date de naissance'), widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'))
    sexe = forms.ChoiceField(label=_('Sexe'), choices=[('HOMME', _('Masculin')), ('FEMME', _('Féminin'))], widget=forms.RadioSelect)
    telephone = forms.CharField(label=_('Téléphone'), max_length=20)
    qualite_motard = forms.BooleanField(label=_('Motard'), required=False)
    qualite_proprietaire = forms.BooleanField(label=_('Propriétaire'), required=False)
    association = forms.ModelChoiceField(label=_('Association membre'), queryset=AssociationMembre.objects.none(), required=False,
                                         empty_label=_('Choisissez l\'association membre'))
    code_parking = forms.CharField(label=_('Parking'), max_length=100, required=False)
    permis = forms.CharField(label=_('Permis de conduire'), max_length=20, required=False)
    photo = forms.ImageField(label=_('Photo'), required=False, validators=[valider_image])
    piece_identite = forms.FileField(label=_("Pièce d'identité"), required=False, validators=[valider_piece])
    originaux_vus = forms.BooleanField(label=_("J'ai vu les originaux de la pièce d'identité et du jeton de résidence."), required=True,
                                       error_messages={'required': _("Cochez la case une fois les originaux vérifiés.")})
    ignorer_doublon = forms.BooleanField(required=False)

    def __init__(self, *args, antenne=None, pre=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['nom'].widget.attrs['autofocus'] = True  # le focus initial va au premier champ, pas au lien de l'alerte
        condition = Q(antenne=antenne) | Q(province=antenne.coordination) if antenne and antenne.coordination_id else Q(antenne=antenne)
        if pre is not None and pre.association_id:
            condition |= Q(pk=pre.association_id)
        self.fields['association'].queryset = AssociationMembre.objects.filter(condition).order_by('nom')
        self.fields['association'].label_from_instance = lambda a: a.nom or a.sigle or str(a.pk)

    def clean_telephone(self):
        brut = self.cleaned_data['telephone']
        chiffres = ''.join(c for c in brut if c.isdigit())
        telephone = normaliser_telephone('+243' + chiffres[-9:]) if len(chiffres) >= 9 else None
        if telephone is None:
            raise forms.ValidationError(_('Saisissez 9 chiffres après +243.'))
        return telephone

    def clean(self):
        donnees = super().clean()
        if not donnees.get('qualite_motard') and not donnees.get('qualite_proprietaire'):
            self.add_error('qualite_motard', _('Choisissez au moins une qualité.'))
        nom = ' '.join(v for v in (donnees.get('nom'), donnees.get('postnom'), donnees.get('prenom')) if v)
        if len(nom) > LONGUEUR_NOM_MAX:
            self.add_error('nom', _('Le nom sur la fiche dépasse %(max)d caractères (%(n)d) : abrégez un des trois noms.')
                           % {'max': LONGUEUR_NOM_MAX, 'n': len(nom)})
        donnees['nom_fiche'] = nom
        return donnees

    def champs_membre(self):
        """Corrections de l'agent, au format de ``confirmer_preinscription(champs=...)``."""
        d = self.cleaned_data
        motard, proprietaire = d['qualite_motard'], d['qualite_proprietaire']
        qualite = 'MOTARD ET PROPRIETAIRE' if motard and proprietaire else ('MOTARD' if motard else 'PROPRIETAIRE')
        champs = {'nom': d['nom_fiche'], 'date_naissance': d['date_naissance'], 'genre': d['sexe'], 'telephone': d['telephone'],
                  'qualite': qualite, 'code_parking': d['code_parking'].strip() or None, 'permis': d['permis'].strip() or None}
        if d['association'] is not None:
            champs['structure'] = d['association']
        return champs

    def fichiers_bureau(self):
        """Pièces prises au bureau (``photo``, ``piece_identite``), au format de ``confirmer_preinscription(fichiers=...)`` ; vide si aucune."""
        return {c: self.cleaned_data[c] for c in ('photo', 'piece_identite') if self.cleaned_data.get(c)}
