"""Réglages de TEST uniquement (jamais utilisés en développement ni en production).

Hacheur MD5 : le hachage par défaut de Django (PBKDF2, des centaines de milliers
d'itérations) domine le temps de la suite dès qu'un test crée un compte ou se
connecte. MD5 est instantané ; les mots de passe de test sont fictifs.
"""

from .dev import *  # noqa: F401,F403

PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']

# PDF : traitement dans le processus pendant les tests (un sous-processus Python coûte ~2 s sous Windows) ; les tests du sous-processus
# réactivent ce réglage.
COMPRESSION_PDF_SOUS_PROCESSUS = False
