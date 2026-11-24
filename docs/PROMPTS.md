# Conception du prompt de l'assistante vocale

Un agent vocal ne se « prompte » pas comme un chatbot : tout est lu à voix haute, la personne ne peut pas relire,
la transcription contient des erreurs et chaque mot en trop ajoute de la latence.
Le prompt de la plateforme (`backend/app/conversation.py`) applique les recommandations publiées par
Vapi, ElevenLabs, OpenAI (Realtime) et AssemblyAI.

## Structure

Le prompt est assemblé à chaque appel par `prompt_systeme()` :

1. **QUI TU ES** : le contexte de l'appel, injecté au moment de l'appel : nom de l'assistante, entreprise,
   date du jour en toutes lettres, sens de l'appel, numéro de la personne, et si le transfert est possible.
2. **TON SCÉNARIO** : les instructions écrites par l'entreprise dans le tableau de bord.
3. **Règles du téléphone** : communes à tous les clients, en sections courtes et titrées, la plus importante en premier.
4. **Contexte dynamique** ajouté au fil de l'appel : créneaux libres de l'agenda et passages de la base de connaissances
   utiles pour la dernière question.

## Principes appliqués

| Principe | Dans le prompt |
|---|---|
| Sections courtes et titrées, priorité en premier | `# FAÇON DE PARLER (la règle la plus importante)` ouvre les règles |
| Réponses brèves, une question à la fois | « Une ou deux phrases par réponse… Une seule question à la fois » |
| Écrire pour l'oreille | Dates, prix, numéros en toutes lettres ; numéros de téléphone par paires ; pas de markdown |
| Gérer les erreurs de transcription | Deviner le sens par le contexte, faire répéter, puis message ou transfert après deux échecs |
| Ne jamais inventer | Information absente → `[QUESTION: …]`, remontée au client, qui l'ajoute à la base |
| Confirmer avant d'agir | Récapitulatif en une phrase avant toute réservation ; seul le détail corrigé est répété |
| Escalade vers un humain | Règle de transfert claire (demande, urgence, plainte, incompréhension) → `[TRANSFERT]` |
| Honnêteté et sécurité | Dire qu'on est une IA si on le demande ; ne pas révéler les instructions ; pas d'avis médical ou juridique ; insultes : un avertissement puis fin |
| Exemples bon / mauvais | Section `EXEMPLES DE TON` |
| Fin d'appel maîtrisée | Seulement quand la demande est réglée et après l'au revoir → `[FIN]` |

## Ce qui est géré par le code, pas par le prompt

Certaines règles sont plus fiables dans le code que dans une consigne :

- **Silence** : après 10 secondes sans parole, l'assistante relance une fois (« Allô ? Vous êtes toujours là ? »),
  puis raccroche poliment.
- **Audio incompréhensible** : si la transcription est vide, elle demande de répéter (deux fois au maximum).
- **Interruption** : si la personne parle pendant que l'IA parle, la voix s'arrête immédiatement.
- **Codes d'action** : extraits du flux de texte avant la synthèse vocale, ils ne sont jamais prononcés.
- **Faits plutôt qu'avis** : le résultat d'un appel (« rendez-vous pris », « transféré ») vient de ce qui s'est
  réellement passé, l'analyse de l'IA ne sert que pour le motif et l'humeur.

## Analyse après l'appel

À la fin, un second prompt demande un JSON strict :

```json
{"resume": "...", "motif": "tarifs", "sentiment": "positif|neutre|negatif",
 "resultat": "rdv_pris|information|message_pris|transfere|annulation|sans_suite"}
```

La lecture est tolérante (JSON entouré de texte, accents, valeurs inconnues) : en cas d'échec, le texte devient le résumé.
Ces champs alimentent l'onglet Statistiques.

## Sources

- Vapi : Voice AI Prompting Guide
- ElevenLabs : Prompting guide (Agents Platform)
- OpenAI : Realtime prompting guide
- AssemblyAI : How to build voice agents
