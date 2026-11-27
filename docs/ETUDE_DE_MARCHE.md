# Étude de marché : assistantes téléphoniques IA (2026)

## 1. Un marché en très forte croissance

- Grand View Research estime le marché mondial des agents vocaux IA à environ 2,5 milliards de dollars en 2025
  et 3,5 milliards en 2026. Il prévoit 35 milliards en 2033, soit environ 39 % de croissance par an.
- Le problème de départ est massif. Sur 70 millions d'appels analysés par Invoca, 44 % n'ont pas abouti.
  Selon Quo, seuls 31 % des appels manqués sont rappelés dans les 48 heures.
- Pour une petite entreprise, la vraie comparaison n'est pas « IA contre bonne secrétaire ».
  C'est « IA contre messagerie vocale ».

## 2. Ce qui existe déjà

### Réceptionnistes IA « clé en main » (surtout États-Unis)

Prix publiés pour environ 150 appels de 3 minutes par mois :

| Produit | Prix | Remarque |
|---|---|---|
| Goodcall | ~79 $/mois | prix par agent |
| Rosie | à partir de 49 $/mois (250 min) | prise de rendez-vous |
| My AI Front Desk | 99 $/mois (200 min), puis 0,25 $/min | voix, SMS, CRM |
| Smith.ai (IA) | ~270 $/mois | humains disponibles en renfort |
| Réceptionnistes humains (Smith.ai, Ruby) | 1 400 à 1 700 $/mois | |

Leurs limites pour le Maroc :
- ils sont pensés pour l'anglais et prix en dollars ;
- aucun ne parle darija ;
- ils sont souvent limités aux appels entrants.

### Plateformes pour développeurs

Vapi, Retell AI, Bland AI, Synthflow et ElevenLabs Agents se paient à la minute :
- Retell : 0,07 à 0,31 $/min ;
- Bland : 0,14 $/min ;
- pour 1 000 minutes par mois : environ 40 $ (Vapi, composants les moins chers) à 140 $ (Bland).

Ce sont des briques à assembler, pas un produit prêt pour un cabinet ou un restaurant.

### Au Maroc

| Acteur | Ce qu'il fait |
|---|---|
| **Sawt IA** (Sensei Prod) | Assistant vocal qui comprend la darija, pour les grandes entreprises |
| **ToumAI** | IA vocale en darija pour les banques et les opérateurs télécoms |
| **AFDAL** | Agent vocal en darija pour le crédit immobilier (banques) |
| **AuraVoice One** | Agents en darija : confirmation de commandes, appels entrants et sortants |
| **YouCan Confirm** | Service de confirmation de commandes pour les e-commerçants |
| Applications Shopify (WhatsApp) | Confirmation de commandes par message, environ 5 à 25 $/mois |

## 3. Le besoin spécifique du Maroc : le paiement à la livraison

- 80 à 90 % des paiements e-commerce au Maroc se font à la livraison. Le paiement en ligne reste sous 10 %.
- 20 à 40 % des colis sont refusés à la porte. Le commerçant paie alors deux fois la livraison,
  son stock est immobilisé et sa trésorerie est bloquée.
- Un appel de confirmation avant l'envoi réduit les retours de 20 à 30 %.
  Aujourd'hui, ces appels sont surtout faits à la main par des centres d'appels.

## 4. L'opportunité : ce qui manque

| Besoin | Outils américains | Acteurs marocains | **Ce projet** |
|---|---|---|---|
| Darija + français + anglais dans le même appel | ✗ | ✓ | ✓ |
| Petites entreprises (cabinet, restaurant, boutique) | ✓ | rarement (plutôt banques et télécoms) | ✓ |
| Appels reçus **et** émis (confirmations, rappels) | partiel | partiel | ✓ |
| Prise de rendez-vous avec Google Agenda + rappel la veille | ✓ | ? | ✓ |
| Se nourrit du site web de l'entreprise | rare | ? | ✓ |
| Valeur générée affichée en dirhams | ✗ | ? | ✓ |
| Coût de fonctionnement | à la minute (dollars) | sur devis | **quasi nul** (moteurs gratuits) |
| Code ouvert, hébergeable chez soi | ✗ | ✗ | ✓ |

## 5. Les fonctions innovantes ajoutées suite à cette étude

1. **Multilingue darija / français / anglais.**
   - La langue est détectée à chaque phrase et l'assistante répond dans la même.
   - Elle change de voix toute seule (Mouna ou Jamal, voix marocaines).
   - Elle peut mélanger darija et français, comme on parle au Maroc.
2. **Confirmation de commandes e-commerce.**
   - On importe les commandes avec leurs détails, puis l'assistante appelle chaque client.
   - Chaque contact reçoit un résultat : confirmée, modifiée, annulée (avec la raison) ou à rappeler.
   - Les statistiques chiffrent les colis refusés évités.
3. **« Apprendre de mon site ».** L'assistante lit le site de l'entreprise (tarifs, services, contact, FAQ)
   et s'en sert pour répondre. La mise en place passe de quelques heures à quelques minutes.
4. **Valeur générée en dirhams.** L'assistante calcule :
   - les appels pris pendant la fermeture ;
   - les heures de téléphone économisées ;
   - le chiffre d'affaires obtenu ;
   - les coûts évités.
   Ce sont les arguments pour vendre l'abonnement.
5. **Suivi des appels en direct** dans le tableau de bord.
6. **Modèles de scénarios par métier** (cabinet, restaurant, agence, salon, garage, e-commerce, relance, satisfaction)
   pour démarrer en un clic.
7. **Installation et lancement en un double-clic** (`installer.bat`, `lancer.bat`, `mettre_en_ligne.bat`).

## 6. Proposition de prix (hypothèse à tester)

| Offre | Pour qui | Proposition |
|---|---|---|
| Essai | tout le monde | 14 jours gratuits, 100 minutes |
| Essentiel | cabinet, restaurant, salon | 299 DH/mois : appels reçus, rendez-vous, FAQ |
| Pro | e-commerce, agence | 699 DH/mois : + appels émis (confirmations, relances), darija |
| Sur mesure | plusieurs sites, gros volume | sur devis |

À comparer :
- un salaire de secrétaire à temps plein ;
- les outils américains, entre 80 et 270 $ par mois.

Le coût d'une ligne téléphonique (opérateur SIP) est à ajouter et à vérifier auprès des opérateurs.

## 7. Risques et limites

- **Darija :** la reconnaissance vocale de la darija est moins précise que celle du français.
  À tester avec de vrais appels avant de vendre, et à améliorer si besoin avec un modèle spécialisé.
- **Services gratuits :** Groq a des limites par jour, et les voix Edge passent par un service non officiel.
  Pour des clients payants, il faut prévoir des offres payantes.
- **Réglementation :**
  - données personnelles et enregistrement des appels : loi 09-08 et CNDP ;
  - téléphonie : ANRT ;
  - prévenir l'interlocuteur qu'il parle à une IA. L'assistante le dit si on le lui demande.
- **Concurrence locale :** des acteurs bien financés existent. La différence se fait sur les petites entreprises,
  le prix et la mise en place en quelques minutes.

## Sources

- [Grand View Research, AI Voice Agents Market](https://grandviewresearch.com/industry-analysis/ai-voice-agents-market-report)
- [eesel, AI phone receptionist (coûts comparés)](https://www.eesel.ai/blog/ai-phone-receptionist)
- [Allo, comparatif des réceptionnistes IA](https://www.withallo.com/alternative/ai-receptionist)
- [Retell AI, comparatif des prix](https://www.retellai.com/sv/learn/voice-ai-platform-pricing-compared-what-you-are-actually-paying-for)
- [Gravity, coût pour 1 000 minutes](https://gravity.fast/blog/ai-voice-agent/)
- [Morph, latences annoncées](https://www.morphllm.com/best-ai-voice-agent-platforms)
- [JustCall, statistiques d'appels manqués (Invoca)](https://justcall.io/fr/blog/statistiques-appels-manques.html)
- [JustCall, taux de rappel (Quo)](https://justcall.io/fr/blog/statistiques-messagerie-vocale.html)
- [Le Matin, Sawt IA](https://lematin.ma/economie/sawt-ia-lassistant-vocal-marocain-en-darija-et-ia/316133)
- [Médias24, AFDAL](https://medias24.com/2026/05/08/afdal-lance-un-agent-ia-vocal-dedie-au-credit-immobilier-et-cible-lautomatisation-du-parcours-emprunteur-1673293/)
- [Product Hunt, AuraVoice One](https://www.producthunt.com/products/auravoice-one/makers)
- [Le Matin, le Maroc et Mistral et la darija](https://lematin.ma/hi-tech/le-maroc-et-mistral-developpent-des-outils-dia-en-darija/367585/amp)
- [Egio Digital, 80 à 90 % de paiement à la livraison](https://www.egiodigital.com/publications/tag/data/)
- [Le Matin, taux de refus de 20 à 40 %](https://lematin.ma/societe/e-commerce-le-maroc-peut-il-creer-son-propre-paypal/346218/amp)
- [Le360, paiement en ligne sous 10 %](https://fr.le360.ma/economie/e-commerce-marocain-pourquoi-le-paiement-a-la-livraison-resiste_GI6D4MDOZVBLZNGSR7A5Q67B3M/)
- [eGrow, appels de confirmation et retours](https://www.egrow.com/en/blog/cod-confirmation-call-scripts-automation-2026)
- [YouCan Confirm](https://youcan.shop/en/help/blog/confirm)
