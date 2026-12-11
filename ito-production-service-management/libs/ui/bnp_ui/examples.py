"""The components shown on the reference page: a section, a title, one sentence, and the HTML an application writes.

The same HTML is rendered live on the page and shown below it, so what a developer copies is what they see. Screen
texts are in English, like the applications; all names and figures are invented.
"""

from __future__ import annotations

from typing import List, NamedTuple


class Example(NamedTuple):
    section: str
    key: str
    title: str
    text: str
    html: str


_APPBAR = """<header class="appbar">
  <a class="appbar-brand" href="#menus"><span class="appbar-logo appbar-logo-light ref-logo">Logo</span><span class="appbar-logo appbar-logo-dark ref-logo">Logo</span><span class="appbar-name">TPRM Platform</span></a>
  <nav class="appbar-nav" aria-label="Main">
    <a href="#menus">Dashboard</a>
    <a href="#menus" class="active">Suppliers</a>
    <a href="#menus">Assessments <span class="appbar-count">4</span></a>
    <a href="#menus">Contracts</a>
    <details><summary>Settings</summary>
      <div class="appbar-menu" role="menu">
        <div class="appbar-menu-group">Data</div><a href="#menus">Sources</a><a href="#menus">Import journal</a>
        <hr class="appbar-menu-sep">
        <div class="appbar-menu-group">Access</div><a href="#menus">Users</a><a href="#menus">Roles</a></div></details>
    <a href="#menus">Reports</a>
    <a href="#menus">Help</a>
    <details class="appbar-more" hidden><summary>More</summary><div class="appbar-menu"></div></details>
  </nav>
  <div class="appbar-user">
    <span class="env-badge env-uat">UAT</span>
    <details class="user-menu">
      <summary aria-label="AM: Alex Moreau, Risk analyst - account menu" aria-haspopup="menu"><span class="avatar">AM</span></summary>
      <div class="appbar-menu" role="menu">
        <div class="user-menu-id"><span class="avatar avatar-lg">AM</span>
          <div><span class="user-menu-name">Alex Moreau</span><span class="user-menu-role">Risk analyst - TPRM</span></div></div>
        <div class="user-menu-section"><span class="user-menu-label">Theme</span>
          <div class="segmented" role="radiogroup" aria-label="Theme">
            <button type="button" role="radio" data-theme-value="light">Light</button>
            <button type="button" role="radio" data-theme-value="dark">Dark</button>
            <button type="button" role="radio" data-theme-value="seasonal">Seasonal</button></div></div>
        <div class="user-menu-section"><label class="user-menu-label" for="ref-view-as">View as</label>
          <select id="ref-view-as"><option>Alex Moreau - Risk analyst</option><option>Sam Petit - Contract owner</option></select></div>
        <div class="user-menu-links"><a href="#menus">Help</a></div>
        <div class="user-menu-foot">bnp-ui 0.3 - delivery 12 of 25/09/2026</div>
      </div>
    </details>
  </div>
</header>"""

# The 16 seasons of bnp_ui.season, in its order (key, label): the reference page shows each header.
_SEASONS = (
    ("rentree", "Back to school"),
    ("octobre-rose", "Pink October"),
    ("halloween", "Halloween"),
    ("movember", "Movember"),
    ("noel", "Christmas"),
    ("nouvel-an", "New Year"),
    ("hiver", "Winter"),
    ("chandeleur", "Candlemas"),
    ("ski", "Ski"),
    ("printemps", "Spring"),
    ("paques", "Easter"),
    ("rg", "Roland-Garros"),
    ("ete", "Summer"),
    ("fete-musique", "Music Day"),
    ("14-juillet", "Bastille Day"),
    ("tour", "Tour de France"),
)

_BAR_ACTIONS = """<button class="btn btn-secondary btn-sm">Assign owner</button>
      <button class="btn btn-secondary btn-sm">Export</button><button class="btn btn-ghost btn-sm">Clear selection</button>"""

_TABLE = (
    """<div class="table-card">
  <div class="table-bar selecting">
    <strong>2 rows selected</strong>
    <div class="table-bar-end">"""
    + _BAR_ACTIONS
    + """</div>
  </div>
  <div class="table-scroll"><table class="table">
    <thead><tr><th><input type="checkbox" aria-label="Select all"></th><th class="sorted">Supplier &#8595;</th><th>Tier</th>
      <th class="num">Contracts</th><th class="num">Amount (EUR)</th><th>Status</th><th></th></tr></thead>
    <tbody>
      <tr class="row-selected"><td><input type="checkbox" checked aria-label="Select"></td><td>Norvane Data Services</td><td>Tier 1</td>
        <td class="num">12</td><td class="num">120 000</td><td><span class="badge badge-danger">Overdue</span></td><td><a href="#tableaux">Open</a></td></tr>
      <tr class="row-selected"><td><input type="checkbox" checked aria-label="Select"></td><td>Helix Cloud Hosting</td><td>Tier 1</td>
        <td class="num">4</td><td class="num">48 500</td><td><span class="badge badge-info">In review</span></td><td><a href="#tableaux">Open</a></td></tr>
      <tr class="row-alert"><td><input type="checkbox" aria-label="Select"></td><td>Quartier Print &amp; Mail</td><td>Tier 3</td>
        <td class="num">1</td><td class="num">9 900</td><td><span class="badge badge-warning">Pending</span></td><td><a href="#tableaux">Open</a></td></tr>
      <tr class="total"><td></td><td>Total</td><td></td><td class="num">17</td><td class="num">178 400</td><td></td><td></td></tr>
    </tbody>
  </table></div>
  <div class="pager"><label>Rows per page <select><option>25</option><option>50</option></select></label>
    <span>1-3 of 42</span><button class="btn btn-sm" disabled>Previous</button><a class="btn btn-sm" href="#tableaux">Next</a></div>
</div>"""
)

_ICON = """<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/></svg>"""

EXAMPLES: List[Example] = [
    Example(
        "composants",
        "buttons",
        "Boutons",
        "Un seul bouton principal par zone ; les autres en secondaire ou en discret. Même hauteur partout, un texte et "
        "jamais d'icône. Désactivé : fond gris, sans transparence.",
        """<div class="toolbar">
  <button class="btn">Save</button>
  <button class="btn btn-secondary">Export</button>
  <button class="btn btn-ghost">Cancel</button>
  <button class="btn btn-danger">Delete</button>
  <button class="btn" disabled>Disabled</button>
  <button class="btn btn-sm">Small</button>
  <button class="btn btn-secondary btn-sm">Edit</button>
</div>""",
    ),
    Example(
        "composants",
        "badges",
        "Badges et pastilles",
        "Un badge dit un état, avec un point pour qu'il se lise sans la couleur : succès, alerte, erreur, information, "
        "neutre. Une pastille nomme une sorte de chose, sans jugement.",
        """<span class="badge badge-success">Approved</span>
<span class="badge badge-warning">Pending</span>
<span class="badge badge-danger">Overdue</span>
<span class="badge badge-info">In review</span>
<span class="badge badge-neutral">Draft</span>
<span class="pill">Framework agreement</span>""",
    ),
    Example(
        "composants",
        "alerts",
        "Alertes",
        "La réponse à une action, ou une situation qui dure, en haut de la page. Le titre en gras dit l'essentiel.",
        """<div class="alert alert-success"><strong>Saved.</strong> The supplier record is up to date.</div>
<div class="alert alert-warning"><strong>Renewal due.</strong> 3 contracts end within 60 days.</div>
<div class="alert alert-danger"><strong>The file could not be read.</strong> Check that it is an Excel workbook.</div>
<div class="alert alert-info"><strong>New requirement.</strong> Applies from 01/01/2027.</div>""",
    ),
    Example(
        "composants",
        "tabs",
        "Onglets et bascule",
        "Les onglets sont sous le titre d'une page ; la navigation principale est dans l'en-tête. La bascule change la "
        "vue d'une même liste.",
        """<nav class="tabs">
  <a class="active" href="#composants">Summary</a>
  <a href="#composants">Contracts <span class="count">12</span></a>
  <a href="#composants">Arrangements <span class="count">4</span></a>
</nav>
<div class="segmented"><a class="active" href="#composants">List</a><a href="#composants">Tiles</a></div>""",
    ),
    Example(
        "composants",
        "tiles",
        "Tuiles de chiffres",
        "Un chiffre clé par tuile, sur une grille qui s'adapte à la largeur. Le chiffre passe en rouge ou en ambre quand "
        "il signale un problème.",
        """<div class="tiles">
  <a class="tile" href="#composants"><span class="tile-label">Active suppliers</span><span class="tile-value">148</span><span class="tile-sub">12 added this quarter</span></a>
  <a class="tile" href="#composants"><span class="tile-label">Reviews due</span><span class="tile-value">9</span><span class="tile-sub">Next 30 days</span></a>
  <a class="tile tile-danger" href="#composants"><span class="tile-label">Overdue</span><span class="tile-value">3</span><span class="tile-sub">Past review date</span></a>
  <a class="tile tile-warning" href="#composants"><span class="tile-label">Critical (Tier 1)</span><span class="tile-value">21</span><span class="tile-sub">14 % of portfolio</span></a>
</div>""",
    ),
    Example(
        "composants",
        "card-grid",
        "Grille de cartes",
        "Des cartes côte à côte qui occupent toujours toute la largeur de la page, quelle qu'elle soit ; sous 320 px "
        "de large, une carte passe à la ligne. Les cartes d'une rangée ont la même hauteur. Jamais de colonnes de "
        "largeur fixe (le contrôle le signale : fixed-grid).",
        """<div class="card-grid">
  <section class="card"><h3 class="card-title">Supplier register</h3><p>Last load 26/09/2026 07:13</p></section>
  <section class="card"><h3 class="card-title">Contracts</h3><p>Last load 26/09/2026 07:10</p></section>
</div>""",
    ),
    Example(
        "composants",
        "dialog",
        "Fenêtre et panneau latéral",
        "Élément natif <dialog>, ouvert par data-dialog-open, fermé par data-dialog-close (Close en haut, Cancel en "
        "bas), la touche Échap ou un clic sur le voile (theme.js). Une fenêtre de saisie fait 760 px, .modal-wide "
        "1120 px. Une création se fait dans une fenêtre derrière New, une modification derrière Edit en bout de ligne.",
        """<button type="button" class="btn" data-dialog-open="ref-new">New supplier</button>
<button type="button" class="btn btn-secondary" data-dialog-open="ref-drawer">Open the help</button>
<dialog class="modal" id="ref-new" aria-labelledby="ref-new-title">
  <div class="drawer-head"><h2 id="ref-new-title">New supplier</h2><button type="button" class="btn btn-ghost" data-dialog-close>Close</button></div>
  <form class="drawer-body stack-form" onsubmit="return false">
    <label>Name<input class="input" value="Northwind Hosting Services"></label>
    <label>Country<select class="input"><option>France</option><option>Portugal</option></select></label>
    <div class="form-actions"><button type="button" class="btn btn-danger form-delete" data-confirm="The supplier and its 3 contracts are removed.">Delete</button>
      <button type="button" class="btn btn-secondary" data-dialog-close>Cancel</button><button class="btn">Save</button></div>
  </form>
</dialog>
<dialog class="drawer" id="ref-drawer">
  <div class="drawer-head"><h2>Help</h2><button type="button" class="btn btn-ghost" data-dialog-close>Close</button></div>
  <div class="drawer-body"><p>What this screen is for, in two sentences.</p></div>
</dialog>""",
    ),
    Example(
        "composants",
        "confirm",
        "Confirmation",
        "Une action qui ne se défait pas demande une confirmation dans une fenêtre du kit, jamais la boîte du "
        "navigateur : data-confirm sur le bouton, le lien ou le formulaire. Un bouton rouge avertit que c'est "
        "irréversible (« Delete for good »).",
        """<button type="button" class="btn btn-danger" data-confirm="Its values of every quarter, closed ones included, are removed.">Delete the KPI</button>
<button type="button" class="btn btn-secondary" data-confirm="Every owner receives the reminder by mail." data-confirm-ok="Send">Send the reminders</button>""",
    ),
    Example(
        "menus",
        "appbar",
        "En-tête",
        "Un seul en-tête de 56 px : le logo, puis le nom de l'application à côté (16 px) ; deux logos, celui pour fond blanc et celui pour fond sombre, le thème en montre un ; navigation en pastilles, sous-menu en liste "
        "déroulante. Les entrées qui ne tiennent pas passent dans More (réduire la fenêtre pour le voir). À droite, le "
        "badge d'environnement (absent en production, voir Environnement) et le badge rond aux initiales : identité, thème, View as, "
        "Help ; pas de Sign out (View as hors production, le SSO en production). Échap ou un clic à côté referme le menu.",
        _APPBAR,
    ),
    Example(
        "menus",
        "environment",
        "Environnement",
        "Où tourne l'écran, lu dans ENVIRONMENT par bnp_ui.env.mark(kind, settings.env) : un prototype est violet "
        "sur tous les serveurs ; une application est bleue en dev et en démo, orange en recette (UAT, INT, REC, "
        "QUAL), verte en production. La même couleur pour l'icône d'onglet (favicon-dev.svg, favicon-uat.svg), "
        "le titre de l'onglet (DEV - GovCo), le bandeau au-dessus de l'en-tête et le badge à côté de l'avatar. "
        "En production, rien que l'icône verte : ni bandeau, ni badge, ni préfixe.",
        """<div class="env-banner env-proto"><strong>PROTO</strong> Prototype - fictitious data, not every feature is connected yet.</div>
<div class="env-banner env-dev"><strong>DEV</strong> Development environment</div>
<div class="env-banner env-demo"><strong>DEMO</strong> Demonstration - fictitious data</div>
<div class="env-banner env-uat"><strong>UAT</strong> Acceptance environment (UAT)</div>
<p><span class="env-badge env-proto">PROTO</span> <span class="env-badge env-dev">DEV</span>
<span class="env-badge env-demo">DEMO</span> <span class="env-badge env-uat">UAT</span></p>""",
    ),
    Example(
        "menus",
        "seasonal",
        "Thème Seasonal",
        "Le troisième choix du thème (Light, Dark, Seasonal), à activer par chacun, d'après la revue de Claude Design : "
        "l'en-tête s'habille pour la saison du jour, le contenu des écrans ne change pas. Fond et texte de l'en-tête, "
        "filet de la saison, scène d'icônes entre le menu et l'utilisateur (animée en Festif, l'intensité du kit ; fixe "
        "en Marque ; aucune en Discret), pastille qui nomme la saison, pastille de l'avatar (bonnet de Père Noël à "
        "Noël), icône de la saison sur le bouton principal de la tête de page, repère des tuiles, motif très pâle du "
        "fond de page, moustache sur les boutons en Movember. La page prend le fond que la saison conseille (sombre : "
        "Halloween, Movember, Nouvel an, Fête de la musique). Le vert des boutons et les couleurs des états ne changent "
        "jamais. La saison est choisie pour tout le monde dans IA Project Hub (saison.json, lu par theme.js), "
        "Automatique suivant le calendrier du kit ; ?season=noel montre une saison sur une page, "
        "&lt;html data-season-off&gt; refuse le thème, data-season-level règle l'intensité.",
        """<div class="ref-season" data-season="halloween" data-theme="dark">"""
        + _APPBAR.replace('id="ref-view-as"', 'id="ref-view-as-3"').replace('for="ref-view-as"', 'for="ref-view-as-3"')
        + """
<div class="ref-season-body"><div class="page-head"><div><div class="crumbs">Suppliers</div><h1 class="page-title">Norvane Data Services</h1></div>
<div class="page-actions"><button type="button" class="btn btn-secondary">Export</button><button type="button" class="btn">New assessment</button></div></div>
<div class="tiles tiles-4"><div class="tile"><span class="tile-label">Contracts</span><span class="tile-value">12</span></div>
<div class="tile"><span class="tile-label">Open findings</span><span class="tile-value">3</span></div>
<div class="tile"><span class="tile-label">Next review</span><span class="tile-value">14/11</span></div>
<div class="tile"><span class="tile-label">Tier</span><span class="tile-value">1</span></div></div></div></div>""",
    ),
    Example(
        "menus",
        "seasons",
        "Les 16 saisons",
        "Le calendrier du kit (bnp_ui.season, le même dans theme.js) : quand deux périodes se chevauchent, "
        "l'événement l'emporte sur le mois, le mois sur la saison ; chaque jour a sa saison. Rentrée (septembre), "
        "Octobre rose (1er au 24 octobre), Halloween (25 octobre au 1er novembre), Movember, Noël (1er au 25 "
        "décembre), Nouvel an (26 décembre au 6 janvier), Hiver, Chandeleur (1er au 3 février), Ski (6 février au 7 "
        "mars), Printemps, Pâques (de la semaine avant au lundi), Roland-Garros (le dernier dimanche de mai, une "
        "semaine de chaque côté), Été, Fête de la musique (19 au 22 juin), 14 juillet (12 au 15), Tour de France (du "
        "premier samedi de juillet, 22 jours). Les scènes et leurs icônes (Tabler Icons, licence MIT) sont dans "
        "seasons.js, que theme.js charge à côté de lui : rien n'est lu sur internet.",
        "\n".join(
            '<div class="ref-season" data-season="%s"><header class="appbar"><a class="appbar-brand" '
            'href="#menus"><span class="appbar-name">%s</span></a><nav class="appbar-nav" aria-label="%s">'
            '<a href="#menus" class="active">Dashboard</a><a href="#menus">Reports</a></nav>'
            '<div class="appbar-user"><span class="avatar">AM</span></div></header></div>' % (key, label, label)
            for key, label in _SEASONS
        ),
    ),
    Example(
        "menus",
        "submenu",
        "Sous-menu",
        "Un parent de l'en-tête ouvre une liste, il ne mène à aucune page ; il passe en vert quand une de ses pages est "
        "ouverte. Entrées de 36 px en texte normal, l'entrée ouverte en vert clair. Au-delà de 6 entrées, des groupes "
        "titrés séparés d'un filet. Un seul niveau : un troisième niveau devient une navigation de module. Dans More, "
        "un parent qui ne tient pas devient des groupes titrés (Settings · Access). Flèches haut / bas, Échap.",
        """<div class="ref-menu-demo">
  <span class="ref-menu-parent active">Settings</span>
  <div class="appbar-menu ref-static">
    <div class="appbar-menu-group">Data</div>
    <a href="#menus">Sources</a>
    <a href="#menus">Import journal</a>
    <hr class="appbar-menu-sep">
    <div class="appbar-menu-group">Access</div>
    <a href="#menus" class="active">Users</a>
    <a href="#menus">Roles</a>
  </div>
</div>""",
    ),
    Example(
        "menus",
        "module-bar",
        "Barre de module",
        "Les rubriques d'un module (2 à 6, un seul niveau) restent visibles dans une bande blanche collée sous "
        "l'en-tête, qui ne défile pas. L'entrée du module garde sa pastille verte dans l'en-tête ; la barre ne répète "
        "pas son nom, le titre de la page porte celui de la rubrique.",
        """<nav class="module-bar" aria-label="Data sources">
  <a href="#menus" class="active">Overview</a>
  <a href="#menus">Load history</a>
  <a href="#menus">Data viewer</a>
  <a href="#menus">Data quality</a>
  <a href="#menus">Workstation</a>
</nav>""",
    ),
    Example(
        "menus",
        "module-nav",
        "Menu latéral de module",
        "Plus de 6 rubriques, ou des rubriques groupées : un menu latéral de 240 px qui défile seul, avec le retour au "
        "parent, le nom du module, les groupes et un compteur éventuel. Sous 820 px, il laisse la place au nom du "
        "module et à une barre de module en haut du contenu.",
        """<div class="module ref-module">
  <nav class="module-nav" aria-label="Data sources">
    <a class="module-back" href="#menus">&lsaquo; Settings</a>
    <span class="module-title">Data sources</span>
    <a href="#menus">Overview</a>
    <div class="module-nav-group">Sources</div>
    <a href="#menus" class="active">All sources</a>
    <a href="#menus">Connectors</a>
    <div class="module-nav-group">Quality</div>
    <a href="#menus">Validation rules</a>
    <a href="#menus">Anomalies <span class="appbar-count">3</span></a>
  </nav>
  <div class="module-body">
    <div class="module-compact"><span class="module-title">Data sources</span>
      <nav class="module-bar" aria-label="Data sources"><a href="#menus">Overview</a><a href="#menus" class="active">All sources</a><a href="#menus">Connectors</a><a href="#menus">Validation rules</a><a href="#menus">Anomalies</a></nav></div>
    <div class="page-head"><div><div class="crumbs">Settings / Data sources / Sources</div><h1 class="page-title">All sources</h1></div></div>
    <p class="muted">The content of the heading: cards and tables.</p>
  </div>
</div>""",
    ),
    Example(
        "formulaires",
        "read",
        "Lecture, puis édition",
        "Un réglage se lit d'abord ; Edit ouvre le formulaire. En édition : des sections titrées, deux colonnes, les "
        "actions dans le pied de la carte, Cancel puis Save.",
        """<div class="grid grid-1-1">
<section class="card">
  <div class="card-head"><h2 class="card-title">Supplier</h2><button class="btn btn-secondary btn-sm">Edit</button></div>
  <dl class="kv"><dt>Name</dt><dd>Norvane Data Services</dd><dt>Tier</dt><dd>Tier 1</dd><dt>Owner</dt><dd>L. Moreau</dd></dl>
</section>
<section class="card">
  <div class="card-head"><h2 class="card-title">Supplier</h2></div>
  <div class="form-section"><h3 class="form-section-title">Identity</h3>
    <div class="form-grid">
      <label class="field"><span class="field-required">Name</span><input class="input" value="Norvane Data Services"></label>
      <label class="field">Tier <select><option>Tier 1</option><option>Tier 2</option></select></label>
      <label class="field">Notice (days) <input class="input input-error" value="-3"><span class="field-error">Must be 0 or more.</span></label>
      <label class="field">Owner <input class="input" value="L. Moreau"><span class="field-help">Login of the contract owner</span></label>
    </div></div>
  <div class="checks"><label><input type="checkbox" checked> Critical</label><label><input type="radio" name="r" checked> Active</label>
    <label><input type="radio" name="r"> Exited</label></div>
  <div class="card-foot"><button class="btn btn-ghost">Cancel</button><button class="btn">Save</button></div>
</section>
</div>""",
    ),
    Example(
        "formulaires",
        "filters",
        "Barre de filtres",
        "Pas de libellé au-dessus : chaque liste porte le nom de sa colonne, grisé tant que rien n'est choisi (jamais "
        "« All … » ni « : all »). Champs et Clear filters de la hauteur d'un bouton ; Clear filters toujours là, "
        "grisé tant que rien n'est filtré. Lue par le serveur : form.filters[data-autosubmit], une liste choisie "
        "s'applique aussitôt.",
        """<form class="filters" data-autosubmit onsubmit="return false">
  <input class="input input-search" type="search" placeholder="Search suppliers" aria-label="Search suppliers">
  <select class="input" aria-label="Tier"><option value="">Tier</option><option>Tier 1</option></select>
  <select class="input" aria-label="Status"><option value="">Status</option><option>Overdue</option></select>
  <button type="button" class="btn btn-secondary" disabled>Clear filters</button>
</form>""",
    ),
    Example(
        "formulaires",
        "file-pick",
        "Choisir un fichier",
        "Un bouton, jamais le champ du navigateur : choisir le fichier envoie le formulaire (un clic), ou, avec "
        "data-file-name, affiche son nom et attend le bouton d'action.",
        """<form class="toolbar" onsubmit="return false"><label class="btn file-pick">Load a file<input type="file" name="file"></label></form>
<form class="toolbar" onsubmit="return false"><label class="btn btn-secondary file-pick" data-file-name>Choose a file<input type="file" name="file"></label>
  <span class="file-pick-name"></span><button class="btn">Import</button></form>""",
    ),
    Example(
        "tableaux",
        "table",
        "Tableau",
        "Dans une carte. En-tête gris sans filet vert, chiffres à droite en chiffres tabulaires. Lignes cochées : la "
        "barre du haut passe en vert clair et porte les actions groupées. Alerte : un filet rouge seul.",
        _TABLE,
    ),
    Example(
        "tableaux",
        "align",
        "Alignement par type",
        "C'est le type de la colonne qui décide de son alignement, dans tous les tableaux : th[data-type], que theme.js "
        "recopie sur les cellules de la colonne (une cellule qui a son propre type le garde). text, code, date et status "
        "à gauche ; number, delta et actions à droite ; bool au centre, seule colonne centrée avec la case de sélection. "
        "Un badge n'est jamais centré. L'unité va dans le titre : Amount (EUR). Un écart porte toujours son signe, avec le "
        "vrai signe moins, et n'est coloré que si son sens est bon ou mauvais (kit.delta). Dans une grille, kit.col(i, "
        "'Amount (EUR)', type='number'). .num, .right et .center restent des alias jusqu'à la 1.0.",
        """<div class="table-card"><table class="table">
  <thead><tr><th data-type="text">Supplier</th><th data-type="code">Contract</th><th data-type="date">End</th>
    <th data-type="number">Annual amount (EUR)</th><th data-type="delta">Change vs 2025</th><th data-type="status">Status</th>
    <th data-type="bool">DORA</th><th data-type="actions"></th></tr></thead>
  <tbody>
    <tr><td>Northwind Services</td><td>CT-2026-0142</td><td>31/03/2027</td><td>1,240,000</td><td><span class="cell-delta">+4.2%</span></td><td><span class="badge badge-success">Active</span></td><td><span class="cell-yes" role="img" aria-label="Yes" title="Yes"><svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="M3 8.5 6.5 12 13 4.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></span></td><td><a href="#tableaux">Open</a></td></tr>
    <tr><td>Altamira Consulting</td><td>CT-2025-0911</td><td>30/11/2026</td><td>386,500</td><td><span class="cell-delta">−12.0%</span></td><td><span class="badge badge-warning">Renewal due</span></td><td><span class="cell-yes" role="img" aria-label="Yes" title="Yes"><svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="M3 8.5 6.5 12 13 4.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></span></td><td><a href="#tableaux">Open</a></td></tr>
    <tr><td>Bluepeak Software</td><td>CT-2024-0377</td><td>15/01/2026</td><td>92,000</td><td><span class="cell-delta">0.0%</span></td><td><span class="badge badge-danger">Expired</span></td><td><span class="cell-no" role="img" aria-label="No" title="No">&minus;</span></td><td><a href="#tableaux">Open</a></td></tr>
    <tr><td>Cedar Telecom</td><td>CT-2026-0208</td><td>31/12/2028</td><td>2,105,000</td><td><span class="cell-delta">+7.9%</span></td><td><span class="badge badge-success">Active</span></td><td><span class="cell-yes" role="img" aria-label="Yes" title="Yes"><svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="M3 8.5 6.5 12 13 4.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></span></td><td><a href="#tableaux">Open</a></td></tr>
  </tbody>
</table></div>""",
    ),
    Example(
        "tableaux",
        "datagrid",
        "Grille de données",
        "Une liste travaillée comme un tableur, dans la page (repris de GovCo, à la manière d'AG Grid depuis 0.9.0, puis 0.10.0). "
        'Chaque fonction est une option : data-datagrid="list" (tri seul), "work" (tri, entonnoir, recherche, '
        'pastilles, élargir, Columns) ou "full" (tout), puis +fonction ou -fonction ("work +move") ; sans valeur, les '
        "fonctions de la 0.9. Un clic sur un titre trie (croissant, décroissant, aucun), Maj + clic ajoute la colonne au "
        "tri (son rang suit la flèche). L'entonnoir ouvre le filtre : Contains, des cases, ou At least / At most pour un "
        "nombre ; les filtres actifs sont des pastilles dans la barre. Le menu ⋮ épingle la colonne à gauche, l'ajuste à "
        "son contenu, regroupe par elle ou la cache. On déplace une colonne en tirant son titre, on l'élargit en tirant "
        "son bord droit (double clic : ajustée au contenu). Compact / Comfortable et Columns au bout de la barre. Group "
        "by écrit le total d'une colonne th[data-agg=sum] dans sa colonne. Pas de compteur de lignes.",
        """<div class="datagrid-bar" data-datagrid-bar="ref-grid">
  <input class="input input-search" type="search" data-datagrid-filter="ref-grid" data-col="*" placeholder="Search" aria-label="Search">
  <select class="input" data-datagrid-group="ref-grid" aria-label="Group by"><option value="">Group by</option><option value="2">Group by Domain</option><option value="8">Group by Status</option></select>
  <button type="button" class="btn btn-secondary" data-datagrid-clear="ref-grid" disabled>Clear filters</button>
  <span class="datagrid-columns"><button type="button" class="btn btn-secondary" data-datagrid-columns="ref-grid" aria-haspopup="dialog">Columns</button></span>
</div>
<section class="card"><table class="table datagrid" id="ref-grid" data-datagrid="full">
  <thead><tr><th data-pin><button type="button" class="datagrid-col" data-col="0" data-kind="text" data-type="code">Contract</button></th>
    <th><button type="button" class="datagrid-col" data-col="1" data-kind="text">Supplier</button></th>
    <th><button type="button" class="datagrid-col" data-col="2" data-kind="list">Domain</button></th>
    <th><button type="button" class="datagrid-col" data-col="3" data-kind="list" data-type="code">Country</button></th>
    <th><button type="button" class="datagrid-col" data-col="4" data-kind="text" data-type="date">End</button></th>
    <th data-agg="sum"><button type="button" class="datagrid-col" data-col="5" data-kind="number" data-type="number">Annual amount (EUR)</button></th>
    <th><button type="button" class="datagrid-col" data-col="6" data-kind="number" data-type="delta">Change vs 2025</button></th>
    <th data-col-off><button type="button" class="datagrid-col" data-col="7" data-kind="list" data-type="bool">DORA</button></th>
    <th><button type="button" class="datagrid-col" data-col="8" data-kind="list" data-type="status">Status</button></th>
    <th data-type="actions"></th></tr></thead>
  <tbody>
    <tr data-datagrid-row><td>CT-2026-0142</td><td><span class="cell-line" title="Northwind Services">Northwind Services</span></td><td>Infrastructure</td><td>FR</td><td>31/03/2027</td><td data-sort="1240000">1,240,000</td><td data-sort="4.2"><span class="cell-delta">+4.2%</span></td><td data-sort="Yes"><span class="cell-yes" role="img" aria-label="Yes" title="Yes"><svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="M3 8.5 6.5 12 13 4.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></span></td><td><span class="badge badge-success">Active</span></td><td><button type="button" class="btn btn-secondary btn-sm">Edit</button></td></tr>
    <tr data-datagrid-row><td>CT-2025-0911</td><td><span class="cell-line" title="Altamira Consulting">Altamira Consulting</span></td><td>Consulting</td><td>PT</td><td>30/11/2026</td><td data-sort="386500">386,500</td><td data-sort="-12.0"><span class="cell-delta">−12.0%</span></td><td data-sort="Yes"><span class="cell-yes" role="img" aria-label="Yes" title="Yes"><svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="M3 8.5 6.5 12 13 4.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></span></td><td><span class="badge badge-warning">Renewal due</span></td><td><button type="button" class="btn btn-secondary btn-sm">Edit</button></td></tr>
    <tr data-datagrid-row><td>CT-2024-0377</td><td><span class="cell-line" title="Bluepeak Software">Bluepeak Software</span></td><td>Software</td><td>FR</td><td>15/01/2026</td><td data-sort="92000">92,000</td><td data-sort="0.0"><span class="cell-delta">0.0%</span></td><td data-sort="No"><span class="cell-no" role="img" aria-label="No" title="No">&minus;</span></td><td><span class="badge badge-danger">Expired</span></td><td><button type="button" class="btn btn-secondary btn-sm">Edit</button></td></tr>
    <tr data-datagrid-row><td>CT-2026-0208</td><td><span class="cell-line" title="Cedar Telecom">Cedar Telecom</span></td><td>Telecom</td><td>BE</td><td>31/12/2028</td><td data-sort="2105000">2,105,000</td><td data-sort="7.9"><span class="cell-delta">+7.9%</span></td><td data-sort="Yes"><span class="cell-yes" role="img" aria-label="Yes" title="Yes"><svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="M3 8.5 6.5 12 13 4.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></span></td><td><span class="badge badge-success">Active</span></td><td><button type="button" class="btn btn-secondary btn-sm">Edit</button></td></tr>
    <tr data-datagrid-row><td>CT-2026-0251</td><td><span class="cell-line" title="Delta Analytics">Delta Analytics</span></td><td>Software</td><td>IN</td><td>30/06/2027</td><td data-sort="148250">148,250</td><td data-sort="15.5"><span class="cell-delta">+15.5%</span></td><td data-sort="No"><span class="cell-no" role="img" aria-label="No" title="No">&minus;</span></td><td><span class="badge badge-success">Active</span></td><td><button type="button" class="btn btn-secondary btn-sm">Edit</button></td></tr>
    <tr data-datagrid-row><td>CT-2026-0302</td><td><span class="cell-line" title="Fjord Data Systems">Fjord Data Systems</span></td><td>Software</td><td>FR</td><td></td><td data-sort=""></td><td data-sort=""></td><td data-sort="No"><span class="cell-no" role="img" aria-label="No" title="No">&minus;</span></td><td><span class="badge badge-neutral">Draft</span></td><td><button type="button" class="btn btn-secondary btn-sm">Edit</button></td></tr>
    <tr data-datagrid-row><td>CT-2025-0640</td><td><span class="cell-line" title="Evergreen Facilities">Evergreen Facilities</span></td><td>Infrastructure</td><td>BE</td><td>31/10/2026</td><td data-sort="512800">512,800</td><td data-sort="-3.1"><span class="cell-delta">−3.1%</span></td><td data-sort="Yes"><span class="cell-yes" role="img" aria-label="Yes" title="Yes"><svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="M3 8.5 6.5 12 13 4.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></span></td><td><span class="badge badge-warning">Renewal due</span></td><td><button type="button" class="btn btn-secondary btn-sm">Edit</button></td></tr>
  </tbody>
</table></section>""",
    ),
    Example(
        "tableaux",
        "fit",
        "Tableau large",
        "Un tableau qui doit tenir dans sa carte dès 1280 px : .table-fit fait passer à la ligne les en-têtes, les "
        "badges et les pastilles, et serre les cellules. Plus étroit, il défile dans sa carte, jamais la page.",
        """<div class="card"><table class="table table-fit"><thead><tr><th>Contract</th><th>Supplier</th>
  <th>Next contractual review</th><th class="num">Annual amount</th><th>Compliance status</th></tr></thead>
  <tbody><tr><td class="code">CTR-2026-00412</td><td>Northwind Hosting Services</td><td>30/11/2026</td>
  <td class="num">120 000</td><td><span class="badge badge-warning">In production - to recertify</span></td></tr>
  <tr><td class="code">CTR-2025-00087</td><td>Contoso Data Centres</td><td>15/01/2027</td>
  <td class="num">48 500</td><td><span class="badge badge-success">Compliant</span></td></tr></tbody></table></div>""",
    ),
    Example(
        "tableaux",
        "empty",
        "Tableau vide",
        "Un tableau vide dit pourquoi, et comment en sortir.",
        """<div class="table-card"><div class="table-empty"><strong>No supplier matches these filters</strong>
  Change the filters or clear them.<p><button class="btn btn-secondary btn-sm">Clear filters</button></p></div></div>""",
    ),
    Example(
        "vitrine",
        "showcase",
        "En-tête vitrine",
        "Seulement pour la page d'accueil d'un catalogue ouvert à tous : surtitre, grand titre avec un mot mis en avant, "
        "une phrase, la recherche, des recherches fréquentes et quatre chiffres au plus. Les sphères sont décoratives.",
        """<section class="showcase">
  <div class="showcase-spheres" aria-hidden="true"><span></span><span></span><span></span><span></span><span></span></div>
  <p class="showcase-kicker">Operations - service catalogue</p>
  <h1 class="showcase-title">The services that <em>keep us running.</em></h1>
  <p class="showcase-lead">Find what we run, what we promise and how we performed last quarter.</p>
  <form class="showcase-search" role="search"><span class="showcase-search-icon"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></svg></span>
    <input class="showcase-search-input" type="search" placeholder="What do you need? Database, backup..." aria-label="Search the catalogue"></form>
  <div class="showcase-popular">Popular: <a href="#c-showcase">Database</a><a href="#c-showcase">Backup</a><a href="#c-showcase">Network</a></div>
  <div class="showcase-figures">
    <div class="showcase-figure"><strong>28</strong><span>services</span></div>
    <div class="showcase-figure"><strong>24/7</strong><span>run on most of them</span></div>
    <div class="showcase-figure"><strong>81%</strong><span>of commitments met in Q2 2026</span></div>
  </div>
</section>""",
    ),
    Example(
        "vitrine",
        "domains",
        "Tuiles de domaine",
        "Une tuile par domaine, dans la couleur du domaine (.domain-green ... .domain-rose ; .domain-slate pour tous). "
        "Elles filtrent les cartes ; la tuile choisie porte .active.",
        """<div class="domain-tiles">
  <a class="domain-tile domain-slate active" href="#c-domains"><span class="domain-tile-name">All services</span><span class="domain-tile-count">28 services</span></a>
  <a class="domain-tile domain-green" href="#c-domains"><span class="domain-tile-name">Workplace</span><span class="domain-tile-count">6 services</span></a>
  <a class="domain-tile domain-blue" href="#c-domains"><span class="domain-tile-name">Hosting</span><span class="domain-tile-count">7 services</span></a>
  <a class="domain-tile domain-amber" href="#c-domains"><span class="domain-tile-name">Data</span><span class="domain-tile-count">5 services</span></a>
</div>""",
    ),
    Example(
        "vitrine",
        "service-cards",
        "Cartes de service",
        "Une carte par service : couverture dans la couleur du domaine, nom, une phrase, un chiffre vedette propre au "
        "service, les heures et un badge du dernier trimestre publié. Toute la carte ouvre la fiche.",
        """<div class="showcase-head"><h2>All services</h2><span>2 services</span></div>
<div class="service-cards">
  <a class="service-card domain-green" href="#c-service-cards">
    <div class="service-card-cover"><span class="service-card-icon">ICON</span><span class="service-card-domain">Workplace</span></div>
    <div class="service-card-body"><h3 class="service-card-title">Remote Workplace Support</h3>
      <p class="service-card-pitch">Remote help for laptops and collaboration tools, wherever your teams work.</p>
      <div class="service-card-figure"><strong>95%</strong><span>calls answered<br>in 30 seconds</span></div>
      <div class="service-card-foot"><span class="chip">Mon-Fri 7:00-20:00</span><span class="chip">Available now</span><span class="badge badge-warning">3/5 met</span></div></div></a>
  <a class="service-card domain-blue" href="#c-service-cards">
    <div class="service-card-cover"><span class="service-card-icon">ICON</span><span class="service-card-domain">Hosting</span></div>
    <div class="service-card-body"><h3 class="service-card-title">Linux Hosting</h3>
      <p class="service-card-pitch">Managed Linux servers, patched, monitored and backed up.</p>
      <div class="service-card-figure"><strong>99.5%</strong><span>availability<br>guaranteed</span></div>
      <div class="service-card-foot"><span class="chip">24/7</span><span class="chip">Ready in 5 days</span><span class="badge badge-success">5/5 met</span></div></div></a>
</div>""".replace("ICON", _ICON),
    ),
    Example(
        "vitrine",
        "service-page",
        "Fiche d'un service",
        "L'en-tête prend la couleur du domaine (.showcase-domain). Ce qui est inclus et ce qui ne l'est pas, les étapes "
        "pour obtenir le service, et la courbe des quatre derniers trimestres face à la cible (pointillé).",
        """<section class="showcase showcase-domain domain-blue">
  <div class="showcase-spheres" aria-hidden="true"><span></span><span></span><span></span><span></span><span></span></div>
  <p class="showcase-kicker">Hosting - SC108</p><h1 class="showcase-title">Linux Hosting</h1>
  <p class="showcase-lead">Managed Linux servers, patched, monitored and backed up.</p>
  <div class="showcase-popular"><span class="showcase-pill">Ready in 5 business days</span><span class="showcase-pill">Critical</span></div>
  <div class="showcase-figures"><div class="showcase-figure"><strong>24/7</strong><span>support hours</span></div>
    <div class="showcase-figure"><strong>5/5</strong><span>commitments met in Q2 2026</span></div></div>
</section>
<div class="grid grid-1-1">
  <div class="card"><h3 class="card-title">Included</h3><ul class="inclusions inclusions-in"><li>Operating system patching</li><li>Monitoring and backup</li></ul>
    <h3 class="card-title">Not included</h3><ul class="inclusions inclusions-out"><li>Application support</li></ul></div>
  <div class="card"><h3 class="card-title">How to get it</h3><ol class="steps"><li>Ask from this page</li><li>Agree the size with the team</li><li>Server ready in 5 business days</li></ol>
    <p>Availability <svg class="sparkline" viewBox="0 0 96 32" aria-label="Last four quarters"><line x1="0" y1="10" x2="96" y2="10"/><polyline points="0,14 32,8 64,12 96,6"/><circle cx="96" cy="6" r="3"/></svg></p></div>
</div>""",
    ),
    Example(
        "vitrine",
        "carousel",
        "Carrousel",
        "Un support de décision lu en réunion, une diapositive à la fois : flèches, points nommés, clavier et glissement. "
        "Une ligne de la vue d'ensemble ouvre sa diapositive (data-carousel-go). Le verdict est une sorte, pas un état.",
        """<section class="carousel" data-carousel tabindex="0" aria-roledescription="carousel" aria-label="Replacement assessment">
  <div class="carousel-viewport"><div class="carousel-track">
    <article class="carousel-slide" aria-roledescription="slide" aria-label="Overview">
      <div><p class="slide-kicker">Decision support</p><h2 class="slide-title">Replace the current tools?</h2></div>
      <table class="slide-overview"><tbody>
        <tr><td><a href="#c-carousel" data-carousel-go="1">Spreadsheet trackers</a></td><td><span class="slide-verdict slide-verdict-replace">Replace</span></td></tr>
        <tr><td><a href="#c-carousel" data-carousel-go="1">Ticketing tool</a></td><td><span class="slide-verdict slide-verdict-keep">Keep</span></td></tr>
      </tbody></table>
      <div class="slide-legend"><span class="slide-verdict slide-verdict-replace">Replace</span> the tool takes over <span class="slide-verdict slide-verdict-merge">Merge</span> combined into it
        <span class="slide-verdict slide-verdict-integrate">Integrate</span> stays, linked <span class="slide-verdict slide-verdict-keep">Keep</span> untouched</div>
    </article>
    <article class="carousel-slide" aria-roledescription="slide" aria-label="Spreadsheet trackers">
      <div class="slide-head"><div><p class="slide-kicker">Current tool 1 of 1</p><h2 class="slide-title">Spreadsheet trackers</h2>
        <p class="slide-lead">Follow-up of the corrective actions.</p></div><span class="slide-verdict slide-verdict-replace">Replace</span></div>
      <div class="slide-shift"><div><strong>Today</strong>One file per team, status by e-mail.</div><div class="slide-shift-arrow">&rarr;</div>
        <div class="slide-shift-to"><strong>With the tool</strong>Plans created from the breach, with owner and due date.</div></div>
      <div class="slide-columns"><div><h3>Pros</h3><ul class="inclusions inclusions-in"><li>Every breach has a plan</li></ul></div>
        <div><h3>Cons and risks</h3><ul class="inclusions inclusions-out"><li>People must stop using their own files</li></ul></div></div>
      <div class="slide-condition"><strong>Condition</strong><span>Technical tasks stay in the ticketing tool.</span></div>
    </article>
  </div></div>
  <div class="carousel-nav"><button class="btn btn-secondary btn-sm carousel-prev" aria-label="Previous slide">Previous</button>
    <div class="carousel-dots"><button>Overview</button><button>Trackers</button></div>
    <button class="btn btn-secondary btn-sm carousel-next" aria-label="Next slide">Next</button></div>
</section>""",
    ),
    Example(
        "ecran",
        "screen",
        "Écran type",
        "Tous les composants ensemble : en-tête, fil d'Ariane et titre, actions à droite (secondaire puis principale), "
        "alerte, tuiles, tableau.",
        _APPBAR.replace('id="ref-view-as"', 'id="ref-view-as-2"').replace('for="ref-view-as"', 'for="ref-view-as-2"')
        + """
<div class="ref-screen-page">
  <div class="page-head"><div><div class="crumbs">Suppliers / All suppliers</div><h1 class="page-title">Suppliers</h1></div>
    <div class="page-actions"><button class="btn btn-secondary">Export</button><button class="btn">New supplier</button></div></div>
  <div class="alert alert-warning"><strong>Renewal due.</strong> 3 contracts end within 60 days.</div>
  <div class="tiles">
    <div class="tile"><span class="tile-label">Active suppliers</span><span class="tile-value">148</span><span class="tile-sub">12 added this quarter</span></div>
    <div class="tile"><span class="tile-label">Reviews due</span><span class="tile-value">9</span><span class="tile-sub">Next 30 days</span></div>
    <div class="tile tile-danger"><span class="tile-label">Overdue</span><span class="tile-value">3</span><span class="tile-sub">Past review date</span></div>
    <div class="tile"><span class="tile-label">Critical (Tier 1)</span><span class="tile-value">21</span><span class="tile-sub">14 % of portfolio</span></div>
  </div>
  """
        + _TABLE.replace(" selecting", "")
        .replace("<strong>2 rows selected</strong>", '<h2 class="table-bar-title">All suppliers</h2>')
        .replace(_BAR_ACTIONS, '<input class="input input-search" type="search" placeholder="Search suppliers">')
        + """
</div>""",
    ),
]
