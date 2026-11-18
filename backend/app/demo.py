"""Données de démonstration : 3 entreprises clientes prêtes à l'emploi, avec des appels et des contacts.

    cd backend
    python -m app.demo                  crée les données (sans toucher à tes autres clients)
    python -m app.demo --reinitialiser  efface et recrée les données de démo

Mot de passe des comptes de démo : demo1234
"""

import argparse
import random
import uuid
from datetime import timedelta, timezone

from sqlalchemy import select

from .database import SessionLocale, mettre_a_jour_tables
from .agenda.creneaux import date_orale, fuseau
from .models import (LES_DEUX, APPELS, RECEPTION, Appel, Client, Connaissance, Contact, Message, QuestionSansReponse,
                     RendezVous, maintenant)
from .securite import hasher

MOT_DE_PASSE = "demo1234"

CABINET = dict(
    nom="Cabinet Dentaire Atlas", email="cabinet@demo.ma", numero_telephone="212522000100", mode=LES_DEUX,
    voix="fr-FR-DeniseNeural", nom_assistante="Sara", numero_transfert="0522334455", agenda_actif=True, rdv_duree=30, jours_ouverts="1,2,3,4,5,6",
    plages_horaires="09:00-13:00,15:00-19:00", rappel_veille=True,
    vocabulaire="Docteur Bennani, Docteure Alaoui, Maarif, détartrage, blanchiment, orthodontie, implant, carie",
    premiere_phrase="Cabinet dentaire Atlas, bonjour ! Ici Sara, comment puis-je vous aider ?",
    scenario="""Tu es Sara, l'assistante du Cabinet Dentaire Atlas, à Casablanca (quartier Maarif, 24 rue Ibnou Mounir).
Tu réponds au téléphone en français, avec un ton chaleureux, rassurant et professionnel.

=== DÉROULEMENT ===
1. Demande le nom de la personne.
2. Demande la raison de l'appel.
3. Selon la demande :
   - Rendez-vous : demande le motif, puis propose des créneaux libres de l'agenda et réserve.
   - Question : réponds avec les informations ci-dessous.
   - Urgence (douleur forte, gonflement, saignement) : propose le premier créneau du jour même.
4. Récapitule (nom, jour, heure, motif) et demande confirmation.
5. Remercie et dis au revoir.

=== INFORMATIONS ===
- Dentistes : Docteur Bennani (soins, implants) et Docteure Alaoui (orthodontie, enfants).
- Horaires : du lundi au vendredi de 9h à 13h et de 15h à 19h, le samedi de 9h à 13h.
- Tarifs : consultation 300 dirhams, détartrage 400 dirhams, blanchiment 2 500 dirhams.
- Paiement par carte ou en espèces. Mutuelles acceptées (CNSS, CNOPS).

=== RÈGLES ===
- Ne donne jamais de diagnostic médical : propose une consultation.
- Si tu ne connais pas une information, propose de prendre un message pour le cabinet.""",
    premiere_phrase_sortante="Bonjour, je suis bien avec {nom} ? Ici Sara, du Cabinet Dentaire Atlas.",
    scenario_sortant="""Tu es Sara, l'assistante du Cabinet Dentaire Atlas. C'est TOI qui appelles la personne.

=== BUT DE L'APPEL ===
Rappeler à la personne son rendez-vous de demain à dix heures avec le Docteur Bennani, et le faire confirmer.

=== DÉROULEMENT ===
1. Vérifie que tu parles bien à la bonne personne.
2. Rappelle le rendez-vous (demain, dix heures, Docteur Bennani).
3. Demande si elle confirme. Si elle ne peut pas venir, propose un autre créneau dans la semaine.
4. Remercie et dis au revoir.

=== RÈGLES ===
- Reste brève : c'est un simple rappel.
- Si ce n'est pas la bonne personne ou si elle ne veut pas parler, excuse-toi poliment et termine l'appel.""",
)

AGENCE = dict(
    nom="Agence Immobilière Riad", email="agence@demo.ma", numero_telephone="212522000200", mode=APPELS,
    voix="fr-FR-VivienneMultilingualNeural", nom_assistante="Inès", vocabulaire="Gauthier, Racine, Bourgogne, Anfa, F3, F4, terrasse, parking, crédit",
    premiere_phrase_sortante=("Bonjour {nom}, ici Inès de l'Agence Immobilière Riad. Vous nous avez laissé "
                              "vos coordonnées sur notre site, vous avez une petite minute ?"),
    scenario_sortant="""Tu es Inès, conseillère de l'Agence Immobilière Riad à Casablanca. C'est TOI qui appelles.
La personne a rempli le formulaire de contact du site au sujet d'un appartement à vendre.

=== BUT DE L'APPEL ===
Comprendre son projet et lui proposer une visite.

=== DÉROULEMENT ===
1. Présente-toi et vérifie qu'elle a une minute.
2. Pose ces questions, une à la fois : achat pour y habiter ou investir ? quartier souhaité ?
   nombre de chambres ? budget approximatif ?
3. Propose une visite de l'appartement F3 du quartier Gauthier (110 m², 2 chambres, terrasse,
   parking, 1 850 000 dirhams) ou d'un bien proche de ses critères.
4. Si elle accepte, convient d'un jour et d'une heure de visite.
5. Récapitule, remercie et dis au revoir.

=== RÈGLES ===
- Ne force jamais : si la personne n'est plus intéressée, remercie-la et termine poliment.
- Ne promets pas de prix négocié : dis que tu en parleras avec le propriétaire.""",
    premiere_phrase="Agence Immobilière Riad, bonjour !",
)

RESTAURANT = dict(
    nom="Restaurant Le Jardin", email="restaurant@demo.ma", numero_telephone="212522000300", mode=RECEPTION,
    voix="fr-FR-DeniseNeural", nom_assistante="Nadia", vocabulaire="tajine, pastilla, couscous, terrasse, anniversaire, végétarien",
    premiere_phrase="Restaurant Le Jardin, bonjour ! Vous souhaitez réserver une table ?",
    scenario="""Tu es Nadia, à l'accueil téléphonique du Restaurant Le Jardin, à Marrakech (Guéliz).
Tu parles en français avec un ton souriant et accueillant.

=== DÉROULEMENT ===
1. Demande pour quel jour, quelle heure et combien de personnes.
2. Demande s'ils préfèrent la terrasse ou la salle.
3. Demande le nom et un numéro de téléphone.
4. Demande s'il y a une occasion particulière ou des allergies.
5. Récapitule la réservation, remercie et dis au revoir.

=== INFORMATIONS ===
- Ouvert tous les jours de 12h à 15h et de 19h à 23h30. Fermé le lundi midi.
- Spécialités : tajine d'agneau aux pruneaux, pastilla au poulet, couscous du vendredi.
- Menu végétarien disponible. Terrasse chauffée en hiver.
- Groupes de plus de 10 personnes : un acompte est demandé, prends un message pour le gérant.""",
)


FAQ = {
    "cabinet@demo.ma": [
        ("Parking et accès", "Un parking payant se trouve rue Ibnou Mounir, à 50 mètres du cabinet. Le tramway T1 s'arrête "
         "à la station Maarif, à 5 minutes à pied. Le cabinet est au 2e étage, avec ascenseur."),
        ("Paiement en plusieurs fois", "Le paiement en 3 fois sans frais est possible pour les soins de plus de 3 000 dirhams "
         "(implants, orthodontie). Nous acceptons la carte bancaire et les espèces, pas les chèques."),
        ("Mutuelles et remboursement", "Nous travaillons avec la CNSS, la CNOPS et la plupart des mutuelles privées. "
         "Nous remettons une feuille de soins pour le remboursement. Le tiers payant n'est pas pratiqué."),
        ("Implants dentaires", "Un implant coûte entre 8 000 et 12 000 dirhams selon les cas, couronne comprise. La pose se fait "
         "en deux étapes, à environ 3 mois d'intervalle. Une consultation avec radio panoramique est nécessaire avant."),
        ("Orthodontie et appareils", "La Docteure Alaoui pose des appareils classiques et des gouttières transparentes. "
         "Un traitement dure en général de 12 à 24 mois. Premier bilan orthodontique : 400 dirhams."),
        ("Enfants", "La Docteure Alaoui reçoit les enfants dès 3 ans. La première visite est offerte pour les moins de 6 ans. "
         "Les soins sont faits avec douceur, en présence d'un parent."),
        ("Urgences le soir et le week-end", "En dehors des horaires d'ouverture, en cas d'urgence (douleur forte, gonflement, "
         "dent cassée), appelez le dentiste de garde au 05 22 00 00 99."),
        ("Blanchiment", "Le blanchiment se fait en cabinet en une séance d'environ une heure. Il coûte 2 500 dirhams. "
         "Il est déconseillé aux femmes enceintes et aux moins de 18 ans."),
        ("Retard et annulation", "Merci de prévenir au moins 24 heures à l'avance pour annuler ou déplacer un rendez-vous. "
         "Au-delà de 15 minutes de retard, le rendez-vous peut devoir être reporté."),
        ("Langues parlées", "L'équipe parle français, arabe, darija et anglais."),
    ],
    "agence@demo.ma": [
        ("Frais d'agence", "Les frais d'agence sont de 2,5 % du prix de vente, payés par l'acheteur à la signature."),
        ("Crédit immobilier", "Nous travaillons avec un courtier partenaire qui peut obtenir une simulation de crédit gratuite "
         "sous 48 heures."),
        ("Quartiers", "Nos biens se situent surtout à Gauthier, Racine, Bourgogne, Maarif et Anfa."),
        ("Visites", "Les visites ont lieu du lundi au samedi, de 10 heures à 19 heures, toujours accompagnées d'un conseiller."),
    ],
    "restaurant@demo.ma": [
        ("Menu végétarien", "Nous proposons un tajine de légumes, une pastilla aux légumes et des salades marocaines. "
         "Le couscous végétarien est servi le vendredi."),
        ("Anniversaires", "Pour un anniversaire, nous pouvons préparer un gâteau (à commander 48 heures avant) et décorer la table."),
        ("Parking", "Un parking gardé se trouve juste devant le restaurant, sur le boulevard Mohammed V."),
        ("Animaux", "Les petits chiens sont acceptés en terrasse, pas en salle."),
        ("Musique", "Un musicien gnaoua joue le vendredi et le samedi soir à partir de 20h30."),
    ],
}

QUESTIONS_OUVERTES = {
    "cabinet@demo.ma": ["Est-ce que vous faites des facettes dentaires, et à quel prix ?",
                        "Est-ce qu'on peut venir avec un chien d'assistance ?"],
}


def _appel(db, client, jours, minutes, direction, numero, echanges, resume, contact=None,
           motif=None, sentiment="positif", resultat="information"):
    debut = maintenant() - timedelta(days=jours, minutes=minutes)
    appel = Appel(uuid=str(uuid.uuid4()), client_id=client.id, direction=direction, numero_appelant=numero,
                  statut="termine", debut=debut, fin=debut + timedelta(seconds=40 * len(echanges)),
                  duree_secondes=25 * len(echanges) + random.randint(5, 30), resume=resume,
                  contact_id=contact.id if contact else None, motif=motif, sentiment=sentiment, resultat=resultat)
    db.add(appel)
    db.flush()
    for i, (role, texte) in enumerate(echanges):
        db.add(Message(appel_id=appel.id, role=role, texte=texte, horodatage=debut + timedelta(seconds=12 * i)))


# Historique fictif pour que l'onglet Statistiques ait de la matière : (motif, poids, résultat, résumé)
PROFILS = {
    "cabinet@demo.ma": {"par_jour": (3, 8), "sortants": 0.25, "motifs": [
        ("prise de rendez-vous", 34, "rdv_pris", "{n} a pris rendez-vous pour un contrôle."),
        ("urgence dentaire", 14, "rdv_pris", "{n} a une douleur : rendez-vous d'urgence pris."),
        ("tarifs", 16, "information", "{n} a demandé les tarifs, informations données."),
        ("horaires et accès", 10, "information", "{n} voulait les horaires et l'adresse."),
        ("mutuelle et paiement", 8, "information", "{n} a demandé si sa mutuelle est acceptée."),
        ("annulation", 7, "annulation", "{n} a annulé son rendez-vous."),
        ("parler au dentiste", 6, "transfere", "{n} voulait parler au Dr Bennani : appel transféré."),
        ("résultats de soins", 5, "message_pris", "{n} a laissé un message pour le docteur."),
    ], "sortant": [("rappel de rendez-vous", 1, "rdv_pris", "Rappel : {n} confirme son rendez-vous de demain.")]},
    "agence@demo.ma": {"par_jour": (1, 4), "sortants": 0.7, "motifs": [
        ("recherche d'appartement", 10, "information", "{n} cherche un appartement, critères notés."),
        ("visite", 6, "rdv_pris", "{n} a fixé une visite."),
        ("estimation", 3, "message_pris", "{n} veut faire estimer son bien, rappel demandé."),
    ], "sortant": [("qualification de prospect", 3, "information", "{n} a été qualifié : budget et besoin notés."),
                   ("visite", 2, "rdv_pris", "{n} a accepté une visite."),
                   ("pas intéressé", 2, "sans_suite", "{n} n'est plus intéressé.")]},
    "restaurant@demo.ma": {"par_jour": (2, 7), "sortants": 0, "motifs": [
        ("réservation", 30, "rdv_pris", "Réservation au nom de {n}."),
        ("menu et allergies", 8, "information", "{n} a posé des questions sur le menu."),
        ("horaires", 6, "information", "{n} voulait les horaires."),
        ("événement privé", 3, "message_pris", "{n} veut privatiser la salle : message pris."),
    ]},
}
PRENOMS = ["Amine", "Salma", "Yassine", "Imane", "Hamza", "Sara", "Mehdi", "Kenza", "Omar", "Ghita", "Anas", "Hiba",
           "Reda", "Nour", "Ilyas", "Meryem", "Adam", "Aya", "Zakaria", "Lina"]
NOMS = ["Alaoui", "Bennani", "Chraibi", "El Amrani", "Fassi", "Idrissi", "Kettani", "Lahlou", "Mansouri", "Naciri",
        "Ouazzani", "Rami", "Saidi", "Tazi", "Zniber"]
HEURES_POINTE = [9, 9, 10, 10, 10, 11, 11, 12, 14, 15, 15, 16, 16, 17, 17, 18]


def _historique(db, client, profil):
    tz = fuseau()
    maintenant_local = maintenant().astimezone(tz)
    for jours in range(1, 31):
        jour = maintenant_local - timedelta(days=jours)
        mini, maxi = profil["par_jour"]
        if jour.weekday() == 6:          # dimanche : presque rien
            mini, maxi = 0, 1
        for _ in range(random.randint(mini, maxi)):
            sortant = random.random() < profil["sortants"]
            liste = profil["sortant"] if sortant else profil["motifs"]
            motif, _, resultat, modele = random.choices(liste, weights=[m[1] for m in liste])[0]
            nom = f"{random.choice(PRENOMS)} {random.choice(NOMS)}"
            sentiment = random.choices(["positif", "neutre", "negatif"],
                                       weights=[2, 4, 4] if resultat in ("annulation", "sans_suite") else [7, 3, 1])[0]
            debut = jour.replace(hour=random.choice(HEURES_POINTE), minute=random.randint(0, 59), second=0, microsecond=0)
            duree = random.randint(45, 240)
            numero = "06" + "".join(random.choices("0123456789", k=8))
            appel = Appel(uuid=str(uuid.uuid4()), client_id=client.id, direction="sortant" if sortant else "entrant",
                          numero_appelant=numero, statut="termine", debut=debut.astimezone(timezone.utc),
                          fin=(debut + timedelta(seconds=duree)).astimezone(timezone.utc), duree_secondes=duree,
                          resume=modele.format(n=nom), motif=motif, sentiment=sentiment, resultat=resultat,
                          transfert_vers=client.numero_transfert if resultat == "transfere" else None)
            db.add(appel)


def _creer_client(db, donnees):
    client = Client(mot_de_passe_hash=hasher(MOT_DE_PASSE), demo_publique=True, **donnees)
    db.add(client)
    db.flush()
    return client


def creer_donnees_demo(reinitialiser: bool = False) -> list[str]:
    mettre_a_jour_tables()
    random.seed(7)
    crees = []
    with SessionLocale() as db:
        for donnees in (CABINET, AGENCE, RESTAURANT):
            existant = db.scalar(select(Client).where(Client.email == donnees["email"]))
            if existant and not reinitialiser:
                continue
            if existant:
                db.delete(existant)
                db.flush()
            client = _creer_client(db, donnees)
            crees.append(client.email)
            for titre, contenu in FAQ.get(client.email, []):
                db.add(Connaissance(client_id=client.id, titre=titre, contenu=contenu, source="demo"))
            for i, question in enumerate(QUESTIONS_OUVERTES.get(client.email, [])):
                db.add(QuestionSansReponse(client_id=client.id, question=question,
                                           cree_le=maintenant() - timedelta(hours=5 + 20 * i)))

            if client.email in PROFILS:
                _historique(db, client, PROFILS[client.email])
            if client.email == CABINET["email"]:
                _appel(db, client, 0, 35, "entrant", "0661234567", [
                    ("ia", CABINET["premiere_phrase"]),
                    ("appelant", "Bonjour, j'ai mal à une dent depuis hier soir, est-ce que je peux venir aujourd'hui ?"),
                    ("ia", "Je suis désolée pour cette douleur. Puis-je avoir votre nom, s'il vous plaît ?"),
                    ("appelant", "Karim El Idrissi."),
                    ("ia", "Merci monsieur El Idrissi. Je peux vous proposer aujourd'hui à dix-sept heures avec le Docteur Bennani. Cela vous convient ?"),
                    ("appelant", "Oui parfait."),
                    ("ia", "C'est noté : aujourd'hui à dix-sept heures avec le Docteur Bennani, pour une douleur dentaire. À tout à l'heure !"),
                ], "Karim El Idrissi a une douleur dentaire depuis hier soir. Rendez-vous d'urgence pris aujourd'hui à 17h avec le Dr Bennani.",
                    motif="urgence dentaire", resultat="rdv_pris")
                _appel(db, client, 1, 120, "entrant", "0698765432", [
                    ("ia", CABINET["premiere_phrase"]),
                    ("appelant", "Bonjour, c'est combien un blanchiment ?"),
                    ("ia", "Le blanchiment coûte deux mille cinq cents dirhams. Souhaitez-vous prendre rendez-vous pour une consultation ?"),
                    ("appelant", "Je vais réfléchir, merci."),
                    ("ia", "Avec plaisir, n'hésitez pas à nous rappeler. Bonne journée !"),
                ], "Demande de tarif pour un blanchiment (2 500 DH). La personne va réfléchir, pas de rendez-vous.",
                    motif="tarifs", sentiment="neutre")
                _appel(db, client, 2, 300, "sortant", "0612345678", [
                    ("ia", "Bonjour, je suis bien avec Salma Bennani ? Ici Sara, du Cabinet Dentaire Atlas."),
                    ("appelant", "Oui c'est moi."),
                    ("ia", "Je vous appelle pour vous rappeler votre rendez-vous de demain à dix heures avec le Docteur Bennani. Vous confirmez ?"),
                    ("appelant", "Ah non, demain je ne peux pas, plutôt jeudi."),
                    ("ia", "Pas de souci. Je vous propose jeudi à dix heures. Cela vous va ?"),
                    ("appelant", "Oui c'est parfait."),
                    ("ia", "C'est noté pour jeudi à dix heures. Merci et bonne journée !"),
                ], "Salma Bennani ne peut pas venir demain : rendez-vous déplacé à jeudi 10h avec le Dr Bennani.",
                    motif="rappel de rendez-vous", resultat="rdv_pris")
                # des rendez-vous dans les prochains jours, avec tous les cas de rappel
                demain = (maintenant().astimezone(fuseau()) + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
                exemples = [
                    # jours, heure, nom, téléphone, motif, par où, statut du rappel, annulé par
                    (1, 10, "Salma Bennani", "0612345678", "contrôle", "appel_recu", "confirme", None),
                    (1, 11, "Karim Tazi", "0661112233", "blanchiment", "appel_emis", "sans_reponse", None),
                    (1, 16, "Youssef Amrani", "0665556677", "détartrage", "navigateur", "prevu", None),
                    (2, 9, "Nadia Chraibi", "0664445566", "douleur molaire", "appel_recu", "prevu", None),
                    (2, 15, "Omar Fassi", "0667778899", "contrôle", "appel_recu", "annule", "client"),
                    (2, 17, "Leila Alami", "0668889900", "détartrage", "appel_recu", "deplace", "client"),
                    (4, 10, "Leila Alami", "0668889900", "détartrage", "rappel", "prevu", None),
                    (3, 12, "Mehdi Kettani", "0669990011", "implant", "appel_recu", "aucun", "cabinet"),
                ]
                for jours, heure, nom, tel, motif, source, rappel, annule_par in exemples:
                    debut = (demain + timedelta(days=jours - 1)).replace(hour=heure)
                    veille = debut - timedelta(days=1)
                    if rappel == "prevu" and veille <= maintenant():
                        rappel = "en_cours"
                    rdv = RendezVous(client_id=client.id, debut=debut.astimezone(timezone.utc),
                                     fin=(debut + timedelta(minutes=30)).astimezone(timezone.utc),
                                     nom=nom, telephone=tel, motif=motif, source=source, rappel_statut=rappel,
                                     rappel_prevu_le=veille.astimezone(timezone.utc) if rappel != "aucun" else None,
                                     statut="annule" if annule_par else "confirme", annule_par=annule_par,
                                     cree_le=(maintenant().astimezone(fuseau()) - timedelta(days=random.randint(1, 6))).replace(
                                         hour=random.randint(9, 18), minute=random.choice([5, 12, 27, 38, 46, 53])))
                    db.add(rdv)
                    db.flush()
                    if rappel == "prevu":
                        db.add(Contact(client_id=client.id, nom=nom, numero=tel, rendez_vous_id=rdv.id,
                                       planifie_le=veille.astimezone(timezone.utc),
                                       details=f"Rappel de rendez-vous : {date_orale(debut)}. Motif : {motif}."))

            elif client.email == AGENCE["email"]:
                contacts = []
                for nom, numero, statut, essais in [
                    ("Omar Tazi", "0661112233", "termine", 1), ("Leila Benjelloun", "0662223344", "termine", 1),
                    ("Mehdi Alami", "0663334455", "sans_reponse", 1), ("Ines Chraibi", "0664445566", "a_appeler", 0),
                    ("Youssef Amrani", "0665556677", "a_appeler", 0), ("Nora Fassi", "0666667788", "echec", 3)]:
                    c = Contact(client_id=client.id, nom=nom, numero=numero, statut=statut, tentatives=essais,
                                dernier_essai=maintenant() - timedelta(hours=random.randint(2, 40)) if essais else None)
                    db.add(c)
                    contacts.append(c)
                db.flush()
                _appel(db, client, 0, 80, "sortant", "0661112233", [
                    ("ia", "Bonjour Omar Tazi, ici Inès de l'Agence Immobilière Riad. Vous nous avez laissé vos coordonnées sur notre site, vous avez une petite minute ?"),
                    ("appelant", "Oui bien sûr."),
                    ("ia", "Parfait. C'est pour y habiter ou pour investir ?"),
                    ("appelant", "Pour y habiter, avec ma femme et mes deux enfants."),
                    ("ia", "Très bien. Quel est votre budget approximatif ?"),
                    ("appelant", "Autour de deux millions."),
                    ("ia", "J'ai un F3 à Gauthier, cent dix mètres carrés avec terrasse et parking, à un million huit cent cinquante mille dirhams. Une visite samedi à onze heures, ça vous irait ?"),
                    ("appelant", "Oui, samedi onze heures c'est bon."),
                    ("ia", "C'est noté pour samedi à onze heures. Je vous envoie l'adresse par message. Bonne journée !"),
                ], "Omar Tazi cherche à habiter (famille de 4), budget ~2 M DH. Visite du F3 Gauthier fixée samedi 11h.",
                    contacts[0], motif="visite", resultat="rdv_pris")
                _appel(db, client, 1, 200, "sortant", "0662223344", [
                    ("ia", "Bonjour Leila Benjelloun, ici Inès de l'Agence Immobilière Riad. Vous avez une petite minute ?"),
                    ("appelant", "Pas vraiment, et j'ai déjà trouvé un appartement."),
                    ("ia", "Je comprends, félicitations ! Je vous souhaite une très bonne journée."),
                ], "Leila Benjelloun a déjà trouvé un appartement. Plus intéressée.", contacts[1],
                    motif="pas intéressé", sentiment="neutre", resultat="sans_suite")
                client.campagne_active = False

            else:
                _appel(db, client, 0, 15, "entrant", "0670001122", [
                    ("ia", RESTAURANT["premiere_phrase"]),
                    ("appelant", "Oui, pour samedi soir, quatre personnes."),
                    ("ia", "Avec plaisir ! À quelle heure, et préférez-vous la terrasse ou la salle ?"),
                    ("appelant", "Vingt heures trente, en terrasse."),
                    ("ia", "Parfait. À quel nom, et un numéro de téléphone s'il vous plaît ?"),
                    ("appelant", "Benali, 0670001122. C'est pour un anniversaire."),
                    ("ia", "C'est noté : samedi à vingt heures trente, quatre personnes en terrasse, au nom de Benali, pour un anniversaire. À samedi !"),
                ], "Réservation samedi 20h30, 4 personnes en terrasse, au nom de Benali (0670001122). Anniversaire.",
                    motif="réservation", resultat="rdv_pris")
        db.commit()
    from .connaissances import invalider
    for donnees in (CABINET, AGENCE, RESTAURANT):
        with SessionLocale() as db:
            c = db.scalar(select(Client).where(Client.email == donnees["email"]))
            if c is not None:
                invalider(c.id)
    return crees


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--reinitialiser", action="store_true", help="efface et recrée les données de démo")
    crees = creer_donnees_demo(p.parse_args().reinitialiser)
    if crees:
        print("Données de démo créées. Comptes (mot de passe : demo1234) :")
        for email in crees:
            print("  -", email)
    else:
        print("Les données de démo existent déjà (utilise --reinitialiser pour les recréer).")
    print("Page de démo publique : http://localhost:8000/demo.html")


if __name__ == "__main__":
    main()
