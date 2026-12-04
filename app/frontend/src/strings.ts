/**
 * Every piece of UI text, in one place.
 *
 * The corpus and the answers are in French (CLAUDE.md); the interface follows. Keeping the
 * strings here means a translation is one file, and it means no sentence is hidden in a
 * component where a reviewer would not find it.
 */
export const FR = {
  appName: "Assistant CGI 2026",
  tagline: "Code général des impôts – Maroc, édition 2026",
  disclaimer:
    "Aide à la lecture du Code général des impôts 2026. Ne constitue pas un conseil juridique ou fiscal.",

  // sidebar
  newConversation: "Nouvelle conversation",
  conversations: "Conversations",
  noConversation: "Aucune conversation pour l’instant.",
  rename: "Renommer",
  renamePrompt: "Nouveau titre de la conversation",
  delete: "Supprimer",
  deleteConfirm: "Supprimer définitivement cette conversation ?",
  messageCount: (n: number) => `${n} message${n > 1 ? "s" : ""}`,

  // composer
  placeholder: "Posez une question sur le CGI 2026 (ex. : taux de l’impôt sur les sociétés)",
  send: "Envoyer",
  sending: "Envoi…",
  stop: "Interrompre",
  composerHint: "Entrée pour envoyer · Maj+Entrée pour un retour à la ligne",
  directAccess: (label: string) => `Afficher ${label}`,
  directAccessHint: "Accès direct : l’article est affiché sans passer par le modèle.",

  // conversation
  you: "Vous",
  assistant: "Assistant",
  emptyTitle: "Posez votre première question",
  emptyBody:
    "Les réponses sont construites uniquement à partir du texte du CGI 2026. Chaque affirmation est accompagnée de l’extrait qui la justifie.",
  examples: [
    "Quel est le taux de l’impôt sur les sociétés ?",
    "Que dit l’article 6 bis ?",
    "Quelles sont les obligations d’un auto-entrepreneur ?",
    "Quel cours de change du dollar retenir pour 2020 ?",
  ],

  // states
  stageRetrieval: "Recherche dans le code…",
  stageGeneration: "Rédaction de la réponse…",
  stageVerification: "Vérification des citations…",
  stageRepair: "Correction d’une citation non vérifiée…",
  stageDirect: "Lecture directe de l’article…",
  stageRefusal: "Aucun fondement textuel trouvé…",
  provisional: "Brouillon en cours – non vérifié",
  provisionalHelp:
    "Ce texte arrive au fil de la génération. Il n’est pas encore vérifié et sera remplacé par la réponse vérifiée.",
  refused: "Réponse refusée",
  refusedHelp:
    "L’assistant refuse de répondre lorsqu’aucun extrait du CGI ne fonde la réponse. C’est le comportement attendu.",
  articleNotFound: "Article introuvable",
  loading: "Chargement…",
  error: "Erreur",
  errorNetwork: "Le serveur n’a pas répondu. Vérifiez que l’API est démarrée.",
  retry: "Réessayer",
  limits: "Limites de cette réponse",
  sourcesUsed: "Sources utilisées",
  repealedWarning: (chips: string) =>
    `Attention : ${chips} ${chips.includes(",") ? "sont abrogés" : "est abrogé"}. Le texte est conservé pour information.`,

  // answer actions
  copy: "Copier la réponse",
  copied: "Copié",
  helpful: "Réponse utile",
  notHelpful: "Réponse à corriger",
  feedbackComment: "Commentaire (facultatif)",
  feedbackSent: "Merci, votre retour est enregistré.",
  feedbackSend: "Envoyer le retour",
  feedbackCancel: "Annuler",

  // source panel
  sourcePanel: "Source",
  closePanel: "Fermer le panneau",
  statusInForce: "en vigueur",
  statusRepealed: "abrogé",
  page: (n: number | null) => (n == null ? "page inconnue" : `page ${n}`),
  printedPage: (n: number | null) => (n == null ? "" : `page imprimée ${n}`),
  hierarchy: "Emplacement dans le code",
  citedExtract: "Extrait cité",
  extractInTitle: "Cet extrait provient de l’intitulé de l’article.",
  extractInNote: "Cet extrait provient d’une note de bas de page de l’article.",
  fullText: "Texte intégral",
  notes: "Notes de bas de page",
  tables: "Tableaux",
  crossReferences: "Renvois",
  noText: "Cet article ne contient pas de texte (abrogé ou renvoi).",
  openArticle: "Ouvrir l’article",
  taxes: "Impôts concernés",

  // health
  offline: "API injoignable",
  modelUnavailable:
    "Le modèle de langue n’est pas configuré côté serveur : la consultation des articles reste disponible.",
} as const;

export type Strings = typeof FR;
