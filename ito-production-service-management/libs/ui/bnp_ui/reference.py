"""The reference page of the kit: one self-contained HTML file, built from tokens.css, components.css, theme.js,
the examples and CHANGELOG.md.

It is built, never written by hand, so it cannot drift from what the applications show; it is itself drawn with the
kit, light or dark as the reader chooses. IA Project Hub copies it into its Design system tab.
python -m bnp_ui.reference <file> writes it.
"""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from bnp_ui import COMPONENTS_CSS, STATIC_DIR, TOKENS_CSS, __version__
from bnp_ui import tokens as kit_tokens
from bnp_ui.audit import DEPRECATED_CLASSES
from bnp_ui.examples import EXAMPLES

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
THEME_JS = STATIC_DIR / "theme.js"
SEASONS_JS = STATIC_DIR / "seasons.js"

COLOUR_GROUPS = ("Marque", "Neutres", "États", "Catégories", "Données", "Vitrine", "Saison")
WHITE = (255, 255, 255)
APPLICATIONS = ("TPRM Platform", "TPRM Platform Proto", "E2E Mapping", "E2E Mapping Proto", "Snow Certif", "Snow Certif Proto", "GovCo")

RULES: List[Tuple[str, str]] = [
    (
        "Une couleur vient toujours de la palette",
        "Jamais un code couleur écrit dans une appli : var(--x) en CSS ; dans un graphique, le script lit la valeur du "
        "jeton. Changer une teinte se fait dans tokens.css, et nulle part ailleurs.",
    ),
    (
        "Une taille vient toujours d'un jeton",
        "Tailles de texte, espacements, arrondis et hauteurs de contrôle se lisent dans les jetons (grille de 4 px). "
        "Aucun texte sous 12 px, pas de libellé en capitales.",
    ),
    (
        "Le vert officiel ne porte jamais de texte",
        "#00915A marque : filet de l'en-tête, aplats, graphiques. Les boutons et les liens utilisent --action (5,4:1).",
    ),
    ("Tout élément interactif a un focus visible", "Anneau de 2 px --focus, décalé de 2 px ; dans un champ, la bordure passe à --action."),
    ("Un état se lit sans la couleur", "Un badge porte un texte et un point, une ligne en alerte un filet, un champ en erreur un message."),
    (
        "Le type d'une colonne décide de son alignement",
        "Texte, code, date et statut à gauche, nombre, écart et actions à droite, oui / non au centre : th[data-type] ou "
        "kit.col(..., type=), recopié sur les cellules. Jamais un chiffre ni un badge centré ; l'unité dans le titre ; rien "
        "sous 12 px dans un tableau. L'audit le vérifie (misaligned-column, centered-number, font-under-12).",
    ),
    (
        "Un composant du kit ne se redéfinit pas",
        "Une appli ajoute ses propres classes à côté de celles du kit, elle ne réécrit pas .btn ou .card.",
    ),
    (
        "Un bouton principal par zone",
        "Les autres en secondaire ou en discret, tous de la même hauteur. Un bouton porte un texte, jamais d'icône.",
    ),
    (
        "Un menu, un seul niveau",
        "Un parent de l'en-tête ouvre une liste et ne mène à aucune page. Au-delà de 6 entrées, des groupes titrés. Un "
        "troisième niveau devient une navigation de module.",
    ),
    (
        "La navigation d'un module reste visible",
        "2 à 6 rubriques sur un niveau : barre de module sous l'en-tête. Plus de 6, ou des groupes : menu latéral. Les "
        "onglets sous le titre de page sont réservés aux vues d'un même objet (un fournisseur : Overview, Contracts, "
        "History).",
    ),
    ("Un réglage se lit, puis s'édite", "Lecture d'abord, bouton Edit, puis Cancel / Save dans le pied de la carte."),
    (
        "Pas de texte d'explication",
        "Un écran ne porte pas de phrase qui explique comment s'en servir : le titre, les libellés et les boutons suffisent "
        "(« enlève-moi tout le baratin », 07/10/2026). Un avertissement reste quand une action ne se défait pas.",
    ),
    ("Un seul chemin par action", "Une action se fait à un seul endroit ; pas de lien en double vers la même page."),
    (
        "Créer derrière New, modifier derrière Edit, dans une fenêtre",
        "Jamais un formulaire de création sous un tableau : un bouton New ouvre une fenêtre ; Edit en bout de ligne ouvre "
        "la fenêtre de la ligne, Close en haut, Cancel et Save en bas, Delete en rouge à gauche.",
    ),
    (
        "Ce qui ne se défait pas se confirme dans une fenêtre",
        "data-confirm ouvre la fenêtre du kit (« Warning: this cannot be undone. », « Delete for good »), jamais la boîte du navigateur.",
    ),
    (
        "Un écran qui travaille le montre et ne se clique pas deux fois",
        "Un formulaire envoyé, un lien suivi ou un fragment demandé : theme.js couvre la page d'une fenêtre à roue "
        "(« Working, please wait... »), visible après un instant, et désactive tous les boutons jusqu'à la réponse. "
        'data-busy="..." dit ce qui se passe ; un téléchargement porte data-no-busy.',
    ),
    (
        "Une liste se travaille dans la page",
        "Grille de données : un clic sur le titre d'une colonne trie, son entonnoir la filtre, on la déplace et on "
        "l'élargit en tirant son titre et son bord ; une barre au-dessus (listes au nom de leur colonne, Clear filters "
        "toujours là, Columns à droite), sans compteur de lignes. Le serveur envoie toutes les lignes.",
    ),
    ("Le thème est un choix de l'utilisateur", "Clair ou sombre, dans le menu du badge rond ; un écran ne force jamais un thème."),
    (
        "États et catégories ne se mélangent pas",
        "Succès, alerte, erreur, information disent un état. Les couleurs de catégorie distinguent des sortes d'objets.",
    ),
    ("L'écran tient la hauteur de la fenêtre", "L'en-tête et le pied de page restent en place ; seule la page défile."),
    (
        "Rien ne fait défiler la page de côté",
        "Du téléphone (390 px) au grand écran, la page ne défile jamais de côté. Un tableau trop large défile dans sa "
        "carte (theme.js l'entoure d'une .table-scroll) ; à partir de 1280 px, il tient dans sa carte. Le reste passe à "
        "la ligne : boutons, filtres, sélecteurs, mots longs. Le contrôle du kit avertit d'un nowrap posé sur toutes les "
        "cellules d'un tableau (nowrap-cell ; une cellule courte choisie, date ou montant, garde le sien par sa classe) et "
        "d'une largeur minimale de 400 px ou plus sur un tableau ou ses cellules (wide-min-width). python -m "
        "bnp_ui.responsive ouvre chaque écran de l'appli avec ses données fictives, à 1440, 1280, 1024, 768 et 390 px.",
    ),
    (
        "La vitrine reste au catalogue ouvert à tous",
        "L'en-tête sombre, les tuiles de domaine et les cartes de service servent la page que voient un visiteur ou un "
        "bénéficiaire ; les écrans de travail gardent les tuiles, cartes et tableaux ordinaires.",
    ),
    ("Jamais d'emoji ; écrans en anglais", "Les libellés des applications sont en anglais ; la documentation reste en français."),
]

SECTIONS = [
    ("synthese", "Synthèse"),
    ("jetons", "Jetons"),
    ("fondations", "Fondations"),
    ("composants", "Composants"),
    ("menus", "Menus"),
    ("formulaires", "Formulaires"),
    ("tableaux", "Tableaux"),
    ("vitrine", "Vitrine"),
    ("ecran", "Écran type"),
    ("regles", "Règles"),
    ("migration", "Migration"),
    ("historique", "Historique"),
]

_PAGE_CSS = """
.ref-top .appbar-brand { flex-direction: row; align-items: baseline; gap: var(--space-3); }
.ref-top .appbar-name { font-size: var(--fs-16); padding-left: 0; border-left: 0; }
.ref-version { font-size: var(--fs-12); color: var(--text-secondary); white-space: nowrap; }
.ref-wrap { max-width: 1200px; margin: 0 auto; }
.ref-season { background: var(--surface-page); border-radius: var(--radius-md); }

.ref-season-body { padding: var(--space-5); }
.ref-section { scroll-margin-top: var(--space-4); padding-bottom: var(--space-6); }
.ref-section-head { display: flex; justify-content: space-between; align-items: baseline; gap: var(--space-4); flex-wrap: wrap;
  margin: var(--space-2) 0 var(--space-4); }
.ref-h1 { font-size: var(--fs-28); font-weight: var(--fw-bold); color: var(--text-heading); margin: var(--space-4) 0 var(--space-3); }
.ref-h2 { font-size: var(--fs-20); font-weight: var(--fw-bold); color: var(--text-heading); margin: 0; }
.ref-h3 { font-size: var(--fs-16); font-weight: var(--fw-bold); color: var(--text-heading); margin: var(--space-5) 0 var(--space-1); }
.ref-aside { font-size: var(--fs-12); color: var(--text-secondary); }
.ref-lead { font-size: var(--fs-14); color: var(--text-secondary); max-width: 820px; margin: 0 0 var(--space-5); }
.ref-text { color: var(--text-secondary); font-size: var(--fs-13); margin: 0 0 var(--space-3); max-width: 820px; }
.ref-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: var(--space-4); margin-bottom: var(--space-4); }
.ref-card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-md); padding: var(--space-4) var(--space-5); }
.ref-card-kicker { font-size: var(--fs-12); font-weight: var(--fw-semibold); color: var(--action-text); margin: 0 0 var(--space-1); }
.ref-card h3 { margin: 0 0 var(--space-2); font-size: var(--fs-16); }
.ref-card p { margin: 0; font-size: var(--fs-13); color: var(--text-secondary); }
.ref-swatches { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: var(--space-3); }
.ref-swatch { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-md); overflow: hidden; }
.ref-chip { height: var(--space-7); display: flex; align-items: flex-end; padding: var(--space-1) var(--space-3);
  font-size: var(--fs-12); font-weight: var(--fw-semibold); border-bottom: 1px solid var(--border); }
.ref-meta { padding: var(--space-2) var(--space-3) var(--space-3); display: flex; flex-direction: column; gap: calc(var(--space-1) / 2); }
.ref-name { font-family: var(--font-mono); font-size: var(--fs-13); color: var(--text-heading); font-weight: var(--fw-semibold); }
.ref-value { font-family: var(--font-mono); font-size: var(--fs-12); color: var(--text-secondary); }
.ref-usage { font-size: var(--fs-12); color: var(--text); }
.ref-contrast { font-size: var(--fs-12); color: var(--text-muted); }
.ref-fail { color: var(--danger); font-weight: var(--fw-semibold); }
.ref-pair { display: inline-flex; gap: var(--space-1); }
.ref-mini { display: inline-block; width: var(--space-6); height: var(--space-5); border-radius: var(--radius-sm); border: 1px solid var(--border); }
.ref-rows td { vertical-align: middle; }
.ref-bar { display: inline-block; height: var(--space-3); background: var(--action); border-radius: var(--radius-sm); }
.ref-sample-radius { width: var(--space-7); height: var(--space-6); background: var(--action-soft); border: 1px solid var(--action); }
.ref-sample-height { width: var(--space-7); background: var(--action-soft); border: 1px solid var(--action); border-radius: var(--radius-sm); }
.ref-sample-shadow { width: 160px; height: var(--space-7); background: var(--surface); border-radius: var(--radius-md); }
.ref-example { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-md); margin-bottom: var(--space-2); }
.ref-live { padding: var(--space-4) var(--space-5); display: flex; flex-wrap: wrap; gap: var(--space-2); align-items: center; }
.ref-live > .grid, .ref-live > .tiles, .ref-live > .table-card, .ref-live > .card, .ref-live > .alert, .ref-live > .tabs,
.ref-live > .appbar, .ref-live > .ref-screen-page, .ref-live > .filters, .ref-live > .chips, .ref-live > .toolbar,
.ref-live > .showcase, .ref-live > .domain-tiles, .ref-live > .service-cards, .ref-live > .showcase-head,
.ref-live > .carousel, .ref-live > .ref-season { flex: 1 1 100%; }
.ref-live > * { min-width: 0; }
.ref-live > .alert, .ref-live .card, .ref-live > .table-card { margin: 0; }
.ref-live > .appbar { min-width: 0; border: 1px solid var(--border); border-radius: var(--radius-md) var(--radius-md) 0 0; }
.ref-live-screen { padding: 0; gap: 0; background: var(--surface-page); border-radius: var(--radius-md); }
.ref-screen-page { padding: var(--space-5); }
.ref-live:has(details[open]) { position: relative; z-index: 5; }
.appbar-menu.ref-static { position: static; z-index: auto; box-shadow: var(--shadow-1); width: 232px; }
.ref-menu-demo { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-1); }
.ref-menu-parent { display: inline-flex; align-items: center; height: var(--control-h); padding: 0 var(--space-3);
  border-radius: var(--radius-sm); font-weight: var(--fw-semibold); background: var(--action-soft); color: var(--text-heading); }
.ref-module { height: 360px; border: 1px solid var(--border); border-radius: var(--radius-md); overflow: hidden;
  background: var(--surface-page); }
.ref-live > .module-bar { border: 1px solid var(--border); }
.ref-logo { display: inline-flex; align-items: center; justify-content: center; width: var(--space-7); font-size: var(--fs-12);
  color: var(--text-muted); border: 1px dashed var(--border-field); border-radius: var(--radius-sm); }
.ref-logo.appbar-logo-dark, [data-theme="dark"] .ref-logo.appbar-logo-light { display: none; }
[data-theme="dark"] .ref-logo.appbar-logo-dark { display: inline-flex; }
.ref-code { border-top: 1px solid var(--border); padding: var(--space-2) var(--space-5); }
.ref-code summary { cursor: pointer; font-size: var(--fs-12); font-weight: var(--fw-semibold); color: var(--action-text); }
.ref-code pre { margin: var(--space-2) 0; background: var(--surface-page); padding: var(--space-3); font-size: var(--fs-12);
  font-family: var(--font-mono); overflow: auto; white-space: pre; border-radius: var(--radius-sm); }
.ref-rules { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: var(--space-3); }
.ref-rules li { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-md); padding: var(--space-3) var(--space-4); }
.ref-rules strong { display: block; color: var(--text-heading); margin-bottom: var(--space-1); }
.ref-rules span { font-size: var(--fs-13); color: var(--text-secondary); }
.ref-steps { margin: 0; padding-left: var(--space-5); font-size: var(--fs-13); }
.ref-steps li { margin-bottom: var(--space-2); }
.ref-wrap code { font-family: var(--font-mono); font-size: var(--fs-12); background: var(--surface-page); padding: 0 var(--space-1);
  border-radius: var(--radius-sm); }
.ref-history h3 { font-size: var(--fs-14); color: var(--text-heading); margin: var(--space-3) 0 var(--space-1); }
.ref-history ul { margin: 0; padding-left: var(--space-5); font-size: var(--fs-13); }
.ref-apps { display: flex; flex-wrap: wrap; gap: var(--space-2); }
/* Shown inside IA Project Hub: the portal gives its own footer */
.embedded .foot { display: none; }
"""


def _e(text: str) -> str:
    return html.escape(text, quote=True)


def _inline(text: str) -> str:
    """Escape, then `code` spans."""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", _e(text))


def _level(ratio: float, chosen: bool) -> str:
    """WCAG level in words; a failure is shown in red only for the text colour the palette puts on this colour."""
    level = kit_tokens.rating(ratio)
    fail = '<span class="ref-fail">insuffisant</span>' if chosen else "insuffisant"
    return {"fail": fail, "large": "gros texte seulement"}.get(level, level)


def _swatch(token: kit_tokens.Token, text_rgb: Tuple[int, int, int]) -> str:
    """A colour, its name, value and usage, and how readable a white text and a body text are on it."""
    rgb = token.rgb
    note = ""
    ink = "var(--text)"
    if rgb is not None:
        on_white = kit_tokens.contrast(rgb, WHITE)
        on_text = kit_tokens.contrast(rgb, text_rgb)
        white_first = on_white >= on_text
        if white_first:
            ink = "var(--white)"
        note = '<span class="ref-contrast">texte blanc : %.1f:1, %s</span><span class="ref-contrast">texte courant : %.1f:1, %s</span>' % (
            on_white,
            _level(on_white, white_first),
            on_text,
            _level(on_text, not white_first),
        )
    return (
        '<div class="ref-swatch"><div class="ref-chip" style="background: var(%s); color: %s">Aa</div>'
        '<div class="ref-meta"><span class="ref-name">%s</span><span class="ref-value">%s</span>'
        '<span class="ref-usage">%s</span>%s</div></div>' % (token.name, ink, _e(token.name), _e(token.value), _e(token.usage), note)
    )


def _colours(groups: List[kit_tokens.Group]) -> str:
    names = kit_tokens.by_name(groups)
    text_rgb = kit_tokens.hex_to_rgb(kit_tokens.resolve(names["--text"].value, names)) if "--text" in names else (0, 0, 0)
    parts = []
    for group in groups:
        if group.title not in COLOUR_GROUPS or group.dark:
            continue
        cells = "".join(_swatch(t, text_rgb) for t in group.tokens if t.is_colour)
        parts.append(
            '<h3 class="ref-h3">%s</h3><p class="ref-text">%s</p><div class="ref-swatches">%s</div>'
            % (_e(group.title), _e(group.text), cells)
        )
    return "".join(parts)


def _roles(groups: List[kit_tokens.Group]) -> str:
    """The roles, with the colour they take in the light theme and in the dark one."""
    names = kit_tokens.by_name(groups)
    dark = kit_tokens.dark_values(groups)
    group = next((g for g in groups if g.title == "Rôles" and not g.dark), None)
    if group is None:
        return ""
    rows = []
    for token in group.tokens:
        light = kit_tokens.resolve(token.value, names)
        night = dark.get(token.name, light)
        rows.append(
            '<tr><td><span class="ref-name">%s</span></td><td class="ref-value">%s<br>%s</td>'
            '<td><span class="ref-pair"><span class="ref-mini" style="background: %s"></span>'
            '<span class="ref-mini" style="background: %s"></span></span></td><td>%s</td></tr>'
            % (_e(token.name), _e(token.value), _e(light), _e(light), _e(night), _e(token.usage))
        )
    return (
        '<h3 class="ref-h3">Rôles, clair et sombre</h3><p class="ref-text">%s Le mode sombre ne redéfinit que ces '
        "rôles et les états : la seconde pastille montre la valeur sombre.</p>"
        '<div class="table-card"><div class="table-scroll"><table class="table ref-rows"><thead><tr><th>Rôle</th>'
        "<th>Lit</th><th>Clair / sombre</th><th>Usage</th></tr></thead><tbody>%s</tbody></table></div></div>"
        % (_e(group.text), "".join(rows))
    )


def _rows(title: str, text: str, tokens: List[kit_tokens.Token], sample: str) -> str:
    rows = "".join(
        '<tr><td><span class="ref-name">%s</span></td><td class="ref-value">%s</td><td>%s</td><td>%s</td></tr>'
        % (_e(t.name), _e(t.value), _e(t.usage), sample.replace("{name}", t.name))
        for t in tokens
    )
    return (
        '<h3 class="ref-h3">%s</h3><p class="ref-text">%s</p><div class="table-card"><div class="table-scroll">'
        '<table class="table ref-rows"><thead><tr><th>Jeton</th><th>Valeur</th><th>Usage</th><th>Exemple</th></tr></thead>'
        "<tbody>%s</tbody></table></div></div>" % (_e(title), _e(text), rows)
    )


def _group(groups: List[kit_tokens.Group], title: str) -> kit_tokens.Group:
    found = next((g for g in groups if g.title == title and not g.dark), None)
    return found if found is not None else kit_tokens.Group(title, "")


def _foundations(groups: List[kit_tokens.Group]) -> str:
    typo = _group(groups, "Typographie")
    sizes = [t for t in typo.tokens if t.name.startswith("--fs-")]
    weights = [t for t in typo.tokens if t.name.startswith("--fw-")]
    font = next((t.value for t in typo.tokens if t.name == "--font"), "")
    shapes = _group(groups, "Formes")
    radii = [t for t in shapes.tokens if t.name.startswith("--radius")]
    heights = [t for t in shapes.tokens if not t.name.startswith("--radius")]
    depth = _group(groups, "Profondeur")
    shadows = [t for t in depth.tokens if t.name.startswith("--shadow")]
    return (
        '<p class="ref-text">Police : <code>%s</code>. Interlignes <code>var(--lh)</code> et <code>var(--lh-tight)</code> '
        "(titres et chiffres).</p>"
        % _e(font)
        + _rows("Tailles de texte", typo.text, sizes, '<span style="font-size: var({name})">Contract renewal</span>')
        + _rows("Graisses", "Trois graisses seulement.", weights, '<span style="font-weight: var({name})">Contract renewal</span>')
        + _rows(
            "Espacements",
            _group(groups, "Espacements").text,
            _group(groups, "Espacements").tokens,
            '<span class="ref-bar" style="width: var({name})"></span>',
        )
        + _rows("Arrondis", shapes.text, radii, '<div class="ref-sample-radius" style="border-radius: var({name})"></div>')
        + _rows("Hauteurs", "Contrôles et en-tête.", heights, '<div class="ref-sample-height" style="height: var({name})"></div>')
        + _rows("Ombres", depth.text, shadows, '<div class="ref-sample-shadow" style="box-shadow: var({name})"></div>')
    )


def _examples(section: str) -> str:
    parts = []
    for example in EXAMPLES:
        if example.section != section:
            continue
        live = "ref-live ref-live-screen" if example.key == "screen" else "ref-live"
        parts.append(
            '<h3 class="ref-h3" id="c-%s">%s</h3><p class="ref-text">%s</p><div class="ref-example"><div class="%s">%s</div>'
            '<details class="ref-code"><summary>Code</summary><pre>%s</pre></details></div>'
            % (example.key, _e(example.title), _e(example.text), live, example.html, _e(example.html))
        )
    return "".join(parts)


def _rules() -> str:
    items = "".join("<li><strong>%s</strong><span>%s</span></li>" % (_e(t), _e(x)) for t, x in RULES)
    return '<ul class="ref-rules">%s</ul>' % items


def _migration(groups: List[kit_tokens.Group]) -> str:
    compat = _group(groups, "Compatibilité")
    tokens_rows = "".join(
        '<tr><td><span class="ref-name">%s</span></td><td>%s</td></tr>' % (_e(t.name), _inline(t.usage.split(":", 1)[-1].strip()))
        for t in compat.tokens
    )
    class_rows = "".join(
        '<tr><td><span class="ref-name">.%s</span></td><td><span class="ref-name">.%s</span></td></tr>' % (_e(old), _e(new))
        for old, new in sorted(DEPRECATED_CLASSES.items())
    )
    table = (
        '<div class="table-card"><div class="table-scroll"><table class="table ref-rows"><thead><tr><th>%s</th><th>%s</th>'
        "</tr></thead><tbody>%s</tbody></table></div></div>"
    )
    return (
        '<p class="ref-lead">La v0.2 ne casse rien : les noms v0.1 restent des alias jusqu\'à la v1.0. Le contrôle du kit '
        "(<code>python -m bnp_ui.audit</code>, lancé par un test de chaque application) les signale en avertissement ; "
        "une application migrée n'a ni erreur ni avertissement.</p>"
        '<div class="grid grid-1-1"><div>'
        + '<h3 class="ref-h3">Jetons</h3>'
        + table % ("v0.1", "Remplacé par", tokens_rows)
        + '</div><div><h3 class="ref-h3">Classes</h3>'
        + table % ("v0.1", "Remplacée par", class_rows)
        + "</div></div>"
        + '<h3 class="ref-h3">Utiliser le kit dans une application</h3><ol class="ref-steps">'
        "<li>Le kit est recopié dans <code>libs/ui/bnp_ui</code> de chaque application (<code>python -m bnp_ui.sync</code>) "
        "et part avec ses livraisons.</li>"
        "<li>La page de base charge <code>static/ui/theme.js</code> (sans defer, pour poser le thème avant le premier "
        "affichage), <code>static/ui/tokens.css</code>, <code>static/ui/components.css</code>, puis le <code>app.css</code> "
        "de l'application, qui ne contient que ses écrans propres.</li>"
        "<li>Un test de l'application lance le contrôle du kit : couleur ou taille écrite à la main, composant réécrit, "
        "nom v0.1 le font échouer.</li></ol>"
    )


def changelog(text: str) -> List[Tuple[str, List[str]]]:
    """Versions of CHANGELOG.md, newest first: ## heading, then - lines."""
    versions: List[Tuple[str, List[str]]] = []
    for line in text.splitlines():
        if line.startswith("## "):
            versions.append((line[3:].strip(), []))
        elif line.startswith("- ") and versions:
            versions[-1][1].append(line[2:].strip())
    return versions


def _history(text: str) -> str:
    parts = []
    for title, lines in changelog(text):
        items = "".join("<li>%s</li>" % _inline(line) for line in lines)
        parts.append("<h3>%s</h3><ul>%s</ul>" % (_e(title), items))
    return '<div class="ref-history">%s</div>' % "".join(parts)


def _counts(groups: List[kit_tokens.Group], components_css: str) -> Dict[str, int]:
    light = [t for g in groups if not g.dark and not g.season and g.title != "Compatibilité" for t in g.tokens]
    classes = set(re.findall(r"\.([a-z][a-z0-9-]*)", re.sub(r"/\*.*?\*/", "", components_css, flags=re.S)))
    return {"tokens": len(light), "classes": len(classes - set(DEPRECATED_CLASSES))}


def _section(key: str, title: str, aside: str, body: str) -> str:
    return (
        '<section class="ref-section" id="%s"><div class="ref-section-head"><h2 class="ref-h2">%s</h2>'
        '<span class="ref-aside">%s</span></div>%s</section>' % (key, _e(title), _e(aside), body)
    )


def _body(tokens_css: str, components_css: str, changelog_text: str) -> str:
    """The sections of the page, without its header nor its footer: the same in the page and in its fragment."""
    groups = kit_tokens.parse(tokens_css)
    counts = _counts(groups, components_css)
    apps = "".join('<span class="badge badge-success">%s</span>' % _e(a) for a in APPLICATIONS)
    synthese = f"""
<h1 class="ref-h1">Le kit UI commun</h1>
<p class="ref-lead">Les mêmes menus, boutons, formulaires et tableaux dans toutes les applications du kit BNP. Les valeurs
(couleurs, tailles, espacements) sont écrites à un seul endroit, <code>bnp_ui/static/tokens.css</code> : y changer une teinte
la change partout à la prochaine livraison. Cette page est générée depuis le kit et dessinée avec lui ; la bascule en haut
à droite la passe en mode sombre.</p>
<div class="ref-cards">
  <div class="ref-card"><p class="ref-card-kicker">Accessibilité</p><h3>Contrastes AA partout</h3>
    <p>Les boutons et liens utilisent --action (5,4:1), le vert officiel marque sans porter de texte. Focus clavier visible,
    12 px minimum.</p></div>
  <div class="ref-card"><p class="ref-card-kicker">Jetons</p><h3>Primitives puis rôles</h3>
    <p>Les composants lisent des rôles (--text, --action, --surface) ; le mode sombre ne change que les rôles. Grille
    d'espacement de 4 px, tailles nommées.</p></div>
  <div class="ref-card"><p class="ref-card-kicker">Un seul vocabulaire</p><h3>Cinq tons</h3>
    <p>success, warning, danger, info, neutral : les mêmes mots pour les badges, alertes, tuiles et lignes de tableau.</p></div>
</div>
<div class="tiles">
  <div class="tile"><span class="tile-label">Version</span><span class="tile-value">{_e(__version__)}</span><span class="tile-sub">bnp-ui</span></div>
  <div class="tile"><span class="tile-label">Jetons</span><span class="tile-value">{counts["tokens"]}</span><span class="tile-sub">hors noms v0.1</span></div>
  <div class="tile"><span class="tile-label">Classes du kit</span><span class="tile-value">{counts["classes"]}</span><span class="tile-sub">components.css</span></div>
  <div class="tile"><span class="tile-label">Applications</span><span class="tile-value">{len(APPLICATIONS)}</span><span class="tile-sub">suivent le kit</span></div>
</div>
<div class="ref-apps">{apps}</div>"""
    body = "".join(
        [
            _section("synthese", "Synthèse", "Kit UI BNP %s" % __version__, synthese),
            _section(
                "jetons",
                "Jetons",
                "tokens.css : la seule source des valeurs",
                '<p class="ref-lead">Sous chaque couleur, la lisibilité d\'un texte posé dessus (WCAG : AA à partir de 4,5:1).</p>'
                + _colours(groups)
                + _roles(groups),
            ),
            _section("fondations", "Fondations", "Typographie, espacements, formes, profondeur", _foundations(groups)),
            _section("composants", "Composants", "Rendus en vrai ; le bouton Code montre le HTML", _examples("composants")),
            _section("menus", "Menus", "En-tête unique, débordement More, menu du badge", _examples("menus")),
            _section("formulaires", "Formulaires", "Lecture puis édition, filtres", _examples("formulaires")),
            _section("tableaux", "Tableaux", "Sélection, actions groupées, total, vide", _examples("tableaux")),
            _section("vitrine", "Vitrine", "Le catalogue ouvert à tous, et le support de décision", _examples("vitrine")),
            _section("ecran", "Écran type", "Le badge rond donne l'identité, le rôle et le thème", _examples("ecran")),
            _section("regles", "Règles d'écran", "Vérifiées à la revue et par le contrôle du kit", _rules()),
            _section("migration", "Migration", "v0.1 vers v0.2, sans rupture", _migration(groups)),
            _section("historique", "Historique", "CHANGELOG.md", _history(changelog_text)),
        ]
    )
    return body


def _sources(tokens_css: Optional[str], components_css: Optional[str], changelog_text: Optional[str]) -> Tuple[str, str, str]:
    tokens_css = TOKENS_CSS.read_text(encoding="utf-8") if tokens_css is None else tokens_css
    components_css = COMPONENTS_CSS.read_text(encoding="utf-8") if components_css is None else components_css
    if changelog_text is None:
        changelog_text = CHANGELOG.read_text(encoding="utf-8") if CHANGELOG.is_file() else ""
    return tokens_css, components_css, changelog_text


def fragment(tokens_css: Optional[str] = None, components_css: Optional[str] = None, changelog_text: Optional[str] = None) -> str:
    """The content of the page alone, for a site that already loads the kit (IA Project Hub): its own style, then the
    sections. No header, no footer, no palette: the site around it gives them, and its section menu."""
    tokens_css, components_css, changelog_text = _sources(tokens_css, components_css, changelog_text)
    return '<style id="bnp-ui-reference">%s</style>\n<div class="ref-wrap">%s</div>\n' % (
        _PAGE_CSS,
        _body(tokens_css, components_css, changelog_text),
    )


def render(
    tokens_css: Optional[str] = None,
    components_css: Optional[str] = None,
    changelog_text: Optional[str] = None,
    theme_js: Optional[str] = None,
) -> str:
    tokens_css, components_css, changelog_text = _sources(tokens_css, components_css, changelog_text)
    theme_js = THEME_JS.read_text(encoding="utf-8") if theme_js is None else theme_js
    # seasons.js first, so that theme.js finds the scenes without loading them; inline: a "</script>" would close the tag
    theme_js = (SEASONS_JS.read_text(encoding="utf-8") + "\n" + theme_js).replace("</", "<\\/")
    menu = "".join('<a href="#%s">%s</a>' % (key, label) for key, label in SECTIONS)
    body = _body(tokens_css, components_css, changelog_text)
    return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Design system - Kit UI BNP {__version__}</title>
<script>
{theme_js}
</script>
<style>
{tokens_css}
{components_css}
{_PAGE_CSS}
</style>
</head>
<body>
<header class="appbar ref-top">
  <a class="appbar-brand" href="#synthese"><span class="appbar-name">Kit UI BNP</span><span class="ref-version">version {__version__}</span></a>
  <nav class="appbar-nav" aria-label="Sections">{menu}<details class="appbar-more" hidden><summary>More</summary><div class="appbar-menu"></div></details></nav>
  <div class="appbar-user"><div class="segmented" role="radiogroup" aria-label="Theme">
    <button type="button" role="radio" data-theme-value="light">Light</button>
    <button type="button" role="radio" data-theme-value="dark">Dark</button>
    <button type="button" role="radio" data-theme-value="seasonal">Seasonal</button></div></div>
</header>
<main class="page"><div class="ref-wrap">{body}</div></main>
<footer class="foot"><div class="foot-inner"><span class="foot-date">Page générée depuis tokens.css, components.css et theme.js
- bnp-ui {__version__}</span></div></footer>
<script>
/* Inside a frame (IA Project Hub), the portal already shows a footer */
if (window.self !== window.top) document.body.classList.add('embedded');
/* Section menu: the section on screen is the active entry */
(function () {{
  var page = document.querySelector('.page'), links = document.querySelectorAll('.ref-top .appbar-nav a');
  function mark() {{
    var current = null, top = page.getBoundingClientRect().top;
    document.querySelectorAll('.ref-section').forEach(function (s) {{ if (s.getBoundingClientRect().top - top <= 40) current = s.id; }});
    links.forEach(function (a) {{ a.classList.toggle('active', a.getAttribute('href') === '#' + (current || 'synthese')); }});
  }}
  page.addEventListener('scroll', mark); mark();
}})();
</script>
</body>
</html>
"""


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    target = Path(args[0]) if args else ROOT / "site" / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render(), encoding="utf-8")
    print("  %s" % target)
    part = target.with_name("contenu.html")  # the content alone, shown inside IA Project Hub
    part.write_text(fragment(), encoding="utf-8")
    print("  %s" % part)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
