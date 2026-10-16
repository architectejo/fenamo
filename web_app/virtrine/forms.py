from django import forms
from virtrine.models import Article, Config
from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Div, Submit

#______Form config

class ConfigForm(forms.ModelForm):

    class Meta:
        model = Config
        # Liste blanche explicite (D2) : ni les interrupteurs réservés au SU (donnees_reelles_actif, paiement_en_ligne_actif,
        # langues_actives), ni aucun futur champ ajouté au modèle, ne passent par ce formulaire d'éditeur.
        fields = ('nom', 'slogant', 'welcome_text', 'description', 'adresse', 'facebook', 'twitter', 'youtube', 'gmail',
                  'instagram', 'linkedin', 'logo', 'image_background', 'apk', 'apk_version', 'apk_date', 'apk_notice')


    def __init__(self, *args, **kwargs):
        super(ConfigForm, self).__init__(*args, **kwargs)

        self.helper = FormHelper()
        # Ajouter une classe CSS à tous les champs du formulaire
        for field_name, field in self.fields.items():
            self.helper.layout = Layout(Div(field, css_class='col-12 col-sm-6 py-2 wow fadeInRight'))
            field.widget.attrs['class'] = 'form-control'