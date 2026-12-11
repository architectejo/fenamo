from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from compte.models import Compte
from coptapp.validators import valider_image, valider_piece, valider_piece_association
from fenamo.storage import stockage_prive
from datetime import date
import logging
import secrets
from django.db import IntegrityError, transaction
from django.utils.text import slugify

# Create your models here.

#Configurations
class Province(models.Model):
    """Coordination provinciale (charte, annexe C). ``code`` est le code officiel, unique, qui sert à numéroter les engins ;
    ``sigle`` est l'ancien sigle (repli tant que le code n'est pas renseigné)."""

    class Meta:
        verbose_name = _('coordination provinciale')
        verbose_name_plural = _('coordinations provinciales')
        ordering = ['ordre', 'nom']

    user = models.ForeignKey(Compte, on_delete=models.RESTRICT, null=True, blank=True)
    nom = models.CharField(max_length=50, null=True, blank=True)
    sigle = models.CharField(max_length=5, null=True, blank=True)
    code = models.CharField(max_length=5, unique=True, null=True, blank=True, verbose_name=_('code officiel'))
    ordre = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name=_("ordre d'affichage"))
    # Dernier numéro d'identifiant de membre émis pour cette coordination (F-20) ; incrémenté SOUS VERROU par services.identifiants.
    compteur_membres = models.PositiveIntegerField(default=0, editable=False)
    mise_a_jour = models.DateTimeField(auto_now=True, null=True, blank=True)

    def __str__(self):
        return f"{self.nom}"

    @staticmethod
    def normaliser_code(code):
        """Code en majuscules sans espaces ; None si vide (l'unicité ne porte que sur les codes réels)."""
        return (code or '').strip().upper() or None

    def code_fige(self):
        """Vrai si le code enregistré ne peut plus changer : un engin a été numéroté AVEC ce code (son numéro se termine par
        le code, précédé de chiffres) OU un identifiant de membre a été émis avec ce code (F-20). Une coordination sans code enregistré n'est jamais figée, même si elle a d'anciens
        engins numérotés avec son sigle : on peut encore lui donner son code."""
        if not self.pk:
            return False
        ancien = Province.objects.filter(pk=self.pk).values_list('code', flat=True).first()
        if not ancien:
            return False
        numeros = Moto.objects.filter(province=self, numero__endswith=ancien).values_list('numero', flat=True)
        if any(numero[:-len(ancien)].isdigit() for numero in numeros):
            return True
        # F-20 : figé aussi dès qu'un identifiant de membre a été émis avec ce code (``KN-E/0000123``)
        return Membre.objects.filter(identifiant__startswith=f'{ancien}/').exists()

    def _verifier_code_modifiable(self):
        if self.pk and self.code_fige():
            ancien = Province.objects.filter(pk=self.pk).values_list('code', flat=True).first()
            if ancien != self.normaliser_code(self.code):
                raise ValidationError({'code': _("Le code ne peut plus changer : des engins ou des membres sont déjà numérotés avec ce code.")})

    def clean(self):
        super().clean()
        self._verifier_code_modifiable()

    def save(self, *args, **kwargs):
        self._verifier_code_modifiable()  # la règle vaut aussi hors formulaire (shell, services)
        self.code = self.normaliser_code(self.code)  # normalisation faite ICI, une seule fois
        super().save(*args, **kwargs)


class Ville(models.Model):
    user = models.ForeignKey(Compte, on_delete=models.RESTRICT, null=True, blank=True)
    province = models.ForeignKey(Province, on_delete=models.RESTRICT, null=True, blank=True)
    nom = models.CharField(max_length=50, null=True, blank=True)
    mise_a_jour = models.DateTimeField(auto_now=True, null=True, blank=True)
    
    def __str__(self):
        return f"{self.nom}"
    
def generer_jeton():
    """Jeton QR : code aléatoire (22 caractères URL-safe), distinct de tout identifiant interne. Appelable (default du champ) :
    une valeur NOUVELLE à chaque ligne, jamais une valeur figée au moment de la migration."""
    return secrets.token_urlsafe(16)


# Circuit d'une association membre (§ 4.4 et matrice § 4.3) : saisi (VA ou site) -> valide_province (VP, V1) -> actif (VN, V2).
CIRCUIT_ASSOCIATION = ('saisi', 'valide_province', 'actif')
ETATS_ASSOCIATION_CHOICES = [
    ('saisi', _('Saisie')), ('valide_province', _('Validée par la coordination')), ('actif', _('Active')),
    ('renvoye', _('Renvoyée')), ('supprime', _('Supprimée')),
]
QUALITES_ASSOCIATION_CHOICES = [  # charte art. 8
    ('fondateur', _('Fondateur')), ('cofondateur', _('Co-fondateur')), ('effectif', _('Effectif')),
    ('sympathisant', _('Sympathisant')), ('honneur', _("D'honneur")),
]
STATUTS_CHARTE_CHOICES = [  # charte art. 10 (F-19 les fait évoluer)
    ('active', _('Active')), ('suspendue', _('Suspendue')), ('demissionnaire', _('Démissionnaire')),
    ('exclue', _('Exclue')), ('dissoute', _('Dissoute')),
]
ORIGINES_ASSOCIATION_CHOICES = [('interne', _("Saisie dans l'application")), ('site', _('Demande venue du site'))]
ALPHABET_REFERENCE = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'  # sans 0, O, 1, I : la référence se recopie à la main


def generer_reference_suivi():
    """Référence de suivi d'une demande venue du site : ``ADH-`` + 10 caractères tirés avec ``secrets`` (jamais un compteur)."""
    return 'ADH-' + ''.join(secrets.choice(ALPHABET_REFERENCE) for _i in range(10))


class AssociationQuerySet(models.QuerySet):
    def actives(self):
        """Associations visibles du public et proposées par ``mobapp`` : circuit terminé ET statut de la charte « active »."""
        return self.filter(etat='actif', statut_charte='active')


class AssociationMembre(models.Model):
    class Meta:
        verbose_name = _('association membre')
        verbose_name_plural = _('associations membres')

    objects = AssociationQuerySet.as_manager()

    users = models.ManyToManyField(Compte, blank=True, related_name="users_of_structure")
    ville = models.ForeignKey(Ville, on_delete=models.SET_NULL, null=True, blank=True)
    province = models.ForeignKey(Province, on_delete=models.SET_NULL, null=True, blank=True)
    antenne = models.ForeignKey('Antenne', on_delete=models.SET_NULL, null=True, blank=True, related_name='associations')
    type_de_structure = models.CharField(max_length=50, null=True,blank=True, verbose_name=_("type d'association"))
    num_justice = models.CharField(max_length=50, null=True, blank=True, unique=True)
    capture_justice = models.ImageField(upload_to='./F92/', null=True, blank=True, validators=[valider_image], storage=stockage_prive)
    nom = models.CharField(max_length=255, null=True, blank=True)
    nom_responsable = models.CharField(max_length=255, null=True, blank=True)
    sigle = models.CharField(max_length=50, null=True, blank=True)
    logo = models.ImageField(upload_to='./logo/', null=True, blank=True, validators=[valider_image])
    adresse = models.CharField(max_length=255, null=True, blank=True)
    phone = models.CharField(max_length=25, default='+243...', null=True, blank=True)
    email = models.EmailField(max_length=100, default='@', null=True, blank=True)
    preuve_de_paiement = models.ImageField(upload_to='./frais/', null=True, blank=True, validators=[valider_image], storage=stockage_prive)
    twitter = models.CharField(max_length=500, null=True, blank=True)
    facebook = models.CharField(max_length=500, null=True, blank=True)
    instagram = models.CharField(max_length=500, null=True, blank=True)
    linkedin = models.CharField(max_length=500, null=True, blank=True)
    # Adresse de la fiche publique (jamais l'identifiant interne). Générée à l'enregistrement, unique, stable.
    slug = models.SlugField(max_length=80, unique=True, null=True, blank=True, editable=False)
    qualite = models.CharField(max_length=20, choices=QUALITES_ASSOCIATION_CHOICES, blank=True, default='', verbose_name=_('qualité (art. 8)'))
    statut_charte = models.CharField(max_length=20, choices=STATUTS_CHARTE_CHOICES, default='active', verbose_name=_('statut (art. 10)'))
    ville_siege = models.CharField(max_length=100, blank=True, default='', verbose_name=_('ville du siège'))
    adresse_siege = models.CharField(max_length=255, blank=True, default='', verbose_name=_('adresse du siège'))
    # État du circuit (F-13). Les associations existantes sont « actif » (migration de données).
    etat = models.CharField(max_length=20, choices=ETATS_ASSOCIATION_CHOICES, default='saisi', db_index=True)
    etat_precedent = models.CharField(max_length=20, blank=True, default='')
    motif_renvoi = models.TextField(blank=True, default='')
    # Pièces de l'art. 9 : PDF, JPEG ou PNG (type réel vérifié), 5 Mo chacune, stockage privé. Les anciens champs capture_justice et
    # preuve_de_paiement restent lus (compatibilité) et comptent comme statuts / preuve de paiement.
    piece_statuts = models.FileField(upload_to='./association/', null=True, blank=True, validators=[valider_piece_association], storage=stockage_prive)
    piece_agrement = models.FileField(upload_to='./association/', null=True, blank=True, validators=[valider_piece_association], storage=stockage_prive)
    piece_paiement = models.FileField(upload_to='./association/', null=True, blank=True, validators=[valider_piece_association], storage=stockage_prive)
    # Pièces cochées par le validateur (F-13). Noms sans « piece » : le journal ignore les clés qui en contiennent.
    verif_statuts = models.BooleanField(default=False)
    verif_agrement = models.BooleanField(default=False)
    verif_adresse = models.BooleanField(default=False)
    verif_paiement = models.BooleanField(default=False)
    # Demande venue du site (F-12b) : origine, référence de suivi aléatoire, acceptation de la charte, e-mail du demandeur.
    origine = models.CharField(max_length=10, choices=ORIGINES_ASSOCIATION_CHOICES, default='interne')
    reference_suivi = models.CharField(max_length=20, unique=True, null=True, blank=True, editable=False)
    charte_acceptee_le = models.DateTimeField(null=True, blank=True)
    mail_demandeur = models.EmailField(max_length=100, blank=True, default='')
    # Nature de l'acte de reconnaissance : récépissé F92 ou arrêté ; son numéro est dans ``num_justice`` (unique).
    type_acte = models.CharField(max_length=10, choices=[('f92', _('Récépissé F92')), ('arrete', _('Arrêté'))], blank=True, default='')
    # Date du dernier changement (date de « mise à jour » du suivi de la demande, F-12b).
    mise_a_jour = models.DateTimeField(auto_now=True, null=True, blank=True)

    def __str__(self):
        return f"{self.sigle}"

    def _generer_slug(self):
        base = slugify(self.sigle or self.nom or '')[:70].strip('-') or 'association'
        autres = AssociationMembre.objects.exclude(pk=self.pk) if self.pk else AssociationMembre.objects.all()
        candidat, n = base, 1
        while autres.filter(slug=candidat).exists():
            n += 1
            candidat = f'{base}-{n}'
        return candidat

    def save(self, *args, **kwargs):
        """Pose le slug et, pour une demande du site, la référence de suivi. La contrainte d'unicité reste le dernier garde-fou : en cas
        de course sur le slug ou la référence, nouvel essai (borné) avec une autre valeur."""
        for essai in range(5):
            if not self.slug:
                self.slug = self._generer_slug()
            if self.origine == 'site' and not self.reference_suivi:
                self.reference_suivi = generer_reference_suivi()
            try:
                with transaction.atomic():
                    return super().save(*args, **kwargs)
            except IntegrityError:
                autres = AssociationMembre.objects.exclude(pk=self.pk) if self.pk else AssociationMembre.objects.all()
                if essai == 4:
                    raise
                if autres.filter(slug=self.slug).exists():
                    self.slug = None
                elif self.reference_suivi and autres.filter(reference_suivi=self.reference_suivi).exists():
                    self.reference_suivi = None
                else:
                    raise  # autre contrainte (n° F92 déjà pris…) : remonte à l'appelant

class Antenne(models.Model):
    """Antenne (commune ou territoire, charte art. 66) d'une coordination provinciale. ``ville_origine`` garde le lien avec la
    « ville » héritée dont l'antenne est issue ; ``structure`` est l'ancien rattachement à une association membre."""

    class Type(models.TextChoices):
        COMMUNE = 'commune', _('commune')
        TERRITOIRE = 'territoire', _('territoire')

    user = models.ForeignKey(Compte, on_delete=models.RESTRICT, null=True, blank=True)
    structure = models.ForeignKey(AssociationMembre, on_delete=models.RESTRICT, null=True, blank=True,
                                  verbose_name=_('association membre'), related_name='antennes_heritees')
    coordination = models.ForeignKey(Province, on_delete=models.RESTRICT, null=True, blank=True, related_name='antennes')
    type = models.CharField(max_length=10, choices=Type.choices, blank=True)
    ville_origine = models.OneToOneField(Ville, on_delete=models.SET_NULL, null=True, blank=True, related_name='antenne_issue')
    nom = models.CharField(max_length=50, null=True, blank=True)
    zone = models.CharField(max_length=50, null=True, blank=True)
    code = models.CharField(max_length=20, unique=True, null=True, blank=True)
    mise_a_jour = models.DateTimeField(auto_now=True, null=True, blank=True)

    def __str__(self):
        return f"{self.nom}"

    def save(self, *args, **kwargs):
        if self.code is not None:
            self.code = self.code.strip() or None  # jamais de chaîne vide : l'unicité ne porte que sur les codes réels
        super().save(*args, **kwargs)


# ---------------------------------------------------------------- état unique du membre (cahier des charges § 4.4)

logger = logging.getLogger(__name__)

# SEULE définition du circuit de validation (droits.py, droits_herites.py et transitions.py l'importent d'ici).
CIRCUIT = ('saisi', 'valide_antenne', 'valide_province', 'actif')

ETATS_MEMBRE = ('saisi', 'valide_antenne', 'valide_province', 'actif', 'renvoye', 'a_renouveler', 'supprime')
ETATS_MEMBRE_CHOICES = [
    ('saisi', _('Saisi')), ('valide_antenne', _('Validé antenne')), ('valide_province', _('Validé province')), ('actif', _('Actif')),
    ('renvoye', _('Renvoyé')), ('a_renouveler', _('À renouveler')), ('supprime', _('Supprimé')),
]
CHAMPS_MIROIRS = ('is_delete', 'is_validate2', 'is_validate3', 'renvoye')
# Colonnes d'état : jamais réécrites par un save() sans update_fields (mise à jour perdue), sauf demande explicite (voir Membre.save).
CHAMPS_ETAT = ('etat', 'etat_precedent', 'motif_renvoi', *CHAMPS_MIROIRS)


def miroirs_de(etat, etat_precedent=''):
    """Valeurs des anciens booléens (miroirs lus par ``mobapp`` et les gabarits hérités) déduites de l'état UNIQUE.

    Un membre supprimé garde les drapeaux de validation de son état d'avant la suppression."""
    effectif = etat_precedent if etat == 'supprime' and etat_precedent in ETATS_MEMBRE else etat
    return {
        'is_delete': etat == 'supprime',
        'is_validate2': effectif in ('valide_antenne', 'valide_province', 'actif', 'a_renouveler'),
        'is_validate3': effectif in ('actif', 'a_renouveler'),
        'renvoye': etat == 'renvoye',
    }


def etat_depuis_drapeaux(is_delete=False, is_validate2=False, is_validate3=False, renvoye=False):
    """Règle TRANSITOIRE : état déduit des anciens booléens (écritures héritées, données non migrées)."""
    if is_delete:
        return 'supprime'
    if renvoye:
        return 'renvoye'
    if is_validate3:
        return 'actif'
    if is_validate2:
        return 'valide_antenne'
    return 'saisi'


class MembreQuerySet(models.QuerySet):
    """``update()`` garde l'état unique et ses miroirs cohérents : une écriture de ``etat`` met les miroirs à jour et vide
    ``etat_precedent`` (sauf pour « supprime »), comme ``save()`` ; une écriture HÉRITÉE des booléens (``update(is_validate2=True)``)
    est traduite en état et AVERTIT dans le journal technique. TRANSITOIRE : voir docs/correspondance-etat-membre.md (plan de retrait)."""

    def update(self, **champs):
        heritage = [c for c in CHAMPS_MIROIRS if c in champs]
        if 'etat' in champs:
            if champs['etat'] != 'supprime':
                champs.setdefault('etat_precedent', '')
            precedent = champs.get('etat_precedent', '')
            champs = {**{k: v for k, v in miroirs_de(champs['etat'], precedent).items() if k not in champs}, **champs}
            with transaction.atomic(using=self.db):  # l'état et son historique réussissent ou échouent ensemble
                pks = list(self.values_list('pk', flat=True))  # historique des états (graphique du circuit) : mêmes lignes que l'update
                total = super().update(**champs)
                if pks:
                    from coptapp.services.historique_etat import enregistrer_etat
                    enregistrer_etat(pks, champs['etat'], using=self.db)
            return total
        if not heritage:
            return super().update(**champs)
        logger.warning("Membre.objects.update(%s) : écriture héritée des booléens traduite en état (règle transitoire).", ', '.join(heritage))
        with transaction.atomic(using=self.db):
            return self._update_heritage(champs)

    def _update_heritage(self, champs):
        total = 0
        lignes = list(self.values('pk', 'etat', 'etat_precedent', *CHAMPS_MIROIRS))
        groupes = {}
        for ligne in lignes:
            nouveau = {c: champs.get(c, ligne[c]) for c in CHAMPS_MIROIRS}
            etat = etat_depuis_drapeaux(**nouveau)
            if ligne['etat'] == 'supprime' and not nouveau['is_delete'] and ligne['etat_precedent'] in ETATS_MEMBRE:
                etat = ligne['etat_precedent']  # restauration héritée : l'état d'avant la suppression, pas une lecture grossière des booléens
            elif nouveau == miroirs_de(ligne['etat'], ligne['etat_precedent']):
                etat = ligne['etat']  # aucun changement réel : l'état fin (valide_province…) n'est pas écrasé par la lecture grossière des booléens
            precedent = ligne['etat_precedent']
            if etat == 'supprime' and ligne['etat'] != 'supprime':
                precedent = ligne['etat']  # l'état d'avant la suppression est l'état courant, pas un état recalculé
            elif etat != 'supprime':
                precedent = ''
            groupes.setdefault((etat, precedent), []).append(ligne['pk'])
        autres = {k: v for k, v in champs.items() if k not in CHAMPS_MIROIRS}
        for (etat, precedent), pks in groupes.items():
            total += models.QuerySet(model=self.model, using=self.db).filter(pk__in=pks).update(
                etat=etat, etat_precedent=precedent, **miroirs_de(etat, precedent), **autres)
            from coptapp.services.historique_etat import enregistrer_etat
            enregistrer_etat(pks, etat, using=self.db)
        return total


ORIGINES_MEMBRE_CHOICES = [('interne', _("Saisi dans l'application")), ('mobile', _('Inscription mobile')),
                           ('preinscription_site', _('Pré-enregistrement du site'))]


#Démande du client
class Membre(models.Model):
    idf = models.CharField(max_length=50, null=True, blank=True)
    # ANCIEN identifiant MBR (``MBR`` + 7 chiffres), conservé et accepté en recherche ; plus attribué aux nouveaux membres (F-20, 2026-11-29).
    identifiant_mbr = models.CharField(max_length=20, unique=True, null=True, blank=True, editable=False)
    # Identifiant de membre (F-20) ``<code de la coordination>/<7 chiffres>`` : unique, attribué UNE FOIS par services.identifiants
    # (jamais pour un membre sans coordination codifiée, jamais modifié ensuite). Remplace identifiant_mbr, gardé pour les anciens membres.
    identifiant = models.CharField(max_length=20, unique=True, null=True, blank=True, editable=False)
    # Jeton du QR de la carte (F-27) : aléatoire, distinct de l'identifiant ; seul lien public vers la fiche.
    jeton_qr = models.CharField(max_length=32, unique=True, default=generer_jeton, editable=False)
    # Mot de passe de l'espace mobile /mob/ : TOUJOURS un hachage Django (128 caractères), jamais le texte en clair.
    password = models.CharField(max_length=128, null=True, blank=True)
    fiche_id = models.FileField(upload_to="./fiche_id/", null=True, blank=True, validators=[valider_piece], storage=stockage_prive)
    user = models.ForeignKey(Compte, on_delete=models.SET_NULL, null=True, blank=True)
    antenne = models.ForeignKey(Antenne, on_delete=models.SET_NULL, null=True, blank=True)
    ville = models.ForeignKey(Ville, on_delete=models.SET_NULL, null=True, blank=True)
    province = models.ForeignKey(Province, on_delete=models.SET_NULL, null=True, blank=True)
    structure = models.ForeignKey(to=AssociationMembre, on_delete=models.SET_NULL, null=True, blank=True, verbose_name=_('association membre'))
    code_parking = models.CharField(max_length=100, null=True, blank=True)
    nom = models.CharField(max_length=50, null=True, blank=True)
    date_naissance = models.DateField(null=True, blank=True)
    lieux_naissance = models.CharField(max_length=50, null=True, blank=True)
    genre = models.CharField(max_length=20, null=True, blank=True)
    titre = models.CharField(max_length=10, null=True, blank=True)
    fonction = models.CharField(max_length=30, null=True, blank=True)
    comite = models.CharField(max_length=50, null=True, blank=True)
    brevet = models.CharField(max_length=15, null=True, blank=True)
    etat_civil = models.CharField(max_length=50, null=True, blank=True)
    nom_epouse = models.CharField(max_length=50, null=True, blank=True)
    nation = models.CharField(max_length=50, default="Congolaise", null=True, blank=True)
    numero_carte_d_electeur = models.CharField(max_length=20, null=True, blank=True)
    numero_carte_de_membre = models.CharField(max_length=20, null=True, blank=True)
    nom_pere = models.CharField(max_length=50, null=True, blank=True)
    nom_mere = models.CharField(max_length=50, null=True, blank=True)
    village = models.CharField(max_length=30, null=True, blank=True)
    chefferie = models.CharField(max_length=30, null=True, blank=True)
    territoire = models.CharField(max_length=30, null=True, blank=True)
    province_origine = models.CharField(max_length=20, null=True, blank=True)
    photo = models.ImageField(upload_to='./', null=True, blank=True, validators=[valider_image], storage=stockage_prive)
    adresse = models.CharField(max_length=255, null=True, blank=True)
    telephone = models.CharField(max_length=20, null=True, blank=True)
    mail = models.EmailField(max_length=100, null=True, blank=True)
    categorie = models.CharField(max_length=20, null=True, blank=True)
    permis = models.CharField(max_length=20, null=True, blank=True)
    qualite = models.CharField(max_length=100, null=True, blank=True)
    autre_asb = models.CharField(max_length=255, null=True, blank=True)
    a_propos = models.TextField(blank=True, null=True)
    is_user = models.BooleanField(default=False, null=True, blank=True)
    is_delete = models.BooleanField(default=False)
    # Demande de suppression (F-25) : un agent ou un validateur demande, SU / privilege5 exécute (is_delete).
    suppression_demandee = models.BooleanField(default=False)
    motif_suppression = models.TextField(blank=True, default='')
    # Auteur de la demande en cours : lui (ou qui exécute) peut l'annuler.
    suppression_demandee_par = models.ForeignKey(Compte, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    # ÉTAT UNIQUE (§ 4.4) : seule source de vérité du circuit de validation. Les booléens ci-dessous (is_delete, is_validate2,
    # is_validate3, renvoye) en sont des MIROIRS recalculés par save() pour ``mobapp`` et les écrans hérités : ne les écrire nulle part ailleurs.
    etat = models.CharField(max_length=20, choices=ETATS_MEMBRE_CHOICES, default='saisi', db_index=True)
    etat_precedent = models.CharField(max_length=20, blank=True, default='', help_text=_("état d'avant la suppression (restauration)"))
    # Renvoi avec motif (F-23) : motif affiché au niveau juste en dessous ; vidé quand le dossier avance de nouveau.
    renvoye = models.BooleanField(default=False)
    motif_renvoi = models.TextField(blank=True, default='')
    is_validate1 = models.BooleanField(default=True)
    is_validate2 = models.BooleanField(default=False)
    is_validate3 = models.BooleanField(default=False)
    is_membre = models.BooleanField(default=True)
    # Provenance de la fiche (F-20d, décision du 2026-11-30) : saisie dans l'application, inscription mobile ou pré-enregistrement du site
    # confirmé au bureau. Additif : ``mobapp`` ne lit pas ce champ. Les membres déjà présents avant le lot (y compris ceux inscrits
    # par ``mobapp``) gardent ``origine='interne'`` : aucune reprise de données n'a réécrit ce champ ; seules les fiches créées depuis le lot
    # portent une origine fiable (``mobile`` posé par ``mobapp.register``, ``preinscription_site`` par la confirmation au bureau).
    origine = models.CharField(max_length=20, choices=ORIGINES_MEMBRE_CHOICES, default='interne')
    mise_a_jour = models.DateField(auto_now=True, null=True, blank=True)
    updated = models.DateTimeField(auto_now_add=True, null=True, blank=True)

    objects = MembreQuerySet.as_manager()

    class Meta:
        indexes = [models.Index(fields=['antenne', 'etat'], name='membre_antenne_etat_idx')]

    @classmethod
    def from_db(cls, db, field_names, values):
        membre = super().from_db(db, field_names, values)
        membre._etat_charge = membre.etat if 'etat' in field_names else None
        return membre

    def save(self, *args, **kwargs):
        """Écrit le membre SANS jamais réécrire l'état par inadvertance.

        - ``save()`` sans ``update_fields`` sur un membre existant ne réécrit PAS les colonnes d'état (``etat``, ``etat_precedent``,
          ``motif_renvoi`` et les miroirs) : une instance lue avant une validation ne l'annule plus (mise à jour perdue). L'état ne
          change que par ``coptapp.services.transitions`` (qui passe par ``update_fields``), ou si le code a changé ``etat`` lui-même.
        - Création : l'état vient de ``etat`` ; les miroirs sont recalculés depuis lui.
        - Règle TRANSITOIRE (écritures héritées) : si ``etat`` n'a pas été touché alors que les anciens booléens ont changé, l'état est
          déduit des booléens, en prenant ``self.etat`` comme état précédent d'une suppression, et un avertissement est journalisé."""
        charge = getattr(self, '_etat_charge', 'saisi' if self._state.adding else None)
        etat_modifie = charge is not None and self.etat != charge
        if charge is not None and not etat_modifie and self._miroirs_actuels() != miroirs_de(self.etat, self.etat_precedent):
            nouvel = etat_depuis_drapeaux(self.is_delete, self.is_validate2, self.is_validate3, self.renvoye)
            if self.etat == 'supprime' and not self.is_delete and self.etat_precedent in ETATS_MEMBRE:
                nouvel = self.etat_precedent  # restauration héritée : l'état d'avant la suppression
            if nouvel != self.etat:
                logger.warning("Membre %s : écriture héritée des booléens traduite en état %s (règle transitoire).", self.pk, nouvel)
                if nouvel == 'supprime':
                    self.etat_precedent = self.etat
                self.etat = nouvel
                etat_modifie = True
        if self.etat != 'supprime':
            self.etat_precedent = ''
        for champ, valeur in miroirs_de(self.etat, self.etat_precedent).items():
            setattr(self, champ, valeur)
        update_fields = kwargs.get('update_fields')
        if update_fields is not None:
            if set(CHAMPS_ETAT) & set(update_fields):
                kwargs['update_fields'] = list({*update_fields, 'etat', 'etat_precedent', *CHAMPS_MIROIRS})
        elif not self._state.adding and not etat_modifie and charge is not None:  # colonnes d'état figées
            kwargs['update_fields'] = [f.name for f in self._meta.concrete_fields if not f.primary_key and f.name not in CHAMPS_ETAT]
        creation = self._state.adding
        etat_ecrit = creation or (etat_modifie and (update_fields is None or bool(set(CHAMPS_ETAT) & set(update_fields))))
        with transaction.atomic(using=self._state.db):
            super().save(*args, **kwargs)
            if etat_ecrit:  # historique des états (graphique du circuit), dans la même transaction que le changement
                from coptapp.services.historique_etat import enregistrer_etat
                enregistrer_etat([self.pk], self.etat, using=self._state.db)
            # F-20 : identifiant attribué dès que le membre a une coordination codifiée (création, ou rattachement ultérieur)
            if not self.identifiant and (creation or update_fields is None or {'antenne', 'province'} & set(update_fields)):
                from coptapp.services.identifiants import attribuer_identifiant
                attribuer_identifiant(self)
        self._etat_charge = self.etat

    def refresh_from_db(self, using=None, fields=None, **kwargs):
        super().refresh_from_db(using=using, fields=fields, **kwargs)
        if fields is None or 'etat' in fields:
            self._etat_charge = self.etat

    def _miroirs_actuels(self):
        return {c: getattr(self, c) for c in CHAMPS_MIROIRS}

    def __str__(self):
        return f"{self.nom}"

class HistoriqueEtatMembre(models.Model):
    """Un intervalle pendant lequel un membre est resté dans un état : ``depuis`` (inclus) -> ``jusqu_a`` (exclu, NULL = état courant).

    Alimenté par ``Membre.save`` et ``MembreQuerySet.update`` (donc par ``coptapp.services.transitions``) : au plus UN intervalle ouvert
    par membre. Sert la série temporelle du graphique du circuit (``coptapp.services.serie_circuit``). Avant la date de déploiement,
    l'historique est une APPROXIMATION amorcée par la migration 0071 (voir docs/graphique-circuit.md)."""
    membre = models.ForeignKey(Membre, on_delete=models.CASCADE, related_name='historique_etats')
    etat = models.CharField(max_length=20, choices=ETATS_MEMBRE_CHOICES)
    depuis = models.DateTimeField()
    jusqu_a = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _("historique d'état de membre")
        verbose_name_plural = _("historiques d'état de membre")
        indexes = [
            models.Index(fields=['membre', 'jusqu_a'], name='histetat_membre_ouvert_idx'),
            models.Index(fields=['depuis', 'jusqu_a'], name='histetat_periode_idx'),
        ]
        constraints = [  # un seul intervalle ouvert par membre (ignorée par MySQL, qui ne gère pas les contraintes conditionnelles : verrou applicatif)
            models.UniqueConstraint(fields=['membre'], condition=models.Q(jusqu_a__isnull=True), name='histetat_un_seul_ouvert_par_membre'),
        ]

    def __str__(self):
        return f"{self.membre_id} : {self.etat} depuis {self.depuis:%Y-%m-%d}"


TYPES_ENGIN_CHOICES = [('moto', _('Moto (deux roues)')), ('tricycle', _('Tricycle (trois roues)'))]
# État minimal d'un engin (F-32 : le circuit complet viendra) : même vocabulaire que les membres.
ETATS_ENGIN_CHOICES = ETATS_MEMBRE_CHOICES


class Moto(models.Model):
    class Meta:
        verbose_name = _('engin')
        verbose_name_plural = _('engins')

    user = models.ForeignKey(Compte, on_delete=models.RESTRICT, null=True, blank=True)
    structure = models.ForeignKey(to=AssociationMembre, on_delete=models.SET_NULL, null=True, blank=True, verbose_name=_('association membre'))
    proprietaire = models.ForeignKey(Membre, on_delete=models.RESTRICT, null=True, blank=True)
    antenne = models.ForeignKey(Antenne, on_delete=models.RESTRICT, null=True, blank=True)
    ville = models.ForeignKey(Ville, on_delete=models.RESTRICT, null=True, blank=True)
    province = models.ForeignKey(Province, on_delete=models.RESTRICT, null=True, blank=True)
    motard_id = models.CharField(max_length=50, null=True, blank=True)
    numero = models.CharField(max_length=20, null=True, blank=True)
    photo = models.ImageField(upload_to='./', null=True, blank=True, validators=[valider_image])
    abonnement = models.DateField()
    num_plaque = models.CharField(max_length=10, null=True, blank=True)
    num_moteur = models.CharField(max_length=50, null=True, blank=True)
    num_chassie = models.CharField(max_length=50, null=True, blank=True)
    marque = models.CharField(max_length=20, null=True, blank=True)
    couleur = models.CharField(max_length=20, null=True, blank=True)
    is_delete = models.BooleanField(default=False)
    type_engin = models.CharField(max_length=10, choices=TYPES_ENGIN_CHOICES, default='moto')
    # Défaut « actif » : jusqu'au circuit F-32, un engin non supprimé compte comme actif (comportement d'``etats.etat_de``).
    etat = models.CharField(max_length=20, choices=ETATS_ENGIN_CHOICES, default='actif', db_index=True)
    jeton_qr = models.CharField(max_length=32, unique=True, default=generer_jeton, editable=False)
    mise_a_jour = models.DateField(auto_now=True, null=True, blank=True)

    def save(self, *args, **kwargs):
        """``is_delete`` (lu par mobapp) et ``etat`` restent cohérents : supprimé <=> état « supprime »."""
        if self.is_delete:
            self.etat = 'supprime'
        elif self.etat == 'supprime':
            self.etat = 'actif'
        if kwargs.get('update_fields') is not None and {'is_delete', 'etat'} & set(kwargs['update_fields']):
            kwargs['update_fields'] = list({*kwargs['update_fields'], 'is_delete', 'etat'})
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.numero}"


class VerificationPublique(models.Model):
    """Comptage des vérifications publiques (S-03, § 10.2 du site) : date, objet, mode et résultat SEULEMENT. Ni adresse IP, ni
    lien vers la fiche vérifiée, ni valeur saisie : on compte, on ne surveille pas. Purgée par ``purger_verifications``."""
    OBJETS = [('membre', _('Membre')), ('engin', _('Engin')), ('inconnu', _('Inconnu'))]
    MODES = [('identifiant', _('Identifiant de membre')), ('numero', _("Numéro d'engin")), ('jeton', _('Lien du QR code'))]
    RESULTATS = [('trouve', _('Trouvé')), ('non_valide', _('Non valide')), ('inconnu', _('Inconnu'))]

    horodatage = models.DateTimeField(default=timezone.now, db_index=True)
    objet = models.CharField(max_length=10, choices=OBJETS)
    mode = models.CharField(max_length=12, choices=MODES)
    resultat = models.CharField(max_length=12, choices=RESULTATS)

    class Meta:
        verbose_name = _('vérification publique')
        verbose_name_plural = _('vérifications publiques')
        ordering = ['-horodatage', '-id']


class TarifFrais(models.Model):
    """Montant d'un frais statutaire en francs congolais (F-66, règlement administratif art. 9), avec sa date d'effet. L'historique
    est conservé : un nouveau montant est une NOUVELLE ligne, jamais une modification (``coptapp.services.tarifs``)."""
    TYPES = [
        ('enregistrement', _("Frais d'enregistrement")), ('adhesion', _("Frais d'adhésion")), ('carte', _('Frais de carte')),
        ('numerotation', _('Frais de numérotation')), ('cotisation', _('Cotisation annuelle')),
    ]
    type = models.CharField(max_length=20, choices=TYPES)
    montant_cdf = models.PositiveIntegerField(verbose_name=_('montant (CDF)'))
    date_effet = models.DateField()
    # Décision du comité national qui fixe ce montant (facultatif) : référence du procès-verbal et date de la décision.
    decision_reference = models.CharField(max_length=100, blank=True, default='', verbose_name=_('décision du comité national (référence)'))
    decision_date = models.DateField(null=True, blank=True, verbose_name=_('décision du comité national (date)'))
    auteur = models.ForeignKey(Compte, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    cree_le = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = _('tarif de frais')
        verbose_name_plural = _('tarifs de frais')
        ordering = ['type', '-date_effet', '-id']
        constraints = [models.UniqueConstraint(fields=['type', 'date_effet'], name='tarif_unique_par_type_et_date')]

    def __str__(self):
        return f'{self.get_type_display()} : {self.montant_cdf} CDF dès le {self.date_effet}'


def generer_reference_paiement():
    """Référence interne d'un paiement : ``PAY-`` + 16 caractères tirés avec ``secrets`` (jamais un compteur, non devinable)."""
    return 'PAY-' + ''.join(secrets.choice(ALPHABET_REFERENCE) for _i in range(16))


class Paiement(models.Model):
    """Paiement en ligne d'un frais statutaire (F-65, lot 3). Le montant est fixé par le SERVEUR (``tarif_en_vigueur``) à la création et
    ne vient jamais d'une requête. Le numéro de téléphone n'est jamais conservé en entier (``telephone_masque``). Les transitions
    sont écrites par ``coptapp.services.paiement`` seulement."""
    STATUTS = [('initie', _('Initié')), ('en_attente', _('En attente')), ('reussi', _('Réussi')), ('echoue', _('Échoué')),
               ('expire', _('Expiré'))]
    MODES = [('mobile_money', _('Mobile money')), ('carte', _('Carte'))]

    reference = models.CharField(max_length=20, unique=True, default=generer_reference_paiement, editable=False)
    type = models.CharField(max_length=20, choices=TarifFrais.TYPES)
    montant = models.PositiveIntegerField()
    devise = models.CharField(max_length=3, default='CDF')
    association = models.ForeignKey(AssociationMembre, on_delete=models.RESTRICT, null=True, blank=True, related_name='paiements')
    mode = models.CharField(max_length=15, choices=MODES, default='mobile_money')
    fournisseur = models.CharField(max_length=20, blank=True, default='')
    reference_fournisseur = models.CharField(max_length=100, blank=True, default='', db_index=True)
    statut = models.CharField(max_length=12, choices=STATUTS, default='initie', db_index=True)
    telephone_masque = models.CharField(max_length=25, blank=True, default='')
    issue_simulee = models.CharField(max_length=10, blank=True, default='')  # fournisseur de simulation seulement (DEBUG)
    cree_le = models.DateTimeField(default=timezone.now, db_index=True)
    confirme_le = models.DateTimeField(null=True, blank=True)
    mise_a_jour = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        verbose_name = _('paiement')
        verbose_name_plural = _('paiements')
        ordering = ['-cree_le', '-id']

    def __str__(self):
        return f'{self.reference} ({self.statut})'


class Communique(models.Model):
    """Communiqué (F-40) : message aux utilisateurs, reçu comme notification DANS l'application. ``user`` est l'auteur.

    Ciblage : ni ``province`` ni ``antenne`` = national ; ``province`` = une coordination ; ``antenne`` (avec sa coordination) = une antenne."""
    user = models.ForeignKey(Compte, on_delete=models.RESTRICT, null=True, blank=True)
    membre = models.ForeignKey(Membre, on_delete=models.RESTRICT, null=True, blank=True)
    message = models.TextField(null=True, blank=True)
    mise_a_jour = models.DateTimeField(auto_now=True, null=True, blank=True)
    titre = models.CharField(max_length=120, blank=True, default='')
    publie_le = models.DateTimeField(null=True, blank=True, db_index=True, default=timezone.now)
    province = models.ForeignKey(Province, on_delete=models.RESTRICT, null=True, blank=True, related_name='communiques',
                                 verbose_name=_('coordination ciblée'))
    antenne = models.ForeignKey('Antenne', on_delete=models.RESTRICT, null=True, blank=True, related_name='communiques',
                                verbose_name=_('antenne ciblée'))

    @property
    def auteur(self):
        return self.user

    def __str__(self):
        return f"{self.titre or (self.message or '')[:60]}"


class LectureCommunique(models.Model):
    """« Lu » PAR compte : un communiqué lu par l'un ne l'est pas pour les autres."""
    compte = models.ForeignKey(Compte, on_delete=models.CASCADE, related_name='lectures_communiques')
    communique = models.ForeignKey(Communique, on_delete=models.CASCADE, related_name='lectures')
    lu_le = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['compte', 'communique'], name='lecture_unique_par_compte')]


class Reaction(models.Model):
    user = models.ForeignKey(Compte, on_delete=models.CASCADE, null=True, blank=True)
    membre = models.ForeignKey(Membre, on_delete=models.RESTRICT, null=True, blank=True)
    communique = models.ForeignKey(Communique, on_delete=models.CASCADE, null=True, blank=True)
    reaction = models.TextField(blank=False, null=False)
    mise_a_jour = models.DateTimeField(auto_now=True, null=True, blank=True)


class Famille(models.Model):
    user = models.ForeignKey(Compte, on_delete=models.RESTRICT, null=True, blank=True)
    membre = models.ForeignKey(Membre, on_delete=models.RESTRICT, null=True, blank=True)
    priorite = models.IntegerField(null=True, blank=True)
    beneficiere = models.CharField(max_length=50, null=True, blank=True)
    qualite = models.CharField(max_length=10, null=True, blank=True)
    genre = models.CharField(max_length=20, null=True, blank=True)
    annee = models.IntegerField(null=True, blank=True)

class Notification(models.Model):
    user = models.ForeignKey(Compte, on_delete=models.RESTRICT, null=True, blank=True)
    membre = models.ForeignKey(Membre, on_delete=models.RESTRICT, null=True, blank=True)
    titre = models.CharField(max_length=255, null=True, blank=True)
    description = models.TextField(blank=True, null=True)
    is_validate = models.BooleanField(default=False, null=True, blank=True)
    mise_a_jour = models.DateTimeField(auto_now=True, null=True, blank=True)
    
class Error(models.Model):
    user = models.ForeignKey(Compte, on_delete=models.CASCADE, null=True, blank=True)
    error404 = models.BooleanField(default=False, null=True, blank=True)



# ---------------------------------------------------------------- pré-enregistrement des demandeurs de carte (F-17, F-17b, F-20b à F-20e)

JOURS_SEMAINE_PAR_DEFAUT = '0,1,2,3,4'  # lundi (0) à vendredi (4) ; le dimanche (6) n'est jamais ouvert
ETATS_PREINSCRIPTION_CHOICES = [
    ('programmee', _('Programmée')), ('confirmee', _('Confirmée au bureau')), ('absente', _('Absente')),
    ('annulee', _('Annulée')), ('expiree', _('Expirée')),
]
QUALITES_PREINSCRIPTION_CHOICES = [('motard', _('Motard')), ('proprietaire', _('Propriétaire')), ('les_deux', _('Motard et propriétaire'))]
GENRES_PREINSCRIPTION_CHOICES = [('homme', _('Homme')), ('femme', _('Femme'))]


def generer_code_suivi_preinscription():
    """Code de suivi ``PRE-XXXXX-XXXXX`` : 10 caractères (sans 0, O, 1, I) tirés avec ``secrets`` (jamais un compteur)."""
    tirage = ''.join(secrets.choice(ALPHABET_REFERENCE) for _i in range(10))
    return f'PRE-{tirage[:5]}-{tirage[5:]}'


def generer_code_suivi(lettre):
    """Code de suivi à lire au téléphone : ``<lettre><6 chiffres>``, ex. ``K482915``. `lettre` = première lettre du code officiel de la
    coordination de l'antenne. Les 6 chiffres (zéros de tête compris) sont tirés avec ``secrets.randbelow`` : jamais un compteur. L'unicité
    est vérifiée par l'appelant, sous verrou, avec la contrainte unique en filet."""
    lettre = (str(lettre or '').strip()[:1].upper())
    if not ('A' <= lettre <= 'Z'):
        lettre = 'X'
    return f'{lettre}{secrets.randbelow(10 ** 6):06d}'


class ConfigPreinscriptionAntenne(models.Model):
    """Accueil des pré-enregistrements d'une antenne (F-17). La ligne sert aussi de VERROU de programmation (``select_for_update``)."""

    class Meta:
        verbose_name = _("accueil des pré-enregistrements d'une antenne")
        verbose_name_plural = _("accueils des pré-enregistrements des antennes")

    antenne = models.OneToOneField(Antenne, on_delete=models.CASCADE, related_name='config_preinscription')
    actif = models.BooleanField(default=False, verbose_name=_('pré-enregistrement ouvert'))
    capacite_jour = models.PositiveIntegerField(default=50, validators=[MinValueValidator(1), MaxValueValidator(2000)],
                                                verbose_name=_('capacité par jour'))
    # Jours d'ouverture : numéros de jour de la semaine (lundi = 0 … samedi = 5), séparés par des virgules ; jamais le dimanche (6).
    jours_ouverts = models.CharField(max_length=20, default=JOURS_SEMAINE_PAR_DEFAUT)
    delai_min_jours = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(30)],
                                                       verbose_name=_('délai minimal (jours ouvrables)'))
    horizon_jours = models.PositiveSmallIntegerField(default=60, validators=[MinValueValidator(1), MaxValueValidator(180)],
                                                     verbose_name=_('horizon de programmation (jours)'))
    adresse_bureau = models.CharField(max_length=255, blank=True, default='')
    horaires = models.CharField(max_length=120, blank=True, default='')
    modifie_par = models.ForeignKey(Compte, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    modifie_le = models.DateTimeField(auto_now=True, null=True, blank=True)

    def __str__(self):
        return f'accueil {self.antenne}'

    @property
    def jours_ouverts_liste(self):
        """Ensemble des numéros de jour ouverts (0 à 5)."""
        return {int(j) for j in self.jours_ouverts.split(',') if j.strip().isdigit() and 0 <= int(j) <= 5}


class JourFerme(models.Model):
    """Jour sans rendez-vous : férié national (``antenne`` vide, F-17b) ou fermeture exceptionnelle d'une antenne (F-17)."""

    class Meta:
        verbose_name = _('jour fermé')
        verbose_name_plural = _('jours fermés')
        ordering = ['date', 'antenne_id']
        constraints = [
            models.UniqueConstraint(fields=['date', 'antenne'], name='jourferme_date_antenne_unique'),
            # Un seul férié national par date (les NULL sont distincts en SQL) : appliqué par la base sous SQLite ; sous MySQL par le service.
            models.UniqueConstraint(fields=['date'], condition=models.Q(antenne__isnull=True), name='jourferme_national_date_unique'),
        ]

    date = models.DateField(db_index=True)
    antenne = models.ForeignKey(Antenne, on_delete=models.CASCADE, null=True, blank=True, related_name='jours_fermes')
    libelle = models.CharField(max_length=120)
    # Férié national récurrent (F-17b) : ``date`` est alors la date de DÉPART ; le jour et le mois reviennent chaque année, sans limite,
    # sauf les années levées (``ExceptionFerie``). Toujours faux pour une fermeture d'antenne.
    annuel = models.BooleanField(default=False)
    cree_par = models.ForeignKey(Compte, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    cree_le = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f'{self.date} {self.libelle}'


class ExceptionFerie(models.Model):
    """Année pour laquelle un férié national annuel est levé (F-17b) : le jour redevient ouvrable cette année-là seulement."""

    class Meta:
        verbose_name = _("année levée d'un jour férié")
        verbose_name_plural = _('années levées de jours fériés')
        ordering = ['jour_id', 'annee']
        constraints = [models.UniqueConstraint(fields=['jour', 'annee'], name='exceptionferie_jour_annee_unique')]

    jour = models.ForeignKey(JourFerme, on_delete=models.CASCADE, related_name='exceptions')
    annee = models.PositiveSmallIntegerField()
    cree_par = models.ForeignKey(Compte, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    cree_le = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f'{self.jour_id} levé en {self.annee}'


class Preinscription(models.Model):
    """Pré-enregistrement d'un demandeur de carte venu du site (F-20b à F-20e). Ce n'est PAS un membre : aucun identifiant F-20,
    aucun effet sur les effectifs, le circuit § 4.4 ou ``mobapp``. Le membre n'est créé qu'à la confirmation au bureau."""

    class Meta:
        verbose_name = _('pré-enregistrement')
        verbose_name_plural = _('pré-enregistrements')
        ordering = ['rendez_vous', 'ordre']
        constraints = [models.UniqueConstraint(fields=['antenne', 'rendez_vous', 'ordre'], name='preinscription_antenne_jour_ordre_unique')]
        indexes = [models.Index(fields=['antenne', 'rendez_vous', 'etat'], name='preinscription_agenda_idx'),
                   models.Index(fields=['etat', 'cloturee_le'], name='preinscription_purge_idx')]

    code_suivi = models.CharField(max_length=16, unique=True, default=generer_code_suivi_preinscription, editable=False)
    antenne = models.ForeignKey(Antenne, on_delete=models.RESTRICT, related_name='preinscriptions')
    association = models.ForeignKey(AssociationMembre, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                    verbose_name=_('association membre'))
    nom = models.CharField(max_length=40)
    postnom = models.CharField(max_length=40, blank=True, default='')
    prenom = models.CharField(max_length=40)
    genre = models.CharField(max_length=10, choices=GENRES_PREINSCRIPTION_CHOICES)
    date_naissance = models.DateField()
    telephone = models.CharField(max_length=13, db_index=True)  # forme normalisée : +243 et 9 chiffres
    mail = models.EmailField(max_length=100, blank=True, default='')
    qualite = models.CharField(max_length=15, choices=QUALITES_PREINSCRIPTION_CHOICES)
    parking_libre = models.CharField(max_length=100, blank=True, default='')
    # Pièces facultatives : stockage PRIVÉ (jamais /media/), traitées comme F-22 (type réel, EXIF retiré, recompression).
    photo = models.ImageField(upload_to='./preinscription/', null=True, blank=True, validators=[valider_image], storage=stockage_prive)
    piece_identite = models.FileField(upload_to='./preinscription/', null=True, blank=True, validators=[valider_piece], storage=stockage_prive)
    etat = models.CharField(max_length=10, choices=ETATS_PREINSCRIPTION_CHOICES, default='programmee', db_index=True)
    rendez_vous = models.DateField(db_index=True)
    # Date du premier rendez-vous donné, posée au premier report ou à la première reprogrammation (null tant que la date n'a jamais changé).
    rendez_vous_initial = models.DateField(null=True, blank=True)
    ordre = models.PositiveIntegerField()
    recue_le = models.DateTimeField(default=timezone.now, db_index=True)
    nb_reports = models.PositiveSmallIntegerField(default=0)
    empreinte_doublon = models.CharField(max_length=64, db_index=True)
    # Un membre aux mêmes nom, naissance et téléphone existait au dépôt : signalé à l'agent, jamais révélé au demandeur.
    doublon_membre = models.BooleanField(default=False)
    consentement_le = models.DateTimeField()
    membre = models.OneToOneField(Membre, on_delete=models.SET_NULL, null=True, blank=True, related_name='preinscription')
    traitee_par = models.ForeignKey(Compte, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    traitee_le = models.DateTimeField(null=True, blank=True)
    motif = models.TextField(blank=True, default='')
    cloturee_le = models.DateTimeField(null=True, blank=True)
    mise_a_jour = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.code_suivi

    @property
    def nom_complet(self):
        return ' '.join(v for v in (self.nom, self.postnom, self.prenom) if v)


class SignaturePresident(models.Model):
    """Signature du président national imprimée sur la carte de membre (F-27, décision du 2026-12-11).

    Déposée par le président (rôle PR) ; la plus récente ligne ``active`` sert. Les anciennes sont conservées (``active`` faux), jamais
    effacées. Le fichier vit sous ``PRIVATE_MEDIA_ROOT`` et ne sort que par la vue ``cartes-signature`` (connexion + rôle VN, PR ou SU).
    Sans ligne active, la carte retombe sur la signature par défaut (``CARTE_SIGNATURE_PRESIDENT``, fichier statique)."""
    fichier = models.ImageField(upload_to='signature/', storage=stockage_prive)
    nom = models.CharField(max_length=120, blank=True, default='', verbose_name=_('nom du président'))
    active = models.BooleanField(default=True)
    deposee_par = models.ForeignKey(Compte, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    deposee_le = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = _('signature du président')
        verbose_name_plural = _('signatures du président')
        ordering = ['-deposee_le', '-id']
        constraints = [models.UniqueConstraint(fields=['active'], condition=Q(active=True), name='une_signature_president_active')]

    def __str__(self):
        return f'Signature du {self.deposee_le:%Y-%m-%d} ({self.nom})'
